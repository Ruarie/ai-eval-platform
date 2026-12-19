"""模型能力与价格目录：本地能力登记表 + models.dev 公共目录缓存。

目录只从固定公网地址读取，不接收用户 URL，也不携带任何用户凭据。相同进程内
缓存 6 小时；失败后 5 分钟内不重复请求，已有旧缓存时继续使用旧快照。价格只
作为参考估算（美元 / 百万 token），不替代供应商账单或套餐额度。
"""

from __future__ import annotations

import gzip
import json
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from shared.model_capabilities import lookup_model_capability, normalize_capability_model_id
from shared.model_provider import detect_provider

MODELS_DEV_URL = "https://models.dev/api.json"
MODELS_DEV_TTL_SECONDS = 6 * 60 * 60
MODELS_DEV_RETRY_SECONDS = 5 * 60
MODELS_DEV_TIMEOUT_SECONDS = 15.0
MODELS_DEV_MAX_BYTES = 32 * 1024 * 1024

_REQUEST_SEGMENTS = frozenset({"responses", "messages"})
_HOST_ALIASES = {
    # 阿里云百炼 / 千问 Token Plan / QwenCloud 的兼容域名归一到 models.dev 条目。
    "token-plan.cn-beijing.maas.aliyuncs.com": "token-plan.maas.qianwenaiapi.com",
    "token-plan.ap-southeast-1.maas.aliyuncs.com": "token-plan.maas.qwencloudapi.com",
    "maas.qianwenaiapi.com": "dashscope.aliyuncs.com",
    "maas.qwencloudapi.com": "dashscope-intl.aliyuncs.com",
}
_CODING_HOSTS = frozenset(
    {"coding.dashscope.aliyuncs.com", "coding-intl.dashscope.aliyuncs.com"}
)


class ModelCatalogError(RuntimeError):
    """models.dev 目录不可用；只携带安全分类，不暴露上游响应正文。"""


@dataclass(frozen=True, slots=True)
class CatalogSnapshot:
    """一次成功同步的规范化目录快照。"""

    providers: dict[str, dict[str, object]]
    endpoint_index: dict[str, tuple[str, ...]]
    model_index: dict[str, tuple[tuple[str, str, dict[str, object]], ...]]
    vendor_ids: frozenset[str]
    synced_at: datetime
    model_count: int


_LOCK = threading.RLock()
_SNAPSHOT: CatalogSnapshot | None = None
_SNAPSHOT_MONOTONIC = 0.0
_LAST_FAILURE_MONOTONIC = 0.0


def _is_version_segment(value: str) -> bool:
    if len(value) < 2 or value[0] != "v":
        return False
    digits = value[1:]
    if digits.isdigit():
        return True
    for suffix in ("alpha", "beta"):
        if digits.startswith(suffix) and digits[len(suffix):].isdigit():
            return True
    return False


def normalize_catalog_endpoint(url: str | None) -> str | None:
    """归一化模型端点并应用已知阿里云兼容域名/路径映射。"""
    raw = (url or "").strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    host = _HOST_ALIASES.get(host, host)
    segments = [segment.lower() for segment in parsed.path.split("/") if segment]
    while segments:
        last = segments[-1]
        if last == "completions" and len(segments) >= 2 and segments[-2] == "chat":
            segments.pop()
            segments.pop()
        elif last in _REQUEST_SEGMENTS or _is_version_segment(last):
            segments.pop()
        else:
            break
    if host in _CODING_HOSTS and segments[-2:] == ["apps", "anthropic"]:
        segments = segments[:-2]
    elif segments[-2:] == ["apps", "anthropic"]:
        segments = [*segments[:-2], "compatible-mode"]
    return "/".join([host, *segments])


def normalize_catalog_model_id(model_id: str) -> str:
    """模型目录查找键：与能力登记表及前端预设保持同一归一化规则。"""
    return normalize_capability_model_id(model_id)


def _pos_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    parsed = value if isinstance(value, int) else None
    if parsed is None and isinstance(value, float) and value.is_integer():
        parsed = int(value)
    if parsed is None and isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    return parsed if parsed is not None and parsed > 0 else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    parsed = float(value)
    return parsed if parsed >= 0 else None


def _string_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    items = [str(item).strip().lower() for item in value if isinstance(item, str) and item.strip()]
    return tuple(dict.fromkeys(items))


