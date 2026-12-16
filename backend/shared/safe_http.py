"""API 与 Worker 共用的受控出站请求工具。

模型端点默认允许内网自建网关，但链路本地/云元数据地址必须无条件拒绝；
对携带模型凭据的调用默认不跟随重定向，避免 302 把 Authorization/x-api-key
转发到未审核主机或内网目标。
"""

from __future__ import annotations

import ipaddress
import socket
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
