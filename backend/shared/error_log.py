"""API 与 Worker 共用的异常日志脱敏工具。

SQLAlchemy 异常的字符串/堆栈可能包含绑定参数（需求正文、用例内容、知识库文档等）；
命中异常链时只记录异常类型与符合形态的 SQLSTATE，绝不传入 ``exc_info``。
非数据库异常保留原始堆栈，便于排障。API 与 Worker 统一复用本模块，避免两侧行为漂移。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

_SQLSTATE_RE = re.compile(r"^[0-9A-Z]{5}$")


def contains_sqlalchemy_error(exc: BaseException | None, seen: set[int] | None = None) -> bool:
    """沿异常原因链与异常组查找 SQLAlchemy 异常，决定日志是否必须脱敏。"""
    if exc is None:
        return False
    seen = seen if seen is not None else set()
    if id(exc) in seen:
        return False
    seen.add(id(exc))
    if isinstance(exc, SQLAlchemyError):
        return True
    if isinstance(exc, BaseExceptionGroup):
        if any(contains_sqlalchemy_error(item, seen) for item in exc.exceptions):
            return True
    return contains_sqlalchemy_error(exc.__cause__, seen) or contains_sqlalchemy_error(
        exc.__context__, seen
    )


def sqlstate_code(exc: BaseException | None) -> str:
    """仅提取符合 SQLSTATE 形态的数据库错误码；缺失或非法时返回 ``-``。"""
    seen: set[int] = set()

    def _walk(current: BaseException | None) -> str:
        """在异常链上寻找 SQLAlchemy 原始驱动的 sqlstate/pgcode。"""
        if current is None or id(current) in seen:
            return "-"
        seen.add(id(current))
        if isinstance(current, SQLAlchemyError):
            orig = getattr(current, "orig", None)
            for attr in ("sqlstate", "pgcode"):
                value = getattr(orig, attr, None)
                if isinstance(value, str) and _SQLSTATE_RE.fullmatch(value):
                    return value
        if isinstance(current, BaseExceptionGroup):
            for item in current.exceptions:
                code = _walk(item)
                if code != "-":
                    return code
        for next_exc in (current.__cause__, current.__context__):
            code = _walk(next_exc)
            if code != "-":
                return code
        return "-"

    return _walk(exc)


def log_exception_safely(
    logger: logging.Logger,
    level: int,
    message: str,
    *args: Any,
    exc: BaseException | None = None,
) -> None:
    """安全记录异常日志：数据库异常只记类型与 SQLSTATE，避免 SQL 参数外泄。

    SQLAlchemy 异常的字符串/堆栈可能含绑定参数（消息、用例、知识库正文）；
    命中异常链时绝不传入 ``exc_info``，只记录格式化后的消息、异常类型名与
    符合 SQLSTATE 形态的错误码。其他异常保持原有堆栈，便于排障。
    """
    if exc is None:
        logger.log(level, message, *args)
        return
    if contains_sqlalchemy_error(exc):
        try:
            rendered = message % args if args else message
        except Exception:
            rendered = str(message)
        logger.log(
            level,
            "%s type=%s sqlstate=%s",
            rendered,
            type(exc).__name__,
            sqlstate_code(exc),
        )
        return
    logger.log(level, message, *args, exc_info=exc)
