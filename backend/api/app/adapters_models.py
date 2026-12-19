"""上游模型列表探测与 Base URL 归一化（从 adapters 拆出）。

只负责「向协议端点问可用模型」这一件事，与具体协议调用（chat/completions、
messages、responses）解耦；协议适配层复用 service_base_url 生成真实端点。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from shared.model_headers import sanitize_custom_headers
from shared.model_urls import same_origin

from .errors import AppError, ErrorCode

# 模型目录只接受小型 JSON；限制单次响应体与墙钟总时长，避免慢速滴流或大包耗尽线程池。
MAX_MODEL_LIST_BYTES = 5 * 1024 * 1024
MODEL_LIST_TOTAL_TIMEOUT_S = 30.0

# new-api 系中转站常用 supported_endpoint_types 标注模型的主接口类型；首项命中
# 这些类型时不适合作为对话/Agent 模型，目录探测默认过滤（可用开关保留）。
_NON_CHAT_ENDPOINT_TYPES = frozenset(
    {"image-generation", "openai-video", "embeddings", "jina-rerank"}
)

# 常见的 Anthropic 协议兼容子路径，按长度降序确保最长后缀优先匹配。
_KNOWN_ANTHROPIC_COMPAT_SUFFIXES = (
    "/api/claudecode",
    "/api/anthropic",
    "/apps/anthropic",
    "/api/coding",
    "/claudecode",
    "/anthropic",
    "/step_plan",
    "/coding",
    "/claude",
)


class _ValidatedRedirectHandler(HTTPRedirectHandler):
    """每次重定向都重新执行端点安全校验，禁止跳往内网/元数据地址或带凭据目标。"""

    def __init__(self, validate_url: Callable[[str], None]) -> None:
        """保存调用方提供的 URL 校验器（与初始端点同一套规则）。"""
        super().__init__()
        self._validate_url = validate_url

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        """先校验解析后的目标地址，再交给标准处理器发起下一跳。"""
        target = urljoin(req.full_url, str(newurl))
        parsed = urlsplit(target)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise AppError(ErrorCode.VALIDATION, "上游重定向地址不合法")
        # 携带模型凭据的请求只允许同源跳转；跨源重定向不得转发 Authorization/x-api-key。
        if not same_origin(req.full_url, target):
            raise AppError(ErrorCode.VALIDATION, "禁止跨源重定向")
        self._validate_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)


def _read_limited(response, deadline: float) -> bytes:
    """按单次 read1 分块读取并同时执行大小与墙钟总时限。"""
    reader = getattr(response, "read1", None)
    if not callable(reader):
        reader = response.read
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("模型目录探测总超时")
        chunk = reader(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_MODEL_LIST_BYTES:
            raise ValueError("模型目录响应过大")
        chunks.append(chunk)
    return b"".join(chunks)


def service_base_url(base_url: str) -> str:
    """规范化协议服务根地址，智能剥离常见后缀（如 /v1/models、/models、/chat/completions、/messages 等）。

    三种协议的具体端点由本适配器统一追加相应路径段。协议档常见的
    OpenAI 兼容地址通常带 /v1，因此这里会智能剥离末尾的子路径与版本段，
    避免真实请求错误落到 /models/v1/models、/v1/v1/... 等错误地址；不修改数据库中用户保存的原值。
    """
    base = base_url.strip().rstrip("/")
    for suffix in (
        "/chat/completions",
        "/responses",
        "/messages",
        "/models",
        "/v1/models",
        "/v1/chat/completions",
        "/v1/messages",
        "/api/tags",
        "/api/v1/models",
    ):
        if base.endswith(suffix):
            base = base[: -len(suffix)].rstrip("/")
            break
    if base.endswith("/v1"):
        base = base[:-3].rstrip("/")
    return base

def _anthropic_model_list_roots(base_url: str) -> list[str]:
    """为挂在子路径上的 Anthropic 兼容网关推导宿主根模型列表候选地址。

    DeepSeek（``…/anthropic``）、Kimi、智谱等官方把 Anthropic 协议发布在
    前缀子路径下，``/v1/models`` 模型列表仍位于宿主根或上一级路径；这里只
    生成候选 URL 供逐个尝试，不修改协议档中保存的原值。
    """
    parsed = urlsplit(base_url)
    segments = [seg for seg in parsed.path.split("/") if seg]
    if not segments:
        return []
    origin = f"{parsed.scheme}://{parsed.netloc}"
    roots: list[str] = []
    # 先去掉最后一段得到上一级路径，再回退到宿主根；重复候选由调用方去重。
    for depth in (len(segments) - 1, 0):
        prefix = "/" + "/".join(segments[:depth]) if depth else ""
        candidate = f"{origin}{prefix}"
        if candidate != base_url and candidate not in roots:
            roots.append(candidate)
    return roots


def _aliyun_anthropic_catalog_url(base_url: str) -> str | None:
    """阿里云系 Anthropic 网关（路径以 /apps/anthropic 结尾）的同源目录兜底。

    阿里云百炼、千问AI平台与 QwenCloud 的 ``/apps/anthropic`` 只发布
    ``/v1/messages``，模型目录位于同源 OpenAI 兼容入口
    ``/compatible-mode/v1/models``，可用同一凭据列出账号可用模型；这里只生成
    候选地址，不修改协议档保存的原值。新域名（qianwenaiapi.com /
    qwencloudapi.com）与旧域名同样适用。
    """
    parsed = urlsplit(base_url)
    if parsed.path.rstrip("/").endswith("/apps/anthropic"):
        return f"{parsed.scheme}://{parsed.netloc}/compatible-mode/v1/models"
    return None


def _ends_with_version_segment(url: str) -> bool:
    """判断地址是否以 OpenAI 风格版本段（如 /v1、/v4）结尾。"""
    last = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return last.startswith("v") and len(last) > 1 and last[1:].isdigit()


def _strip_anthropic_compat_suffix(base_url: str) -> str | None:
    """剥离已知 Anthropic 兼容子路径，返回同源剩余根地址。"""
    parsed = urlsplit(base_url)
    path = parsed.path.rstrip("/")
    for suffix in _KNOWN_ANTHROPIC_COMPAT_SUFFIXES:
        if path.endswith(suffix):
            root = path[: -len(suffix)].rstrip("/")
            return urlunsplit((parsed.scheme, parsed.netloc, root, "", ""))
    return None


def _add_candidate(candidates: list[str], url: str) -> None:
    """仅登记 http(s) 绝对地址并保持首次出现顺序去重。"""
    if url and (url.startswith("http://") or url.startswith("https://")) and url not in candidates:
        candidates.append(url)


def _model_list_candidates(
    protocol: str,
    base_url: str,
    models_url: str | None = None,
) -> list[str]:
    """构造模型目录候选地址；顺序与 cc-switch 的兼容约定保持一致。

    1. 显式 ``models_url`` 覆盖时只尝试该地址（调用方必须先完成同源/SSRF 校验）。
    2. 版本段优先：``/v4`` 先试 ``/v4/models`` 再兜底 ``/v1/models``。
    3. Anthropic 子路径剥离后回填宿主根/上一级路径，并处理阿里云 ``/apps/anthropic``
       到同源 ``compatible-mode/v1/models`` 的目录回退。
    4. 最后保留原始地址及其 ``/models`` 变体，兼容直接给出目录根的场景。
    """
    override = (models_url or "").strip()
    if override:
        return [override]

    raw = base_url.strip().rstrip("/")
    base = service_base_url(raw)
    candidates: list[str] = []

    if _ends_with_version_segment(base):
        _add_candidate(candidates, f"{base}/models")
        if not base.lower().endswith("/v1"):
            _add_candidate(candidates, f"{base}/v1/models")
    else:
        _add_candidate(candidates, f"{base}/v1/models")
        if protocol == "anthropic_messages":
            _add_candidate(candidates, f"{base}/models")
            _add_candidate(candidates, f"{base}/api/v1/models")
        else:
            _add_candidate(candidates, f"{base}/models")
            _add_candidate(candidates, f"{base}/api/tags")
            _add_candidate(candidates, f"{base}/api/v1/models")

    if protocol == "anthropic_messages":
        # 阿里云系 /apps/anthropic 只开放 Messages，目录在同源 compatible-mode。
        aliyun_catalog = _aliyun_anthropic_catalog_url(base)
        if aliyun_catalog:
            _add_candidate(candidates, aliyun_catalog)
        stripped_root = _strip_anthropic_compat_suffix(base)
        if stripped_root:
            _add_candidate(candidates, f"{stripped_root}/v1/models")
            _add_candidate(candidates, f"{stripped_root}/models")
        for root in _anthropic_model_list_roots(base):
            _add_candidate(candidates, f"{root}/v1/models")
            _add_candidate(candidates, f"{root}/models")

    # 部分网关直接以 Base URL 或 {Base URL}/models 暴露目录；放在已知候选之后，
    # 避免原始地址返回 400/405 时抢在正确候选前失败。
    _add_candidate(candidates, raw)
    if not raw.endswith("/models"):
        _add_candidate(candidates, f"{raw}/models")
    return candidates


def _is_non_chat_model(item: Mapping[str, object]) -> bool:
    """按 new-api 声明的主接口类型过滤非对话模型；无声明或形状异常保留。"""
    raw_types = item.get("supported_endpoint_types")
    if not isinstance(raw_types, list) or not raw_types:
        return False
    first = raw_types[0]
    return isinstance(first, str) and first.strip().lower() in _NON_CHAT_ENDPOINT_TYPES


def _catalog_items(data: dict | list) -> tuple[list[Mapping[str, object]], bool]:
    """提取目录条目并返回是否按 models[] 目录语义优先读取 slug。"""
    if isinstance(data, list):
        return [item for item in data if isinstance(item, Mapping)], False
    for key in ("data", "models", "items"):
        raw_items = data.get(key)
        if isinstance(raw_items, dict) and key == "models":
            raw_items = raw_items.get("models")
        if isinstance(raw_items, list):
            return [item for item in raw_items if isinstance(item, Mapping)], key == "models"
    return [], False


def _catalog_model_entry(
    item: Mapping[str, object],
    *,
    default_owner: str,
    prefer_slug: bool,
) -> dict | None:
    """把一条上游目录记录归一成平台 RemoteModel；无可用标识返回 None。"""
    id_keys = ("slug", "id", "name", "display_name") if prefer_slug else ("id", "slug", "name", "display_name")
    raw_id = next((item.get(key) for key in id_keys if isinstance(item.get(key), str) and item[key].strip()), None)
    if raw_id is None:
        return None
    model_id = str(raw_id).strip()
    if model_id.startswith("models/"):
        model_id = model_id[len("models/"):]
    if not model_id:
        return None
    display = item.get("display_name") or item.get("name") or model_id
    display_name = str(display).strip() or model_id
    if display_name.startswith("models/"):
        display_name = display_name[len("models/"):] or model_id
    owned_by = item.get("owned_by") or item.get("root") or default_owner
    model_item: dict[str, object] = {
        "id": model_id,
        "name": display_name,
        "owned_by": str(owned_by),
    }
    parameters = _remote_model_parameters(item)
    if parameters:
        model_item["parameters"] = parameters
    return model_item


def _remote_model_parameters(item: Mapping[str, object]) -> list[dict[str, object]]:
    """保留上游模型目录声明的可选请求字段，供前端构造模型规格。"""
    raw_parameters = item.get("parameters")
    if not isinstance(raw_parameters, list):
        return []
    parameters: list[dict[str, object]] = []
    for raw_parameter in raw_parameters:
        if not isinstance(raw_parameter, Mapping):
            continue
        parameter_id = str(raw_parameter.get("id") or "").strip()
        raw_values = raw_parameter.get("values")
        if not parameter_id or not isinstance(raw_values, list):
            continue
        values = [str(value) for value in raw_values if isinstance(value, str | int | float | bool)]
        if values:
            parameters.append({"id": parameter_id, "values": values})
    return parameters

def fetch_remote_models(
    *,
    protocol: str,
    base_url: str,
    api_key: str | None = None,
    anthropic_version: str | None = None,
    timeout_s: float = 15.0,
    total_timeout_s: float = MODEL_LIST_TOTAL_TIMEOUT_S,
    validate_url: Callable[[str], None] | None = None,
    models_url: str | None = None,
    include_non_chat_models: bool = False,
    custom_headers: Mapping[str, object] | None = None,
) -> list[dict]:
    """从目标服务端点动态获取可用模型列表（如 /v1/models）。

    统一返回结构：``[{"id": "模型标识", "name": "显示名称", "owned_by": "所属供应商/系统"}]``。
    真实调用远程端点解析实际可用模型，不返回硬编码假数据。传入 ``validate_url`` 时，
    每跳重定向都会重新执行 SSRF 校验，并限制总耗时与响应大小。
    """
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "ai-eval-platform/1.0",
    }
    if api_key:
        if protocol == "anthropic_messages":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = anthropic_version or "2023-06-01"
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            headers["Authorization"] = f"Bearer {api_key}"
    try:
        headers.update(sanitize_custom_headers(custom_headers))
    except ValueError as exc:
        raise AppError(ErrorCode.VALIDATION, str(exc)) from exc

    urls_to_try = _model_list_candidates(protocol, base_url, models_url)

    last_error: Exception | None = None
    data: dict | list | None = None
    deadline = time.monotonic() + max(0.1, float(total_timeout_s))
    # 有校验器时使用逐跳校验重定向的 opener；无校验器的直调保留可替换的 urlopen。
    opener = build_opener(_ValidatedRedirectHandler(validate_url)) if validate_url is not None else None
    for url in urls_to_try:
        if time.monotonic() >= deadline:
            last_error = TimeoutError("模型目录探测总超时")
            break
        if validate_url is not None:
            validate_url(url)
        remaining = max(0.1, deadline - time.monotonic())
        try:
            req = Request(url, headers=headers, method="GET")
            open_request = opener.open if opener is not None else urlopen
            with open_request(req, timeout=min(timeout_s, remaining)) as response:
                raw_bytes = _read_limited(response, deadline)
                data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                if isinstance(data, dict | list):
                    break
        except AppError:
            # URL/重定向安全校验失败必须直接拒绝，不能吞掉后伪装成上游错误。
            raise
        except HTTPError as exc:
            last_error = exc
            if exc.code in (401, 403):
                raise AppError(ErrorCode.UNAUTHORIZED, f"上游鉴权失败 ({exc.code})，请检查 API Key 凭据") from exc
            if exc.code not in (404, 405):
                # 与 cc-switch 一致：只有路径不存在/方法不允许才继续尝试候选，
                # 429/5xx 等真实上游故障立即暴露，避免被后续 404 覆盖成误导提示。
                raise AppError(
                    ErrorCode.UPSTREAM,
                    f"上游服务返回 HTTP {exc.code}，无法获取模型列表",
                ) from exc
            continue
        except TimeoutError as exc:
            last_error = exc
            if time.monotonic() >= deadline:
                break
            continue
        except URLError as exc:
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            if time.monotonic() >= deadline:
                break
            continue

    models_list: list[dict] = []
    catalog_shape = False
    if isinstance(data, dict | list):
        items, prefer_slug = _catalog_items(data)
        catalog_shape = isinstance(data, list) or any(key in data for key in ("data", "models", "items"))
        default_owner = (
            "anthropic"
            if protocol == "anthropic_messages"
            else ("ollama" if isinstance(data, dict) and "models" in data and isinstance(data.get("models"), list) else "remote")
        )
        for item in items:
            if not include_non_chat_models and _is_non_chat_model(item):
                continue
            model_item = _catalog_model_entry(
                item,
                default_owner=default_owner,
                prefer_slug=prefer_slug,
            )
            if model_item is not None:
                models_list.append(model_item)

    if models_list or catalog_shape:
        # 去重并排序
        seen_ids: set[str] = set()
        deduped: list[dict] = []
        for m in models_list:
            if m["id"] not in seen_ids:
                seen_ids.add(m["id"])
                deduped.append(m)
        deduped.sort(key=lambda x: x["id"].lower())
        return deduped

    if last_error:
        if isinstance(last_error, HTTPError):
            if last_error.code in (401, 403):
                raise AppError(ErrorCode.UNAUTHORIZED, f"上游鉴权失败 ({last_error.code})，请检查 API Key 凭据") from last_error
            if last_error.code == 404:
                raise AppError(
                    ErrorCode.NOT_FOUND,
                    "目标服务端点未开放模型列表接口 (HTTP 404)。请检查 Base URL 地址或直接在输入框手动填入模型标识名（如 claude-3-7-sonnet-20250219、gpt-4o 等）",
                ) from last_error
            raise AppError(ErrorCode.UPSTREAM, f"上游服务返回 HTTP {last_error.code}，无法获取模型列表") from last_error
        if isinstance(last_error, TimeoutError):
            raise AppError(ErrorCode.TIMEOUT, "获取模型列表超时，请检查服务端点网络") from last_error
        if isinstance(last_error, URLError):
            raise AppError(ErrorCode.UPSTREAM, f"连接上游端点失败: {getattr(last_error, 'reason', last_error)}") from last_error
        raise AppError(ErrorCode.UPSTREAM, f"无法从端点获取模型列表: {last_error}") from last_error
    raise AppError(ErrorCode.UPSTREAM, "端点未返回可解析的模型列表，请检查端点地址或手动输入模型标识名")
