"""受控供应商额度/余额查询。

只对已核对的第一方官方地址发起固定 GET 请求，不接收用户输入 URL，不跨域名转发
协议档凭据。其它供应商明确返回 supported=false，由用户前往控制台查看，不伪造
余额或额度数字。
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from shared.safe_http import open_no_redirect, read_bounded

QUOTA_TIMEOUT_SECONDS = 12.0
QUOTA_MAX_RESPONSE_BYTES = 256 * 1024


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _console_url(base_url: str) -> str | None:
    host = (urlsplit(base_url).hostname or "").lower()
    if host.endswith("deepseek.com"):
        return "https://platform.deepseek.com/usage"
    if host.endswith("kimi.com") or host.endswith("kimi.ai"):
        return "https://platform.kimi.com/"
    if host.endswith("qianwenaiapi.com") or host.endswith("aliyuncs.com"):
        return "https://platform.qianwenai.com/"
    if host.endswith("qwencloudapi.com") or host.endswith("qwencloud.com"):
        return "https://home.qwencloud.com/"
    if host.endswith("minimax.cn") or host.endswith("minimaxi.com") or host.endswith("minimax.io"):
        return "https://platform.minimax.cn/"
    if host.endswith("bigmodel.cn") or host.endswith("z.ai"):
        return "https://open.bigmodel.cn/"
    return None


def _quota_provider(base_url: str) -> str | None:
    parsed = urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if host == "api.deepseek.com":
        return "deepseek"
    if host in {"api.kimi.com", "api.kimi.ai"} and "coding" in path:
        return "kimi_coding"
    return None


def _json_get(url: str, api_key: str) -> tuple[int, Any]:
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "ai-eval-platform/1.0",
        },
        method="GET",
    )
    deadline = time.monotonic() + QUOTA_TIMEOUT_SECONDS
    with open_no_redirect(request, timeout=QUOTA_TIMEOUT_SECONDS) as response:
        raw = read_bounded(response, deadline=deadline, limit=QUOTA_MAX_RESPONSE_BYTES)
        status = int(getattr(response, "status", 200) or 200)
    return status, json.loads(raw.decode("utf-8", errors="strict"))


def _query_deepseek(api_key: str) -> dict[str, Any]:
    status, payload = _json_get("https://api.deepseek.com/user/balance", api_key)
    if status == 200 and isinstance(payload, dict):
        infos = payload.get("balance_infos")
        balances: list[dict[str, Any]] = []
        if isinstance(infos, list):
            for info in infos:
                if not isinstance(info, dict):
                    continue
                currency = str(info.get("currency") or "CNY")
                total = _number(info.get("total_balance"))
                if total is None:
                    continue
                balances.append(
                    {
                        "currency": currency,
                        "total": total,
                        "granted": _number(info.get("granted_balance")),
                        "topped_up": _number(info.get("topped_up_balance")),
                    }
                )
        if any(item["total"] > 0 for item in balances):
            balances = [item for item in balances if item["total"] > 0]
        if balances:
            return {
                "supported": True,
                "ok": True,
                "provider": "deepseek",
                "kind": "balance",
                "balances": balances,
                "is_available": payload.get("is_available"),
                "message": "余额查询成功",
                "queried_at": datetime.now(UTC).isoformat(),
            }
    return _unsupported_or_error("deepseek", "额度接口未返回有效余额", "UPSTREAM")


def _reset_time(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, int | float) and not isinstance(value, bool):
        timestamp = float(value)
        if timestamp > 10**11:
            timestamp /= 1000
        try:
            return datetime.fromtimestamp(timestamp, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _append_tier(tiers: list[dict[str, Any]], name: str, limit: float, remaining: float,
                 resets_at: str | None) -> None:
    used = max(limit - remaining, 0.0)
    utilization = round(used / limit * 100, 2) if limit > 0 else 0.0
    tiers.append({"name": name, "utilization_percent": utilization, "resets_at": resets_at})


def _query_kimi_coding(host: str, api_key: str) -> dict[str, Any]:
    base = f"https://{host}/coding/v1"
    status, payload = _json_get(f"{base}/usages", api_key)
    if status == 200 and isinstance(payload, dict):
        tiers: list[dict[str, Any]] = []
        limits = payload.get("limits")
        if isinstance(limits, list):
            for index, item in enumerate(limits):
                detail = item.get("detail") if isinstance(item, dict) else None
                if not isinstance(detail, dict):
                    continue
                limit = _number(detail.get("limit")) or 1.0
                remaining = _number(detail.get("remaining")) or 0.0
                name = "five_hour" if len(limits) == 1 else f"five_hour_{index + 1}"
                _append_tier(tiers, name, limit, remaining, _reset_time(detail.get("resetTime")))
        usage = payload.get("usage")
        if isinstance(usage, dict):
            _append_tier(
                tiers,
                "weekly_limit",
                _number(usage.get("limit")) or 1.0,
                _number(usage.get("remaining")) or 0.0,
                _reset_time(usage.get("resetTime")),
            )
        usages = payload.get("usages")
        if isinstance(usages, dict):
            existing = {tier["name"] for tier in tiers}
            for field_name, tier_name in (
                ("limit_5h", "five_hour"),
                ("limit_7d", "weekly_limit"),
                ("limit_month_total", "month_total"),
                ("limit_month_code", "month_code"),
            ):
                if tier_name in existing:
                    continue
                entry = usages.get(field_name)
                if not isinstance(entry, dict):
                    continue
                ratio = _number(entry.get("used_ratio"))
                if ratio is None or ratio < 0:
                    continue
                tiers.append(
                    {
                        "name": tier_name,
                        "utilization_percent": round(ratio * 100, 2),
                        "resets_at": _reset_time(entry.get("reset_time")),
                    }
                )
        return {
            "supported": True,
            "ok": True,
            "provider": "kimi_coding",
            "kind": "coding_plan",
            "tiers": tiers,
            "message": "额度查询成功" if tiers else "额度接口未返回可展示窗口",
            "queried_at": datetime.now(UTC).isoformat(),
        }
    return _unsupported_or_error("kimi_coding", "额度接口未返回有效额度", "UPSTREAM")


def _unsupported_or_error(provider: str | None, message: str, code: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "supported": provider is not None,
        "ok": False,
        "provider": provider,
        "message": message,
        "queried_at": datetime.now(UTC).isoformat(),
    }
    if code:
        result["code"] = code
    return result


def query_profile_quota(base_url: str, api_key: str) -> dict[str, Any]:
    """按官方端点查询余额/额度；未支持供应商返回控制台地址提示。"""
    provider = _quota_provider(base_url)
    if provider is None:
        return {
            "supported": False,
            "ok": False,
            "provider": None,
            "message": "该模型供应商暂不支持平台内额度查询，请前往供应商控制台查看",
            "console_url": _console_url(base_url),
            "queried_at": datetime.now(UTC).isoformat(),
        }
    try:
        if provider == "deepseek":
            return _query_deepseek(api_key)
        host = (urlsplit(base_url).hostname or "").lower()
        return _query_kimi_coding(host, api_key)
    except HTTPError as exc:
        if exc.code in (401, 403):
            return _unsupported_or_error(provider, "额度查询鉴权失败，请检查该协议档的 API Key", "UNAUTHORIZED")
        return _unsupported_or_error(provider, f"额度接口返回 HTTP {exc.code}", "UPSTREAM")
    except TimeoutError:
        return _unsupported_or_error(provider, "额度查询超时，请稍后重试", "TIMEOUT")
    except URLError:
        return _unsupported_or_error(provider, "无法连接额度查询接口", "UPSTREAM")
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return _unsupported_or_error(provider, "额度接口返回格式异常", "UPSTREAM")
