"""协议档自定义请求头的共享校验与序列化。

自定义请求头可能包含网关租户令牌等敏感值，只写入受控环境文件；API 响应只
返回名称，不返回任何值。所有写入与运行时读取都走同一套白名单校验。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

MAX_CUSTOM_HEADERS = 32
MAX_HEADER_NAME_LENGTH = 128
MAX_HEADER_VALUE_LENGTH = 4096

_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_FORBIDDEN_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "upgrade",
        "proxy-connection",
        "proxy-authorization",
        "te",
        "trailer",
        "expect",
    }
)


def sanitize_custom_headers(headers: Mapping[str, object] | None) -> dict[str, str]:
    """校验并归一化自定义请求头；非法名称/值/跳转头直接拒绝。"""
    if not headers:
        return {}
    if not isinstance(headers, Mapping):
        raise ValueError("自定义请求头必须是对象")
    if len(headers) > MAX_CUSTOM_HEADERS:
        raise ValueError(f"自定义请求头最多 {MAX_CUSTOM_HEADERS} 项")
    result: dict[str, str] = {}
    seen: set[str] = set()
    for raw_name, raw_value in headers.items():
        name = str(raw_name).strip()
        if not name or len(name) > MAX_HEADER_NAME_LENGTH or not _HEADER_NAME_RE.fullmatch(name):
            raise ValueError("自定义请求头名称不合法")
        lower = name.lower()
        if lower in _FORBIDDEN_HEADERS:
            raise ValueError(f"请求头 {name} 不允许自定义")
        if lower in seen:
            raise ValueError(f"自定义请求头 {name} 重复")
        if not isinstance(raw_value, str):
            raise ValueError(f"请求头 {name} 的值必须是字符串")
        value = raw_value.strip()
        if len(value) > MAX_HEADER_VALUE_LENGTH:
            raise ValueError(f"请求头 {name} 的值过长")
        if any(ord(ch) < 32 and ch != "\t" or ord(ch) == 127 for ch in value):
            raise ValueError(f"请求头 {name} 的值包含控制字符")
        seen.add(lower)
        result[name] = value
    return result


def encode_custom_headers(headers: Mapping[str, object] | None) -> str:
    """把已校验请求头编码为稳定 JSON 文本，供环境文件保存。"""
    cleaned = sanitize_custom_headers(headers)
    return json.dumps(cleaned, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def parse_stored_custom_headers(raw: object) -> dict[str, str]:
    """解析环境文件中的请求头；损坏内容按空集合处理，不阻断其它配置读取。"""
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return sanitize_custom_headers(parsed)
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}