def _normalize_model(model_id: str, raw: Mapping[str, object]) -> dict[str, object]:
    limit = raw.get("limit") if isinstance(raw.get("limit"), Mapping) else {}
    modalities = raw.get("modalities") if isinstance(raw.get("modalities"), Mapping) else {}
    cost_raw = raw.get("cost") if isinstance(raw.get("cost"), Mapping) else {}
    input_cost = _number(cost_raw.get("input"))
    output_cost = _number(cost_raw.get("output"))
    efforts: list[str] = []
    raw_options = raw.get("reasoning_options")
    if isinstance(raw_options, list):
        for option in raw_options:
            if not isinstance(option, Mapping) or option.get("type") != "effort":
                continue
            values = option.get("values")
            if isinstance(values, list):
                efforts.extend(
                    str(item).strip().lower()
                    for item in values
                    if isinstance(item, str) and item.strip()
                )
    entry: dict[str, object] = {
        "model_id": model_id,
        "display_name": str(raw.get("name") or model_id),
    }
    for key, source in (
        ("context_window", limit.get("context")),
        ("max_output_tokens", limit.get("output")),
    ):
        parsed = _pos_int(source)
        if parsed is not None:
            entry[key] = parsed
    if isinstance(raw.get("reasoning"), bool):
        entry["reasoning"] = raw["reasoning"]
    levels = tuple(dict.fromkeys(efforts))
    if levels:
        entry["reasoning_levels"] = list(levels)
    for key, source in (("input_modalities", modalities.get("input")),
                        ("output_modalities", modalities.get("output"))):
        values = _string_list(source)
        if values:
            entry[key] = list(values)
    if isinstance(raw.get("tool_call"), bool):
        entry["supports_tool_call"] = raw["tool_call"]
    if input_cost is not None and output_cost is not None:
        entry["cost"] = {
            "input": input_cost,
            "output": output_cost,
            **({"cache_read": cache_read} if (cache_read := _number(cost_raw.get("cache_read"))) is not None else {}),
            **({"cache_write": cache_write} if (cache_write := _number(cost_raw.get("cache_write"))) is not None else {}),
        }
    canonical = raw.get("canonical_model_id")
    if isinstance(canonical, str) and "/" in canonical:
        entry["canonical_model_id"] = canonical
    return entry


def _build_snapshot(raw: Mapping[str, object]) -> CatalogSnapshot:
    providers: dict[str, dict[str, object]] = {}
    endpoint_index: dict[str, list[str]] = {}
    model_index: dict[str, list[tuple[str, str, dict[str, object]]]] = {}
    model_count = 0
    for provider_id, provider_raw in raw.items():
        if not isinstance(provider_id, str) or not isinstance(provider_raw, Mapping):
            continue
        models_raw = provider_raw.get("models")
        if not isinstance(models_raw, Mapping):
            continue
        models: dict[str, dict[str, object]] = {}
        for model_id, model_raw in models_raw.items():
            if not isinstance(model_id, str) or not isinstance(model_raw, Mapping):
                continue
            entry = _normalize_model(model_id, model_raw)
            models[model_id] = entry
            model_count += 1
            model_index.setdefault(normalize_catalog_model_id(model_id), []).append(
                (provider_id, model_id, entry)
            )
            canonical = entry.get("canonical_model_id")
            if isinstance(canonical, str) and "/" in canonical:
                canonical_model = canonical.split("/", 1)[1]
                if normalize_catalog_model_id(canonical_model) != normalize_catalog_model_id(model_id):
                    model_index.setdefault(normalize_catalog_model_id(canonical_model), []).append(
                        (provider_id, model_id, entry)
                    )
        endpoint = normalize_catalog_endpoint(
            provider_raw.get("api") if isinstance(provider_raw.get("api"), str) else None
        )
        if endpoint:
            endpoint_index.setdefault(endpoint, []).append(provider_id)
        providers[provider_id] = {"api": provider_raw.get("api"), "endpoint": endpoint, "models": models}
    vendor_ids = frozenset(
        canonical.split("/", 1)[0]
        for provider in providers.values()
        for entry in provider["models"].values()  # type: ignore[union-attr]
        if isinstance(canonical := entry.get("canonical_model_id"), str)
        and "/" in canonical
        and canonical.split("/", 1)[0] in providers
    )
    return CatalogSnapshot(
        providers=providers,
        endpoint_index={key: tuple(dict.fromkeys(value)) for key, value in endpoint_index.items()},
        model_index={key: tuple(value) for key, value in model_index.items()},
        vendor_ids=vendor_ids,
        synced_at=datetime.now(UTC),
        model_count=model_count,
    )


