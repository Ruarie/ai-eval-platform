"""在独立 PostgreSQL 连接上验证角色变化和重复导入请求的事务边界。"""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.errors import AppError, ErrorCode
from app.models import (
    AuditLog,
    Dataset,
    DatasetCatalogEntry,
    DatasetCatalogRelease,
    DatasetFolder,
    DatasetImport,
    DatasetVersion,
    User,
)
from app.routers import dataset_catalog, users
from app.schemas import DatasetImportCreate, ResetPasswordRequest, UserStatusUpdate, UserUpdate
from app.security import hash_password


@pytest.fixture
def role_writes_pg():
    """复用 CI 的临时测试库，每项测试只创建和回收自己的随机 schema。"""
    url = os.getenv("LOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 LOOP_TEST_DATABASE_URL 指向隔离 PostgreSQL 测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith(
        "test_"
    ):
        pytest.fail("角色并发回归只接受名称以 test_ 开头的 PostgreSQL 测试库")
    schema = "role_write_" + uuid4().hex
    engine = create_engine(
        url,
        connect_args={
            "connect_timeout": 3,
            "options": f"-csearch_path={schema} -clock_timeout=10000",
        },
    )
    models = (
        User,
        AuditLog,
        DatasetFolder,
        Dataset,
        DatasetCatalogEntry,
        DatasetCatalogRelease,
        DatasetImport,
        DatasetVersion,
    )
    factory = sessionmaker(engine, autoflush=False)
    try:
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            User.metadata.create_all(conn, tables=[model.__table__ for model in models])
        with factory.begin() as db:
            for role in ("admin", "owner", "member"):
                db.add(User(id=role, username=role, role=role, password_hash="test"))
        yield factory
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.parametrize("action", ["status", "edit", "reset"])
def test_owner_write_waiting_for_promoted_target_is_denied(role_writes_pg, action):
    """Owner 发起写入时目标仍是成员，等到提升角色的事务提交后必须重新鉴权。"""
    factory = role_writes_pg
    waiting = Event()
    if action == "reset":
        with factory.begin() as db:
            db.get(User, "owner").password_hash = hash_password("Owner-test123")

    def observe(_conn, _cursor, statement, *_args):
        """等写入方真正准备获取账号行锁后，再放行角色变更事务。"""
        if "FOR UPDATE" in statement or statement.startswith("UPDATE users "):
            waiting.set()

    def update():
        """使用另一条连接执行实际写接口，返回统一错误码或成功。"""
        with factory() as db:
            actor = db.get(User, "owner")
            event.listen(db.connection(), "before_cursor_execute", observe)
            request = SimpleNamespace(client=None)
            try:
                if action == "edit":
                    users.update_user("member", UserUpdate(display_name="改名"), request, db, actor)
                elif action == "reset":
                    body = ResetPasswordRequest(
                        password="New-test123", current_password="Owner-test123"
                    )
                    users.reset_password("member", body, request, db, actor)
                else:
                    users.update_user_status(
                        "member", UserStatusUpdate(disabled=True), request, db, actor
                    )
            except AppError as exc:
                return exc.code
        return None

    with ThreadPoolExecutor(max_workers=1) as pool:
        with factory.begin() as db:
            target = db.get(User, "member", with_for_update=True)
            target.role = "owner"
            target.auth_version += 1
            db.flush()
            future = pool.submit(update)
            assert waiting.wait(5)
        assert future.result(timeout=5) == ErrorCode.DENIED
    with factory() as db:
        member = db.get(User, "member")
        assert member.role == "owner" and not member.disabled and not member.display_name
        assert member.password_hash == "test" and member.auth_version == 2
        assert db.query(AuditLog).count() == 0


