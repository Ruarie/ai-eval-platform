"""API 与 Worker 共用的受控出站请求工具。

模型端点默认允许内网自建网关，但链路本地/云元数据地址必须无条件拒绝；
对携带模型凭据的调用默认不跟随重定向，避免 302 把 Authorization/x-api-key
转发到未审核主机或内网目标。
"""

from __future__ import annotations

import ipaddress
import socket
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirectHandler(HTTPRedirectHandler):
    """禁止跟随 HTTP 重定向；3xx 由 urllib 作为 HTTPError 返回给调用方。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        """返回 None 表示不构造下一跳请求，由调用方按上游错误处理。"""
        return None


def assert_not_link_local(host: str) -> None:
    """拒绝链路本地、未指定与多播地址；域名解析失败保持交由连接阶段处理。"""
    try:
        addresses = {host}
        ipaddress.ip_address(host)
    except ValueError:
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
        except OSError:
            return
    for raw in addresses:
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        if addr.is_link_local or addr.is_unspecified or addr.is_multicast:
            raise ValueError("禁止访问链路本地/元数据地址")


def open_no_redirect(request: Request, *, timeout: float):
    """使用禁用重定向的 opener 发起一次性请求。"""
    return build_opener(NoRedirectHandler()).open(request, timeout=timeout)


def read_bounded(
    response: object,
    *,
    deadline: float,
    limit: int,
    chunk_size: int = 65536,
) -> bytes:
    """按墙钟总时限读取至多 ``limit`` 字节的响应体。

    ``socket`` 超时只约束单次读操作，上游慢速滴流会让整次调用无限拖长并长期
    占住请求线程。响应对象提供可调用的 ``read1`` 时按块读取，每轮读取前检查
    ``time.monotonic()`` 是否达到 ``deadline``；没有 ``read1`` 时仅在调用前检查
    一次后一次性读取，兼容简单测试桩（真实 ``HTTPResponse`` 均提供 ``read1``）。
    """
    if limit <= 0:
        return b""
    read_chunk = getattr(response, "read1", None)
    if not callable(read_chunk):
        if time.monotonic() >= deadline:
            raise TimeoutError("响应读取超过总时限")
        return response.read(limit)  # type: ignore[attr-defined]
    chunks: list[bytes] = []
    total = 0
    while total < limit:
        if time.monotonic() >= deadline:
            raise TimeoutError("响应读取超过总时限")
        remaining = limit - total
        data = read_chunk(min(chunk_size, remaining))
        if not data:
            break
        if len(data) > remaining:
            data = data[:remaining]
        chunks.append(data)
        total += len(data)
    return b"".join(chunks)
