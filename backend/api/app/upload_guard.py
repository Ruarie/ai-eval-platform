"""上传接口的有界读取与进程内并发闸门。

Starlette 解析 multipart 后，大文件仍会在 handler 内整块读入内存；本模块在读取前
用声明大小快速拒绝，读取时最多只读 ``limit + 1`` 字节，并用进程内同步并发闸门
限制同时驻留的大上传数量，避免多个大文件把 512MB API 容器打满。
"""

import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager

from fastapi import UploadFile

from .errors import AppError, ErrorCode


async def read_upload_limited(file: UploadFile, limit: int, message: str) -> bytes:
    """在不超过 ``limit`` 字节的范围内读取上传文件；超限抛 VALIDATION 并使用原文案。"""
    declared = getattr(file, "size", None)
    if declared is not None and declared > limit:
        # 已声明超限时不触碰请求流，直接拒绝，保留调用方原有错误文案。
        raise AppError(ErrorCode.VALIDATION, message)
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise AppError(ErrorCode.VALIDATION, message)
    return content


class UploadGate:
    """进程内同步并发闸门：容量满时立即 RATE_LIMITED，不排队、不绑定事件循环。

    使用 ``threading.Lock`` 而不是 ``asyncio.Semaphore``，这样同一闸门可被多个
    请求事件循环（包括测试里独立的 ``asyncio.run``）安全复用。
    """

    def __init__(self, capacity: int = 1) -> None:
        """创建最多允许 ``capacity`` 个上传同时驻留的闸门。"""
        if capacity < 1:
            raise ValueError("上传闸门容量至少为 1")
        self._capacity = capacity
        self._active = 0
        self._lock = threading.Lock()

    @contextmanager
    def slot(self) -> Iterator[None]:
        """占用一个上传名额；退出（包括异常路径）时释放名额。"""
        with self._lock:
            if self._active >= self._capacity:
                raise AppError(ErrorCode.RATE_LIMITED, "当前上传较多，请稍后再试")
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1


# 单请求 50MB 文件加上解析结果与 ORM 写入，峰值约 150-200MB；容量 1 避免 512MB
# 容器在并发大上传时 OOM。多 API 副本各自计数，受每容器内存上限约束。
_upload_gate = UploadGate(capacity=1)


def upload_slot() -> AbstractContextManager[None]:
    """获取默认上传闸门的名额上下文；名额已满时抛出 RATE_LIMITED。"""
    return _upload_gate.slot()
