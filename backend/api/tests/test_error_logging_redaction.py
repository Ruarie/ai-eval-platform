"""未处理异常日志脱敏与 SafeErrorLogMiddleware 回归（data-lifecycle-privacy-10）。"""

import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.errors import (
    SafeErrorLogMiddleware,
    _contains_sqlalchemy_error,
    log_exception_safely,
    register_error_handlers,
)


def _db_error(marker: str = "private-marker", sqlstate: str | None = "23505") -> IntegrityError:
    """构造带敏感参数与 SQLSTATE 的数据库异常，模拟真实约束失败。"""
    orig = RuntimeError(f"duplicate key detail {marker}")
    if sqlstate is not None:
        orig.sqlstate = sqlstate
    return IntegrityError(
        "insert into case_sets (content) values (%(content)s)",
        {"content": marker},
        orig,
    )


def _build_app(*, with_middleware: bool = True) -> FastAPI:
    """构造最小应用：可选择是否注册脱敏中间件，保留真实错误处理器。"""
    app = FastAPI()
    register_error_handlers(app)
    if with_middleware:
        app.add_middleware(SafeErrorLogMiddleware)

    @app.get("/boom-db")
    def boom_db():
        """抛出携带私有参数的数据库异常。"""
        raise _db_error()

    @app.get("/boom-runtime")
    def boom_runtime():
        """抛出普通运行时异常，验证非数据库异常仍保留堆栈。"""
        raise RuntimeError("普通运行时异常")

    @app.get("/ok")
    def ok():
        """正常请求路径。"""
        return {"ok": True}

    return app


def test_db_exception_returns_unified_500_without_leaking_params(caplog):
    """中间件捕获数据库异常：返回统一 500，日志不含 SQL/参数且不附堆栈。"""
    caplog.set_level(logging.ERROR, logger="ai-eval.errors")
    client = TestClient(_build_app(), raise_server_exceptions=True)

    response = client.get("/boom-db")

    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL",
        "message": "内部错误，请重试或联系平台维护者",
    }
    assert "private-marker" not in response.text
    assert "private-marker" not in caplog.text
    assert "insert into" not in caplog.text
    assert "/boom-db" in caplog.text
    assert "IntegrityError" in caplog.text
    assert "23505" in caplog.text
    records = [record for record in caplog.records if record.name == "ai-eval.errors"]
    assert records and all(record.exc_info is None for record in records)


def test_exception_handler_fallback_without_middleware_redacts_db_params(caplog):
    """未注册中间件时 Exception 处理器兜底仍返回统一 500 且不记录 SQL 参数。"""
    caplog.set_level(logging.ERROR, logger="ai-eval.errors")
    client = TestClient(_build_app(with_middleware=False), raise_server_exceptions=False)

    response = client.get("/boom-db")

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL"
    assert "private-marker" not in response.text
    assert "private-marker" not in caplog.text
    assert "IntegrityError" in caplog.text and "23505" in caplog.text


def test_helper_redacts_chained_sqlalchemy_errors(caplog):
    """外层异常以 __cause__ 包装数据库异常时仍脱敏，只记类型与 SQLSTATE。"""
    caplog.set_level(logging.ERROR, logger="test.safe")
    logger = logging.getLogger("test.safe")
    inner = _db_error("chain-marker")
    outer = RuntimeError(f"外层包装包含参数 {inner}")
    outer.__cause__ = inner

    assert _contains_sqlalchemy_error(outer) is True
    log_exception_safely(logger, logging.ERROR, "保存失败 path=%s", "/api/cases", exc=outer)

    assert "chain-marker" not in caplog.text
    assert "insert into" not in caplog.text
    assert "/api/cases" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "sqlstate=23505" in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_helper_detects_sqlalchemy_inside_exception_group():
    """ExceptionGroup 中包含数据库异常时同样视为需要脱敏。"""
    group = ExceptionGroup("聚合失败", [ValueError("普通错误"), _db_error("group-marker")])
    assert _contains_sqlalchemy_error(group) is True


def test_helper_rejects_malformed_sqlstate(caplog):
    """不符合 SQLSTATE 形态的错误码不输出，回落为 ``-``。"""
    caplog.set_level(logging.ERROR, logger="test.safe")
    logger = logging.getLogger("test.safe")
    log_exception_safely(
        logger, logging.ERROR, "写库失败", exc=_db_error("bad-state-marker", sqlstate="bad-code")
    )
    assert "bad-state-marker" not in caplog.text
    assert "bad-code" not in caplog.text
    assert "sqlstate=-" in caplog.text


def test_non_db_exception_keeps_traceback_and_returns_500(caplog):
    """非数据库异常保持原有堆栈日志，响应仍为统一 500。"""
    caplog.set_level(logging.ERROR, logger="ai-eval.errors")
    client = TestClient(_build_app(), raise_server_exceptions=True)

    response = client.get("/boom-runtime")

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL"
    assert "/boom-runtime" in caplog.text
    records = [record for record in caplog.records if record.name == "ai-eval.errors"]
    assert records and records[-1].exc_info is not None


def test_normal_request_passes_through_middleware():
    """正常请求不受脱敏中间件影响，响应内容保持不变。"""
    response = TestClient(_build_app()).get("/ok")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_real_app_registers_safe_error_middleware_inside_cors_and_headers():
    """真实应用中间件顺序：脱敏中间件在 CORS 与安全头内层，保留响应头。"""
    from app.main import app as real_app

    names = [middleware.cls.__name__ for middleware in real_app.user_middleware]
    assert names.index("SafeErrorLogMiddleware") > names.index("CORSMiddleware")
    assert names.index("SafeErrorLogMiddleware") > names.index("SecurityHeadersMiddleware")
