"""新部署不再伪造评测结果，同时保留原有历史任务。"""

import pytest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.models import (
    Base,
    CaseFolder,
    CaseItem,
    CaseSet,
    Dataset,
    DatasetFolder,
    DatasetRow,
    DispatchEvent,
    DispatchWorker,
    GoldQa,
    GoldQaItem,
    KnowledgeBase,
    ProtocolProfile,
    Report,
    Setting,
    Task,
    TaskEvent,
    User,
)
from app.seed import bootstrap_preview_data, preview_seed_allowed


@compiles(JSONB, "sqlite")
def _sqlite_json(_type, _compiler, **_kwargs):
    """让预览播种测试在临时 SQLite 中创建 PostgreSQL JSONB 列。"""
    return "JSON"


@compiles(BigInteger, "sqlite")
def _sqlite_integer(_type, _compiler, **_kwargs):
    """保持测试中的事件表主键可自增。"""
    return "INTEGER"


_TABLES = [
    User, ProtocolProfile, Setting, DatasetFolder, Dataset, DatasetRow,
    CaseFolder, CaseSet, CaseItem, KnowledgeBase, GoldQa, GoldQaItem,
    DispatchWorker, Task, Report, TaskEvent, DispatchEvent,
]


def _memory_factory():
    """构造仅含预览播种相关表的内存 SQLite 会话工厂。"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[model.__table__ for model in _TABLES])
    return engine, sessionmaker(engine)


def test_preview_seed_does_not_forge_evaluation_and_keeps_history():
    """空库不生成假成功报告；已有真实历史任务在重启播种后原样保留。"""
    engine = create_engine("sqlite:///:memory:")
    tables = [
        User, ProtocolProfile, Setting, DatasetFolder, Dataset, DatasetRow,
        CaseFolder, CaseSet, CaseItem, KnowledgeBase, GoldQa, GoldQaItem,
        DispatchWorker, Task, Report, TaskEvent, DispatchEvent,
    ]
    Base.metadata.create_all(engine, tables=[model.__table__ for model in tables])
    db_factory = sessionmaker(engine)
    try:
        with db_factory() as db:
            admin = User(id="admin", username="admin", password_hash="hash")
            db.add(admin)
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=True)
            assert db.query(Task).count() == 0
            assert db.query(Report).count() == 0
            assert db.query(TaskEvent).count() == 0
            assert db.query(DispatchEvent).count() == 0
            assert db.query(DispatchWorker).count() == 0

            demo = DispatchWorker(id="worker-01", name="GPU-Node-A1", caps=["benchmark"], state="idle")
            kept = DispatchWorker(id="worker-02", name="手工节点", caps=["testcase"], state="idle")
            db.add_all([demo, kept])
            db.add(DispatchEvent(worker_id="worker-01", event="assigned", message="预览分配"))
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=True)
            assert [row.id for row in db.query(DispatchWorker).order_by(DispatchWorker.id).all()] == ["worker-02"]
            event = db.query(DispatchEvent).one()
            assert event.worker_id is None

            db.add(Task(id="history", kind="benchmark", status="succeeded", created_by=admin.id))
            db.add(Report(id="history-report", task_id="history", kind="benchmark"))
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=True)
            assert [row.id for row in db.query(Task).all()] == ["history"]
            assert [row.id for row in db.query(Report).all()] == ["history-report"]
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "app_env",
    ["development", "dev", "local", "test", "testing", " DEV ", "Testing"],
)
def test_preview_seed_allowed_accepts_development_environments(app_env):
    """开发与测试类环境名（忽略大小写与首尾空白）允许播种。"""
    assert preview_seed_allowed(app_env) is True


@pytest.mark.parametrize(
    "app_env",
    ["production", "PROD", " Production ", "staging", "", "   ", "preview", "unknown", None],
)
def test_preview_seed_allowed_rejects_production_and_unknown(app_env):
    """生产、预发、空值与未知环境都不自动播种演示数据。"""
    assert preview_seed_allowed(app_env) is False


def test_preview_seed_disabled_writes_no_demo_data():
    """关闭播种时所有演示业务表保持为空。"""
    engine, db_factory = _memory_factory()
    try:
        with db_factory() as db:
            admin = User(id="admin", username="admin", password_hash="hash")
            db.add(admin)
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=False)
            for model in (
                ProtocolProfile, Setting, DatasetFolder, Dataset, DatasetRow,
                CaseFolder, CaseSet, CaseItem, KnowledgeBase, GoldQa, GoldQaItem,
            ):
                assert db.query(model).count() == 0, model.__name__
    finally:
        engine.dispose()


def test_preview_seed_disabled_still_retires_demo_workers_and_keeps_history():
    """关闭播种仍清理原名演示节点，手工节点与历史任务/报告保持原样。"""
    engine, db_factory = _memory_factory()
    try:
        with db_factory() as db:
            admin = User(id="admin", username="admin", password_hash="hash")
            db.add(admin)
            db.commit()
            db.add_all([
                DispatchWorker(id="worker-01", name="GPU-Node-A1", caps=["benchmark"], state="idle"),
                # 改过名字的旧 demo 节点视为人工节点，不应被清理。
                DispatchWorker(id="worker-02", name="手工改名的节点", caps=["testcase"], state="idle"),
                DispatchWorker(id="worker-custom", name="手工节点", caps=["testcase"], state="idle"),
                DispatchEvent(worker_id="worker-01", event="assigned", message="预览分配"),
                DispatchEvent(worker_id="worker-custom", event="assigned", message="真实分配"),
                Task(id="history", kind="benchmark", status="succeeded", created_by="admin"),
                Report(id="history-report", task_id="history", kind="benchmark"),
            ])
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=False)
            assert [row.id for row in db.query(DispatchWorker).order_by(DispatchWorker.id).all()] == [
                "worker-02", "worker-custom",
            ]
            events = {
                row.message: row.worker_id for row in db.query(DispatchEvent).all()
            }
            assert events == {"预览分配": None, "真实分配": "worker-custom"}
            assert [row.id for row in db.query(Task).all()] == ["history"]
            assert [row.id for row in db.query(Report).all()] == ["history-report"]
            # 关闭播种时也不会顺带创建任何演示业务数据。
            assert db.query(ProtocolProfile).count() == 0
            assert db.query(CaseSet).count() == 0
            assert db.query(Dataset).count() == 0
            assert db.query(KnowledgeBase).count() == 0
    finally:
        engine.dispose()


def test_preview_seed_enabled_populates_demo_domains():
    """显式开启播种时四类演示数据生成，演示用例集保持已确认状态。"""
    engine, db_factory = _memory_factory()
    try:
        with db_factory() as db:
            admin = User(id="admin", username="admin", password_hash="hash")
            db.add(admin)
            db.commit()
            bootstrap_preview_data(db, admin, seed_preview=True)
            assert db.query(ProtocolProfile).count() == 2
            assert db.query(Setting).filter(Setting.key == "agent_profile_id").count() == 1
            assert db.query(Dataset).count() == 1
            assert db.query(DatasetRow).count() == 8
            case_sets = db.query(CaseSet).all()
            assert len(case_sets) == 1 and case_sets[0].status == "confirmed"
            assert db.query(CaseItem).count() == 6
            assert db.query(KnowledgeBase).count() == 1
            assert db.query(GoldQa).count() == 1
            assert db.query(GoldQaItem).count() == 3
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("app_env", "expected"),
    [("production", False), ("staging", False), ("development", True), ("test", True)],
)
def test_bootstrap_preview_passes_environment_decision(monkeypatch, app_env, expected):
    """启动入口按 settings.app_env 决定是否播种，并保留关闭/回滚路径。"""
    from app import main
    from app.config import settings

    class _FakeQuery:
        """返回引导管理员的查询桩。"""

        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return User(id="admin", username="admin", password_hash="hash")

    class _FakeDB:
        """记录回滚与关闭调用的会话桩。"""

        def __init__(self):
            self.rolled_back = False
            self.closed = False

        def query(self, *args, **kwargs):
            return _FakeQuery()

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    fake_db = _FakeDB()
    captured = {}

    def fake_bootstrap(db, admin, *, seed_preview):
        """记录入口传入的播种判定参数。"""
        captured["db"] = db
        captured["admin"] = admin
        captured["seed_preview"] = seed_preview

    monkeypatch.setattr(settings, "app_env", app_env)
    monkeypatch.setattr(main, "SessionLocal", lambda: fake_db)
    monkeypatch.setattr(main, "bootstrap_preview_data", fake_bootstrap)
    main._bootstrap_preview()
    assert captured["db"] is fake_db
    assert captured["admin"].id == "admin"
    assert captured["seed_preview"] is expected
    assert fake_db.closed is True and fake_db.rolled_back is False


def test_preview_seed_without_admin_still_retires_demo_workers():
    """引导管理员缺失时仍清理旧演示节点，但不播种需要归属的演示数据。"""
    engine, db_factory = _memory_factory()
    try:
        with db_factory() as db:
            db.add(DispatchWorker(id="worker-01", name="GPU-Node-A1", caps=["benchmark"], state="idle"))
            db.add(DispatchWorker(id="worker-custom", name="手工节点", caps=["testcase"], state="idle"))
            db.commit()
            bootstrap_preview_data(db, None, seed_preview=True)
            assert [row.id for row in db.query(DispatchWorker).order_by(DispatchWorker.id).all()] == [
                "worker-custom",
            ]
            assert db.query(CaseSet).count() == 0
            assert db.query(Dataset).count() == 0
            assert db.query(KnowledgeBase).count() == 0
    finally:
        engine.dispose()
