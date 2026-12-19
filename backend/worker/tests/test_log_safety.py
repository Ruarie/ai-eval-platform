"""Worker 异常日志脱敏：SQLAlchemy 异常不输出 SQL/绑定参数，非数据库异常保留堆栈。"""

import logging

from shared.error_log import log_exception_safely
from sqlalchemy.exc import IntegrityError


def _db_error(marker: str = "private-case-text") -> IntegrityError:
    """构造带业务正文的数据库异常，模拟约束失败时的参数泄漏面。"""
    orig = RuntimeError(f"duplicate key detail {marker}")
    orig.sqlstate = "23505"
    return IntegrityError(
        "insert into case_sets (content) values (%(content)s)",
        {"content": marker},
        orig,
    )


def test_sqlalchemy_error_redacts_parameters_and_traceback(caplog):
    """数据库异常只记录类型与 SQLSTATE，不输出业务正文/SQL 与堆栈。"""
    caplog.set_level(logging.ERROR, logger="worker.test")
    logger = logging.getLogger("worker.test")
    log_exception_safely(
        logger, logging.ERROR, "task %s execution error", "task-1", exc=_db_error()
    )

    assert "private-case-text" not in caplog.text
    assert "insert into" not in caplog.text
    assert "task-1 execution error" in caplog.text
    assert "IntegrityError" in caplog.text
    assert "sqlstate=23505" in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_non_database_error_keeps_traceback(caplog):
    """普通运行时异常保持原堆栈，便于定位非数据库故障。"""
    caplog.set_level(logging.ERROR, logger="worker.test.non_db")
    logger = logging.getLogger("worker.test.non_db")
    try:
        raise RuntimeError("普通运行异常")
    except RuntimeError as exc:
        log_exception_safely(logger, logging.ERROR, "dataset import %s crashed", "import-1", exc=exc)

    assert "import-1 crashed" in caplog.text
    assert any(record.exc_info is not None for record in caplog.records)
