"""Worker 侧两类协议统一调用器（镜像 ``api/app/adapters.py`` 的 ``call_protocol``）。

容器隔离导致 Worker 无法直接复用 api 包；本文件与其镜像源保持同一套
端点 / 鉴权头 / 响应解析逻辑，修改任一侧必须同步另一侧（技术债：后续
抽共享 package，见 ``worker/app/models.py`` 头注释）。

- ``openai_chat``        POST ``{base}/v1/chat/completions``   ``Authorization: Bearer``
- ``anthropic_messages`` POST ``{base}/v1/messages``           ``x-api-key`` + ``anthropic-version``

失败统一归一为 ``ProtocolCallError``：上游 4xx/5xx 与连接错误 → ``UPSTREAM``，
超时 → ``TIMEOUT``，参数问题 → ``VALIDATION``；异常信息绝不携带 API Key。
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from shared.model_headers import sanitize_custom_headers
from shared.model_provider import is_aliyun_maas_url
from shared.model_urls import model_request_url
from shared.reasoning_templates import (
    TemplateConfigError,
    apply_template_options,
    background_reasoning,
)
from shared.responses import response_body, response_text, response_usage
from shared.safe_http import (
    assert_not_link_local,
    assert_not_private_or_link_local,
    open_no_redirect,
)

# 契约支持的两类协议（与 protocol_profiles 的 CHECK 约束一致）
SUPPORTED_PROTOCOLS = ("openai_chat", "openai_responses", "anthropic_messages")

# 非流式调用被测模型的默认超时秒数
DEFAULT_TIMEOUT_S = 30.0
# 分块读取响应体的块大小：块间检查墙钟时限。
_READ_CHUNK_BYTES = 64 * 1024
# 单次模型响应体上限：防止上游返回超大 JSON 把 Worker 内存打满。
_MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class ProtocolCallError(Exception):
    """协议调用失败：code 取 UPSTREAM / TIMEOUT / VALIDATION 之一。"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


