"""Worker 持久化回归使用独立 SQLite 文件，不访问配置中的业务数据库。"""

import pytest
from shared.models import CaseReviewRequest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app import case_ai, main, task_state, testcase
from app.models import (
    CaseAiJob,
    CaseItem,
    CaseReviewRun,
    CaseSet,
    Notification,
    ProtocolProfile,
    Setting,
    StoredFile,
    Task,
    TaskEvent,
    UsageLedger,
    User,
)


@compiles(JSONB, "sqlite")
def _sqlite_json(_type, _compiler, **_kwargs):
    """仅为测试 DDL 把 PostgreSQL JSONB 映射到 SQLite JSON。"""
    return "JSON"


@compiles(BigInteger, "sqlite")
def _sqlite_integer(_type, _compiler, **_kwargs):
    """仅为测试 DDL 保留 SQLite 自增主键语义。"""
    return "INTEGER"


@pytest.fixture
def worker_db_factory(tmp_path, monkeypatch):
    """创建可跨线程访问的临时数据库；供应商和 WS 均不在夹具中调用。"""
    engine = create_engine(f"sqlite:///{tmp_path / 'worker.db'}")
    for model in (
        Task, TaskEvent, CaseSet, CaseItem, Setting, StoredFile, ProtocolProfile, Notification,
        CaseAiJob, CaseReviewRequest, CaseReviewRun, UsageLedger, User,
    ):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False)
    with factory() as db:
        # Worker 消费前会复查发起账号；夹具默认种入活跃成员，停用/缺失场景由用例自行修改。
        db.add_all([
            User(
                id=identity, username=identity, password_hash="fixture-hash",
                role="admin" if identity == "admin" else "member",
            )
            for identity in ("owner", "other", "admin")
        ])
        db.commit()
    for module in (main, task_state, testcase, case_ai):
        monkeypatch.setattr(module, "SessionLocal", factory)
    for module in (main, task_state, testcase):
        monkeypatch.setattr(module, "push_ws", lambda *_args, **_kwargs: None)
    try:
        yield factory
    finally:
        engine.dispose()