def test_account_write_rechecks_actor_after_authentication(role_writes_pg):
    """鉴权后另一个事务撤销管理员角色，旧会话不能继续提交资料更新。"""
    with role_writes_pg() as db:
        actor = db.get(User, "admin")
        with role_writes_pg.begin() as other:
            changed = other.get(User, "admin")
            changed.role = "member"
            changed.auth_version += 1
        with pytest.raises(AppError) as caught:
            users.update_user(
                "member", UserUpdate(display_name="改名"), SimpleNamespace(client=None), db, actor
            )
        assert caught.value.code == ErrorCode.UNAUTHORIZED
    with role_writes_pg() as db:
        assert not db.get(User, "member").display_name
        assert db.query(AuditLog).count() == 0


def _approved_import(factory):
    """准备已批准的来源，只在测试库登记清单，不触发下载。"""
    with factory.begin() as db:
        db.add(
            DatasetCatalogEntry(
                id="entry",
                name="样本",
                upstream_owner="团队",
                official_project_url="https://example.com",
                allowed_domains=["example.com"],
                status="active",
                submitted_by="member",
            )
        )
        db.flush()
        db.add(
            DatasetCatalogRelease(
                id="release",
                catalog_entry_id="entry",
                display_version="v1",
                source_revision="rev",
                manifest_hash="a" * 64,
                allowed_splits=["test"],
                filter_schema={"version": 1},
                parser_id="jsonl-qa-v1",
                parser_version="1",
                task_family="generation",
                status="approved",
                submitted_by="member",
                approved_by="owner",
            )
        )
    return DatasetImportCreate(
        catalog_entry_id="entry",
        release_id="release",
        splits=["test"],
        target_name="同名目标",
        filter_schema_version=1,
        filters={},
    )


def test_import_rechecks_caller_before_creating_dataset(role_writes_pg):
    """入队前权限被撤销时不留下空集，即使请求已通过入口鉴权。"""
    payload = _approved_import(role_writes_pg)
    with role_writes_pg() as db:
        actor = db.get(User, "owner")
        with role_writes_pg.begin() as other:
            changed = other.get(User, "owner")
            changed.role = "member"
            changed.auth_version += 1
        with pytest.raises(AppError) as caught:
            dataset_catalog.create_import(payload, SimpleNamespace(client=None), db, actor)
        assert caught.value.code == ErrorCode.UNAUTHORIZED
    with role_writes_pg() as db:
        assert db.query(Dataset).count() == db.query(DatasetImport).count() == 0


def test_concurrent_recovery_by_name_and_id_creates_one_successor(role_writes_pg):
    """跨账号分别按名称和 ID 并发恢复，只有一个后继、一条新建审计，归属不被重发覆盖。"""
    factory = role_writes_pg
    request = SimpleNamespace(client=None)
    payload = _approved_import(factory)
    with factory() as db:
        old = dataset_catalog.create_import(payload, request, db, db.get(User, "owner"))
        job = db.get(DatasetImport, old["id"])
        job.status = job.stage = "failed"
        job.error = {"code": "DENIED"}
        db.commit()
    barrier = Barrier(2)

    def submit(actor):
        """在两条连接上同时提交同一份导入条件。"""
        body = (
            payload
            if actor == "owner"
            else payload.model_copy(
                update={
                    "target_name": None,
                    "target_dataset_id": old["dataset_id"],
                }
            )
        )
        with factory() as db:
            user = db.get(User, actor)
            barrier.wait(timeout=5)
            return actor, dataset_catalog.create_import(body, request, db, user)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, ["admin", "owner"]))
    assert sorted(row["reused"] for _, row in results) == [False, True]
    assert len({row["id"] for _, row in results}) == 1
    creator, new = next(pair for pair in results if not pair[1]["reused"])
    with factory() as db:
        assert db.query(Dataset).count() == 1
        assert db.query(DatasetImport).count() == 2
        assert db.get(DatasetImport, old["id"]).status == "failed"
        assert db.get(DatasetImport, new["id"]).created_by == creator
        audit = db.query(AuditLog).filter_by(target_id=new["id"]).one()
        assert audit.user_id == creator and audit.detail["previous_import_id"] == old["id"]
