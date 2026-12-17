"""错误码枚举与统一错误响应。

对应 PRD 5.5 / API V1.0 §1.3：十个错误码 + 统一错误体
``{"code", "message", "fields"?}``。所有业务错误抛出 ``AppError``，
由 ``register_error_handlers`` 统一渲染为 JSON；同时把 FastAPI 自动的
422 校验错误归一为 ``VALIDATION``（400），保证前后端共享同一套错误名单。
"""

import logging
import re
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

_INTERNAL_ERROR_BODY: dict[str, str] = {
    "code": "INTERNAL",
    "message": "内部错误，请重试或联系平台维护者",
}
_SQLSTATE_RE = re.compile(r"^[0-9A-Z]{5}$")


class ErrorCode(StrEnum):
    UNAUTHORIZED = "UNAUTHORIZED"
    VALIDATION = "VALIDATION"
    NOT_FOUND = "NOT_FOUND"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    CONCURRENCY = "CONCURRENCY"
    WHITELIST = "WHITELIST"
    NEED_APPROVAL = "NEED_APPROVAL"
    UPSTREAM = "UPSTREAM"
    TIMEOUT = "TIMEOUT"
    INTERNAL = "INTERNAL"
    DENIED = "DENIED"  # F5/G6：bash 只读档拒写（升档审批触发源，§6.4）
    RATE_LIMITED = "RATE_LIMITED"  # 登录失败次数超限（账号 + IP 维度滑动窗口）


# code -> 默认 HTTP 状态码（API V1.0 §1.3）
_CODE_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHORIZED: 403,
    ErrorCode.VALIDATION: 400,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.BUDGET_EXCEEDED: 409,
    ErrorCode.CONCURRENCY: 409,
    ErrorCode.WHITELIST: 403,
    ErrorCode.NEED_APPROVAL: 403,
    ErrorCode.UPSTREAM: 502,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.INTERNAL: 500,
    ErrorCode.DENIED: 403,  # F5/G6：只读拒写（HTTP 403 授权语义）
    ErrorCode.RATE_LIMITED: 429,  # 登录失败限流（429 + 重试提示）
}


def _contains_sqlalchemy_error(exc: BaseException | None, seen: set[int] | None = None) -> bool:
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
        if any(_contains_sqlalchemy_error(item, seen) for item in exc.exceptions):
            return True
    return _contains_sqlalchemy_error(exc.__cause__, seen) or _contains_sqlalchemy_error(
        exc.__context__, seen
    )


def _sqlstate_code(exc: BaseException | None) -> str:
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
    if _contains_sqlalchemy_error(exc):
        try:
            rendered = message % args if args else message
        except Exception:
            rendered = str(message)
        logger.log(
            level,
            "%s type=%s sqlstate=%s",
            rendered,
            type(exc).__name__,
            _sqlstate_code(exc),
        )
        return
    logger.log(level, message, *args, exc_info=exc)


def _internal_error_response() -> JSONResponse:
    """返回统一的 500 INTERNAL 响应体，不携带 SQL、密钥或实现细节。"""
    return JSONResponse(status_code=500, content=dict(_INTERNAL_ERROR_BODY))


class SafeErrorLogMiddleware:
    """纯 ASGI 中间件：捕获未处理 HTTP 异常并脱敏记录后再返回统一 500。

    必须注册在 CORS/安全头中间件内层、FastAPI 异常处理外层：这样既保留响应
    头，又把数据库异常拦在本层，避免 Starlette/uvicorn 以原始堆栈记录参数。
    已开始响应的异常（流式响应中途失败）仍按原样重抛；非 HTTP 作用域直通。
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        self.logger = logging.getLogger("ai-eval.errors")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        """包装 HTTP 调用；未处理异常退出 except 后再发送 500，避免挂上 __context__。"""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def _send_wrapper(message: dict[str, Any]) -> None:
            """记录响应是否已开始，用于判断异常后能否安全补发 500。"""
            nonlocal started
            if message.get("type") == "http.response.start":
                started = True
            await send(message)

        error: Exception | None = None
        try:
            await self.app(scope, receive, _send_wrapper)
        except Exception as exc:
            if started:
                raise
            error = exc
        if error is not None:
            log_exception_safely(
                self.logger,
                logging.ERROR,
                "未处理的服务端异常: %s",
                scope.get("path", ""),
                exc=error,
            )
            await _internal_error_response()(scope, receive, send)


class AppError(Exception):
    """业务错误。``status_code`` 缺省取 ``_CODE_STATUS`` 默认值，
    但 ``UNAUTHORIZED`` 用于未登录时需显式传 ``status_code=401``。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str = "",
        *,
        status_code: int | None = None,
        fields: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code if status_code is not None else _CODE_STATUS[code]
        self.fields = fields
        # 可选结构化细节（如 {"scope": "role", "required_role": "owner"}）；仅放安全短字段。
        self.details = details
        super().__init__(message or code.value)


def register_error_handlers(app: FastAPI) -> None:
    """注册业务、校验和未处理异常的统一 JSON 错误响应。"""
    logger = logging.getLogger("ai-eval.errors")

    @app.exception_handler(AppError)
    async def _app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        body: dict[str, Any] = {"code": exc.code.value, "message": exc.message}
        if exc.fields:
            body["fields"] = exc.fields
        if exc.details:
            body["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """把框架层 404/405 归一为 ``{code,message}``，避免前端拿到 detail 分支。

        业务错误由 AppError 承载，这里只处理「路由不存在/方法不允许」这类
        Starlette 自行抛出的响应，保持错误体与其余接口同形。
        """
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.VALIDATION
        message = "接口不存在" if exc.status_code == 404 else str(exc.detail or "请求不被支持")
        return JSONResponse(status_code=exc.status_code, content={"code": code.value, "message": message})

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """FastAPI 自动校验默认 422，按 API V1.0 归一为 400 + VALIDATION。

        额外带上 ``fields``（字段名 + 原始校验信息）：前端据此把错误标到具体表单项，
        而不是只给一句「请检查标红字段」。保留 message 原文以兼容既有客户端。
        """
        fields: dict[str, str] = {}
        for error in exc.errors():
            loc = [part for part in error.get("loc", ()) if isinstance(part, str)]
            field = loc[-1] if loc else ""
            if not field or field in {"body", "query", "path"}:
                continue
            # 同字段多条错误保留第一条，避免前端标红文案来回跳。
            fields.setdefault(field, str(error.get("msg", "校验失败")))
        return JSONResponse(
            status_code=400,
            content={
                "code": ErrorCode.VALIDATION.value,
                "message": "请检查标红字段",
                "fields": fields,
            },
        )

    @app.exception_handler(Exception)
    async def _internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """保留作兜底：记录安全的内部异常日志，但不把 SQL、密钥或实现细节返回给浏览器。"""
        log_exception_safely(
            logger, logging.ERROR, "未处理的服务端异常: %s", request.url.path, exc=exc
        )
        return _internal_error_response()