def _read_limited(response: object) -> bytes:
    reader = getattr(response, "read", None)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = reader(64 * 1024) if callable(reader) else b""
        if not chunk:
            break
        total += len(chunk)
        if total > MODELS_DEV_MAX_BYTES:
            raise ModelCatalogError("models.dev 目录响应过大")
        chunks.append(chunk)
    return b"".join(chunks)


def _fetch_models_dev_payload() -> Mapping[str, object]:
    """从固定地址拉取 models.dev 原始 JSON；测试可替换本函数。"""
    request = Request(
        MODELS_DEV_URL,
        headers={
            "User-Agent": "ai-eval-platform/1.0",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=MODELS_DEV_TIMEOUT_SECONDS) as response:  # noqa: S310 固定公网地址
            raw = _read_limited(response)
            encoding = str(response.headers.get("Content-Encoding") or "").lower()
            if encoding == "gzip":
                raw = gzip.decompress(raw)
                if len(raw) > MODELS_DEV_MAX_BYTES:
                    raise ModelCatalogError("models.dev 目录解压后过大")
            elif encoding not in {"", "identity"}:
                raise ModelCatalogError("models.dev 返回了不支持的压缩格式")
        payload = json.loads(raw.decode("utf-8", errors="strict"))
    except ModelCatalogError:
        raise
    except Exception as exc:
        raise ModelCatalogError("models.dev 目录同步失败") from exc
    if not isinstance(payload, Mapping):
        raise ModelCatalogError("models.dev 目录格式异常")
    return payload


def sync_catalog(*, force: bool = True) -> CatalogSnapshot:
    """同步 models.dev 目录；并发请求串行化，失败时有旧快照则继续使用。"""
    global _SNAPSHOT, _SNAPSHOT_MONOTONIC, _LAST_FAILURE_MONOTONIC
    now = time.monotonic()
    with _LOCK:
        if (
            not force
            and _SNAPSHOT is not None
            and now - _SNAPSHOT_MONOTONIC < MODELS_DEV_TTL_SECONDS
        ):
            return _SNAPSHOT
        if now - _LAST_FAILURE_MONOTONIC < MODELS_DEV_RETRY_SECONDS and _SNAPSHOT is not None:
            return _SNAPSHOT
        if now - _LAST_FAILURE_MONOTONIC < MODELS_DEV_RETRY_SECONDS and not force:
            raise ModelCatalogError("models.dev 目录暂不可用")
        try:
            raw = _fetch_models_dev_payload()
            snapshot = _build_snapshot(raw)
        except ModelCatalogError:
            _LAST_FAILURE_MONOTONIC = time.monotonic()
            if _SNAPSHOT is not None:
                return _SNAPSHOT
            raise
        _SNAPSHOT = snapshot
        _SNAPSHOT_MONOTONIC = time.monotonic()
        _LAST_FAILURE_MONOTONIC = 0.0
        return snapshot


def get_cached_catalog() -> CatalogSnapshot | None:
    """仅返回已缓存目录，供用量汇总等同步读路径使用，不触发网络。"""
    with _LOCK:
        return _SNAPSHOT


def get_or_load_catalog() -> CatalogSnapshot | None:
    """有缓存用缓存，否则尝试同步；失败返回 None 以便元数据降级。"""
    snapshot = get_cached_catalog()
    if snapshot is not None:
        return snapshot
    try:
        return sync_catalog(force=False)
    except ModelCatalogError:
        return None


def reset_catalog_cache_for_tests() -> None:
    """清空进程内缓存；仅供单测隔离使用。"""
    global _SNAPSHOT, _SNAPSHOT_MONOTONIC, _LAST_FAILURE_MONOTONIC
    with _LOCK:
        _SNAPSHOT = None
        _SNAPSHOT_MONOTONIC = 0.0
        _LAST_FAILURE_MONOTONIC = 0.0


def _find_model(models: Mapping[str, dict[str, object]], model_id: str) -> dict[str, object] | None:
    exact = models.get(model_id)
    if exact is not None:
        return exact
    lower = model_id.lower()
    normalized = normalize_catalog_model_id(model_id)
    normalized_match: dict[str, object] | None = None
    for key, value in models.items():
        if key.lower() == lower:
            return value
        if normalized_match is None and normalize_catalog_model_id(key) == normalized:
            normalized_match = value
    return normalized_match


def _public_entry(entry: Mapping[str, object], *, source: str, provider_id: str | None = None,
                  include_cost: bool) -> dict[str, object]:
    result = dict(entry)
    result.pop("model_id", None)
    result["source"] = source
    if provider_id:
        result["provider_id"] = provider_id
    if not include_cost:
        result.pop("cost", None)
    return result


def _resolve_from_snapshot(
    snapshot: CatalogSnapshot,
    model_id: str,
    base_url: str,
) -> dict[str, object] | None:
    endpoint = normalize_catalog_endpoint(base_url)
    if endpoint:
        for provider_id in snapshot.endpoint_index.get(endpoint, ()):
            provider = snapshot.providers.get(provider_id)
            models = provider.get("models") if isinstance(provider, Mapping) else None
            if not isinstance(models, Mapping):
                continue
            model = _find_model(models, model_id)
            if model is not None:
                return _public_entry(model, source="models.dev", provider_id=provider_id, include_cost=True)
    # 未按端点命中时只使用原厂条目做能力兜底，且不携带价格（不同网关价格不同）。
    normalized = normalize_catalog_model_id(model_id)
    candidates = snapshot.model_index.get(normalized, ())
    pointed: dict[str, dict[str, object]] = {}
    owned: dict[str, dict[str, object]] = {}
    for provider_id, original_id, entry in candidates:
        canonical = entry.get("canonical_model_id")
        if isinstance(canonical, str) and "/" in canonical:
            vendor_id, vendor_model_id = canonical.split("/", 1)
            vendor = snapshot.providers.get(vendor_id)
            vendor_models = vendor.get("models") if isinstance(vendor, Mapping) else None
            if isinstance(vendor_models, Mapping):
                target = _find_model(vendor_models, vendor_model_id)
                if target is not None:
                    pointed[canonical] = target
                    continue
            if vendor_id != provider_id:
                continue
        if provider_id in snapshot.vendor_ids:
            owned[f"{provider_id}/{original_id}"] = entry
    found = pointed if pointed else owned
    if len(found) == 1:
        return _public_entry(next(iter(found.values())), source="models.dev", include_cost=False)
    return None


def resolve_model_metadata(
    model_id: str,
    base_url: str,
    *,
    snapshot: CatalogSnapshot | None = None,
    protocol: str | None = None,
) -> dict[str, object] | None:
    """按登记表优先、models.dev 其次的顺序解析单模型元数据。"""
    model = model_id.strip()
    if not model:
        return None
    provider = detect_provider(base_url, model, protocol or "openai_chat")
    capability = lookup_model_capability(model, provider=provider)
    if capability is not None:
        return capability.public_dict()
    if snapshot is not None:
        return _resolve_from_snapshot(snapshot, model, base_url)
    return None


def resolve_models_dev_pricing(
    model_id: str,
    base_url: str,
    *,
    snapshot: CatalogSnapshot | None,
) -> dict[str, object] | None:
    """仅按同端点 models.dev 条目取价格；不回落到原厂或其它网关价格。"""
    if snapshot is None:
        return None
    endpoint = normalize_catalog_endpoint(base_url)
    if not endpoint:
        return None
    for provider_id in snapshot.endpoint_index.get(endpoint, ()):
        provider = snapshot.providers.get(provider_id)
        models = provider.get("models") if isinstance(provider, Mapping) else None
        if not isinstance(models, Mapping):
            continue
        model = _find_model(models, model_id.strip())
        if model is not None and isinstance(model.get("cost"), Mapping):
            return _public_entry(model, source="models.dev", provider_id=provider_id, include_cost=True)
    return None


def estimate_cost_usd(cost: Mapping[str, object] | None, prompt_tokens: int, completion_tokens: int) -> float | None:
    """按 models.dev 公开单价（美元/百万 token）估算参考费用。"""
    if not isinstance(cost, Mapping):
        return None
    input_price = _number(cost.get("input"))
    output_price = _number(cost.get("output"))
    if input_price is None or output_price is None:
        return None
    total = (prompt_tokens * input_price + completion_tokens * output_price) / 1_000_000
    return round(total, 6)