def _strict_private_block_enabled() -> bool:
    """读取与 API 相同的 SSRF 严格模式开关（Compose 同时注入 api/worker）。"""
    raw = os.getenv("MODEL_BLOCK_PRIVATE_ENDPOINTS", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _allowed_private_hosts() -> set[str]:
    """严格模式白名单：逗号分隔的精确主机名/IP，大小写不敏感。"""
    raw = os.getenv("MODEL_ALLOWED_PRIVATE_HOSTS", "")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _assert_endpoint_target(host: str) -> None:
    """按严格模式校验模型端点：默认仅拒链路本地；严格模式拒绝内网/回环（白名单除外）。"""
    assert_not_link_local(host)
    if _strict_private_block_enabled():
        assert_not_private_or_link_local(host, allow_hosts=_allowed_private_hosts())


@dataclass(frozen=True)
class AdapterResult:
    """两类协议统一调用结果。

    ``usage`` 已归一为 ``prompt_tokens / completion_tokens / total_tokens``；
    ``raw`` 保留上游原始 JSON 对象，消费方落库时按契约截断到 32KB。
    """

    text: str
    usage: dict
    raw: dict
    latency_ms: int
    # 归一后的终止原因：stop / length / tool_calls / None。生成类任务据此区分
    # 「模型乱写」与「输出被 max_tokens 截断」——后者必须报可重试的预算错误。
    finish_reason: str | None = None


def _finish_reason(protocol: str, data: dict) -> str | None:
    """归一终止原因（与 api 侧 adapters._finish_reason 同一口径）。"""
    try:
        if protocol == "openai_responses":
            if data.get("status") == "incomplete":
                reason = (data.get("incomplete_details") or {}).get("reason")
                return "length" if reason == "max_output_tokens" else str(reason or "incomplete")
            return "stop"
        if protocol == "openai_chat":
            choices = data.get("choices") or []
            first = choices[0] if choices and isinstance(choices[0], dict) else {}
            raw = first.get("finish_reason")
            return None if raw is None else str(raw)
        raw = data.get("stop_reason")
        if raw is None:
            return None
        return {"end_turn": "stop", "max_tokens": "length", "tool_use": "tool_calls"}.get(str(raw), str(raw))
    except (AttributeError, TypeError, IndexError):
        return None


def _post_json(url: str, body: dict, headers: dict, timeout_s: float) -> dict:
    """同步 POST JSON 并解析上游响应对象，``timeout_s`` 同时作为墙钟总时限。

    ``urlopen`` 的 timeout 只约束单次 socket 读：上游每隔几十秒吐一点数据时，
    整次调用可以无限拖长，任务心跳又在续租，结果就是任务永远停在 running。
    这里分块读取并在每块之后检查墙钟，超过 ``timeout_s`` 即按超时处理。
    """
    deadline = time.monotonic() + timeout_s
    request = Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    # 不跟随重定向：302 会把 Bearer/x-api-key 带到未审核主机或内网目标。
    with open_no_redirect(request, timeout=timeout_s) as response:
        chunks: list[bytes] = []
        total = 0
        # read1 在有任意可用字节时即返回；read(n) 会一直等到凑满 n 字节或 EOF，
        # 上游慢速滴流时会让 deadline 检查无法及时执行。先取 read1 再回退，
        # 避免 getattr 的默认参数被提前求值（仅实现 read1 的响应对象会 AttributeError）。
        read_chunk = getattr(response, "read1", None)
        if read_chunk is None:
            read_chunk = response.read
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("上游响应超过总时限")
            chunk = read_chunk(_READ_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_RESPONSE_BYTES:
                raise ProtocolCallError("UPSTREAM", "上游响应体超过上限")
            chunks.append(chunk)
        return json.loads(b"".join(chunks).decode())


def _norm_usage(data: dict, *, anthropic: bool) -> dict:
    """把两类协议各自的 usage 字段归一为统一 token 计数结构。"""
    usage = data.get("usage") or {}
    if anthropic:
        prompt = int(usage.get("input_tokens") or 0)
        completion = int(usage.get("output_tokens") or 0)
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        }
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    total = int(usage.get("total_tokens") or (prompt + completion))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def _full_text(protocol: str, data: dict) -> str:
    """从完整（非流式）响应对象中提取全文。"""
    if protocol == "openai_responses":
        return response_text(data)
    if protocol == "openai_chat":
        choices = data["choices"]
        return str(choices[0]["message"].get("content") or "")
    return "".join(str(block.get("text") or "") for block in data["content"] if block.get("type") == "text")


def call_protocol(
    *,
    protocol: str,
    base_url: str,
    full_url: bool = False,
    model: str,
    api_key: str,
    messages: list[dict],
    system: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    anthropic_version: str | None = None,
    custom_headers: Mapping[str, str] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    reasoning_template_id: str | None = None,
    reasoning_probe: object = None,
) -> AdapterResult:
    """按协议调用模型；显式模板使用已验证后台档位，未配置时保持旧协议兼容。"""
    if protocol not in SUPPORTED_PROTOCOLS:
        raise ProtocolCallError("VALIDATION", f"协议不受支持：{protocol}")

    try:
        max_tokens, template_options = background_reasoning(
            template_id=reasoning_template_id, probe=reasoning_probe,
            base_url=base_url, model=model, protocol=protocol, max_tokens=max_tokens,
        )
        url = model_request_url(base_url, protocol, full_url=full_url)
        parsed_url = urlsplit(url)
        if not parsed_url.hostname:
            raise ValueError("缺少主机名")
        _assert_endpoint_target(parsed_url.hostname)
    except TemplateConfigError as exc:
        raise ProtocolCallError("VALIDATION", str(exc)) from exc
    except ValueError as exc:
        raise ProtocolCallError("VALIDATION", "模型服务地址不合法") from exc
    base = base_url
    headers = {"Content-Type": "application/json"}

    if protocol == "openai_chat":
        chat: list[dict] = ([{"role": "system", "content": system}] if system else []) + list(messages)
        body: dict = {
            "model": model,
            "messages": chat,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # 推理模型默认输出 thinking 块，小预算下会吃掉全部输出 tokens 导致正文为空。
        # 与 api 侧一致：xiaomimimo 系列与阿里云 MaaS 网关（deepseek-v4 / glm 等）显式关闭思考提速并避免正文为空
        if not reasoning_template_id and ("xiaomimimo" in base or is_aliyun_maas_url(base)):
            body["thinking"] = {"type": "disabled"}
        headers["Authorization"] = f"Bearer {api_key}"

    elif protocol == "openai_responses":
        body = response_body(model=model, messages=messages, system=system,
                             temperature=temperature, max_tokens=max_tokens)
        headers["Authorization"] = f"Bearer {api_key}"
    else:  # anthropic_messages
        body = {
            "model": model,
            "messages": list(messages),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if system:
            body["system"] = system
        # 推理模型默认输出 thinking 块，小预算下会吃掉全部输出 tokens 导致正文为空。
        # 阿里云 MaaS 网关（deepseek-v4 / glm 等）显式关闭思考，保证评测正文非空
        if not reasoning_template_id and is_aliyun_maas_url(base):
            body["thinking"] = {"type": "disabled"}
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = anthropic_version or "2023-06-01"

    try:
        headers.update(sanitize_custom_headers(custom_headers))
    except ValueError as exc:
        raise ProtocolCallError("VALIDATION", str(exc)) from exc

    if reasoning_template_id:
        apply_template_options(body, template_options, protocol, max_tokens)
    started = time.perf_counter()
    try:
        data = _post_json(url, body, headers, timeout_s)
    except (ValueError, TypeError) as exc:
        raise ProtocolCallError("UPSTREAM", "上游响应结构异常") from exc
    except HTTPError as exc:
        # 仅回显状态码，绝不把请求头（含 Key）或上游原文带入异常信息
        raise ProtocolCallError("UPSTREAM", f"上游返回 {exc.code}") from exc
    except TimeoutError as exc:
        raise ProtocolCallError("TIMEOUT", "上游调用超时") from exc
    except URLError as exc:
        reason = str(getattr(exc, "reason", "")).lower()
        if "timed out" in reason:
            raise ProtocolCallError("TIMEOUT", "上游调用超时") from exc
        raise ProtocolCallError("UPSTREAM", "上游连接失败") from exc
    except (OSError, HTTPException) as exc:
        # 连接被重置、响应体读到一半断开（IncompleteRead / RemoteDisconnected）
        # 都是上游问题，不能落成 INTERNAL 让人以为是平台缺陷。
        raise ProtocolCallError("UPSTREAM", "上游连接中断") from exc

    latency_ms = round((time.perf_counter() - started) * 1000)
    try:
        text = _full_text(protocol, data)
        usage = response_usage(data) if protocol == "openai_responses" else _norm_usage(data, anthropic=protocol == "anthropic_messages")
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise ProtocolCallError("UPSTREAM", "上游响应结构异常") from exc

    return AdapterResult(
        text=text,
        usage=usage,
        raw=data,
        latency_ms=latency_ms,
        finish_reason=_finish_reason(protocol, data),
    )
