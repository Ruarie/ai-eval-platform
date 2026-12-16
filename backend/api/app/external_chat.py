"""外部 Chat 知识库的只读试问。

契约见 PRD F-RAG-02：只向绑定协议档发
``POST {base}/v1/chat/completions``。答案取 ``choices[0].message.content``，
上下文取 ``message.contexts``，没有数组时才用 ``message.context`` 字符串。
不走 LightRAG，也不把本地关键词检索当成外部服务的结果。
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from shared.safe_http import assert_not_link_local, open_no_redirect, read_bounded

from .adapters_models import service_base_url
from .errors import AppError, ErrorCode

logger = logging.getLogger("ai-eval.external_chat")

_TIMEOUT_S = 60.0
_MAX_BODY = 2_000_000
_ANSWER_LIMIT = 8_000
_TEXT_LIMIT = 4_000


def _clip(text: str, limit: int) -> str:
    """截断过长正文，避免一次上游响应撑满页面。"""
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def _message_text(content: object) -> str:
    """兼容字符串和 OpenAI 多段 content。"""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for part in content:
        if isinstance(part, str):
            parts.append(part)
            continue
        if isinstance(part, Mapping) and part.get("type") in (None, "text"):
            parts.append(str(part.get("text") or part.get("content") or ""))
    return "\n".join(part.strip() for part in parts if str(part).strip()).strip()


def _one_context(item: object, index: int) -> dict | None:
    """把一条上下文字符串或对象收成检索项。空正文直接丢掉。"""
    if isinstance(item, str):
        text = _clip(item, _TEXT_LIMIT)
        if not text:
            return None
        chunk_id = f"c{index:02d}"
        return {
            "chunk_id": chunk_id,
            # 页面排序标识不是来源文档；未提供来源必须保持未知。
            "doc_id": None,
            "doc_name": "",
            "text": text,
            "similarity": None,
        }
    if not isinstance(item, Mapping):
        return None
    text = _clip(str(item.get("text") or item.get("content") or ""), _TEXT_LIMIT)
    if not text:
        return None
    chunk_id = str(item.get("id") or item.get("chunk_id") or f"c{index:02d}").strip()[:128]
    raw_doc_id = item.get("doc_id")
    doc_id = raw_doc_id.strip() or None if isinstance(raw_doc_id, str) else None
    doc_name = str(item.get("doc_name") or item.get("source") or doc_id or "").strip()[:180]
    return {
        "chunk_id": chunk_id or f"c{index:02d}",
        "doc_id": doc_id,
        "doc_name": doc_name,
        "text": text,
        "similarity": None,
    }


def parse_external_chat_response(payload: object, *, limit: int) -> tuple[str, list[dict]]:
    """从 Chat Completions JSON 抽出答案和上下文。结构不对时抛 ValueError。"""
    if not isinstance(payload, Mapping):
        raise ValueError("响应不是对象")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        raise ValueError("响应缺少 choices")
    message = choices[0].get("message")
    if not isinstance(message, Mapping):
        raise ValueError("响应缺少 message")
    answer = _clip(_message_text(message.get("content")), _ANSWER_LIMIT)
    rows: list[dict] = []
    contexts = message.get("contexts")
    if isinstance(contexts, list):
        for index, item in enumerate(contexts, start=1):
            row = _one_context(item, index)
            if row is not None:
                rows.append(row)
    if not rows:
        context = message.get("context")
        if isinstance(context, str):
            row = _one_context(context, 1)
            if row is not None:
                row["chunk_id"] = "context"
                rows = [row]
        elif isinstance(context, list):
            for index, item in enumerate(context, start=1):
                row = _one_context(item, index)
                if row is not None:
                    rows.append(row)
    kept = max(1, min(int(limit or 1), 20))
    return answer, rows[:kept]


def ask_external_chat(
    base_url: str,
    model: str,
    api_key: str,
    query: str,
    *,
    limit: int = 5,
    timeout_s: float = _TIMEOUT_S,
) -> tuple[str, list[dict]]:
    """向绑定的 OpenAI Chat 地址发一次提问，并解析答案与上下文。"""
    root = service_base_url(base_url or "")
    parsed = urlsplit(root)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise AppError(ErrorCode.VALIDATION, "协议档地址不合法")
    try:
        assert_not_link_local(parsed.hostname)
    except ValueError as exc:
        raise AppError(ErrorCode.VALIDATION, "协议档地址不合法") from exc
    url = f"{root}/v1/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": query}],
            "temperature": 0,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    # 墙钟截止时间在发起请求前固定：socket 超时只约束单次读，慢速滴流必须按总时限中断。
    deadline = time.monotonic() + timeout_s
    try:
        # 不跟随重定向，避免把 Bearer 凭据转发到未审核主机或内网地址。
        with open_no_redirect(request, timeout=timeout_s) as response:
            raw = read_bounded(response, deadline=deadline, limit=_MAX_BODY + 1)
    except HTTPError as exc:
        logger.warning("外部 RAG 调用失败 status=%s", exc.code)
        raise AppError(ErrorCode.UPSTREAM, "外部 RAG 服务调用失败") from exc
    except TimeoutError as exc:
        raise AppError(ErrorCode.TIMEOUT, "外部 RAG 服务超时") from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise AppError(ErrorCode.TIMEOUT, "外部 RAG 服务超时") from exc
        logger.warning("外部 RAG 连接失败 type=%s", type(exc.reason).__name__)
        raise AppError(ErrorCode.UPSTREAM, "外部 RAG 服务不可达") from exc
    if len(raw) > _MAX_BODY:
        raise AppError(ErrorCode.UPSTREAM, "外部 RAG 响应过大")
    try:
        payload = json.loads(raw.decode("utf-8"))
        return parse_external_chat_response(payload, limit=limit)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("外部 RAG 响应无法解析 type=%s", type(exc).__name__)
        raise AppError(ErrorCode.UPSTREAM, "外部 RAG 响应无法解析") from exc
