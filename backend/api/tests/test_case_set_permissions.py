"""用例集确认/废弃/删除的三端授权回归（R-BIZ-02/03/04）。

在 enforce 模式下验证：确认入库仅 Owner/Admin；User 只能编辑/废弃/删除本人
未入库草稿；已入库集合仅 Owner/Admin 可软删除；audit 模式放行并记录
``role_guard_would_deny``，不改变旧回归的灰度语义。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import (
    AuditLog,
    CaseAiJob,
    CaseAsset,
    CaseItem,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSet,
    CaseSetVersion,
    Notification,
    Task,
    User,
)

_NEEDED_MODELS = (
    User, CaseSet, CaseItem, CaseReviewRequest, CaseReviewRun, CaseSetVersion,
    CaseAsset, CaseAiJob, Notification, AuditLog, Task,
)


@pytest.fixture
def case_auth_db(monkeypatch):
    """隔离 SQLite + 四身份；默认 enforce，可按用例切到 audit。"""
    monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")
    metadata = MetaData()
    for model in _NEEDED_MODELS:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                column.type = Integer()
            column.foreign_keys.clear()
        table.constraints = {
            constraint
            for constraint in table.constraints
            if not isinstance(constraint, ForeignKeyConstraint)
        }
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)

    def _seed_set(db, set_id: str, creator: str, status: str = "generated") -> None:
        db.add(CaseSet(
            id=set_id, name=f"用例集 {set_id}", status=status, revision=0,
            generated_count=1, confirmed_count=1 if status == "confirmed" else 0,
            created_by=creator, review_state="draft",
        ))
        db.add(CaseItem(
            id=f"case-{set_id}", case_set_id=set_id, strategy="正向", priority="HX",
            module="登录", submodule="账号", feature_point="手机号登录",
            name="手机号登录成功", precondition="已注册",
            steps="1. 输入手机号与密码\n2. 点击登录", expected="进入首页",
            test_type="功能测试", sort_order=0,
        ))

    with factory.begin() as db:
        for user_id, role in (
            ("u-a", "member"), ("u-b", "member"), ("u-owner", "owner"), ("u-admin", "admin")
        ):
            db.add(User(id=user_id, username=user_id, password_hash="x", role=role))
        _seed_set(db, "set-a", "u-a")
        _seed_set(db, "set-b", "u-b")
        _seed_set(db, "set-done", "u-a", status="confirmed")
        # set-done 的用例只用于软删除，不需要通过确认门禁。

    state = {"user_id": "u-admin"}

    def current_user():
        with factory() as db:
            return db.get(User, state["user_id"])

    def database():
        with factory() as db:
            yield db

    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_db] = database
    client = TestClient(app)
    try:
        yield SimpleNamespace(
            client=client,
            factory=factory,
            monkeypatch=monkeypatch,
            set_user=lambda user_id: state.__setitem__("user_id", user_id),
        )
    finally:
        app.dependency_overrides = old_overrides
        engine.dispose()


def _confirm(client: TestClient, set_id: str, *, ok: bool = True):
    return client.post(
        f"/api/case-sets/{set_id}/confirm",
        json={"ok": ok, "expected_revision": 0},
    )


def _assert_receipt_matches_detail(client, receipt):
    """写操作回执和详情对当前查看者提供相同的创建人名称与能力位。"""
    detail = client.get(f"/api/case-sets/{receipt['id']}")
    assert detail.status_code == 200
    assert receipt["created_by_name"] == detail.json()["created_by_name"] != ""
    assert receipt["access"] == detail.json()["access"]


def test_member_create_and_owner_update_return_current_access(case_auth_db):
    """成员新建后可继续编辑，负责人改名后按自己的身份获取确认能力。"""
    case = case_auth_db
    case.set_user("u-a")
    response = case.client.post("/api/case-sets", json={"name": "权限验证"})
    assert response.status_code == 201
    draft = response.json()
    _assert_receipt_matches_detail(case.client, draft)
    assert draft["access"] == {
        "can_edit": True, "can_confirm": False, "can_cancel": True, "can_delete": True,
    }
    case.set_user("u-owner")
    updated = case.client.put(f"/api/case-sets/{draft['id']}", json={"name": "已改名"})
    assert updated.status_code == 200
    _assert_receipt_matches_detail(case.client, updated.json())
    assert updated.json()["created_by_name"] == draft["created_by_name"]
    assert updated.json()["access"]["can_confirm"] is True


def test_member_cannot_confirm_own_or_others_draft(case_auth_db):
    """确认入库仅 Owner/Admin：User 对自己的草稿和他人草稿均 403 DENIED。"""
    case = case_auth_db
    case.set_user("u-a")
    own = _confirm(case.client, "set-a")
    assert own.status_code == 403, own.text
    assert own.json()["code"] == "DENIED"
    assert "团队负责人" in own.json()["message"]

    case.set_user("u-b")
    other = _confirm(case.client, "set-a")
    assert other.status_code == 403, other.text
    with case.factory() as db:
        assert db.get(CaseSet, "set-a").status == "generated"


def test_owner_can_confirm_submitted_draft(case_auth_db):
    """Owner 在既有入库门禁满足时可确认入库，并记录 actor_role 与资产物化。"""
    case = case_auth_db
    case.set_user("u-owner")
    confirmed = _confirm(case.client, "set-a")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    _assert_receipt_matches_detail(case.client, confirmed.json())
    assert confirmed.json()["access"]["can_edit"] is False
    assert confirmed.json()["access"]["can_delete"] is True
    with case.factory() as db:
        row = db.get(CaseSet, "set-a")
        assert row.status == "confirmed" and row.confirmed_count == 1
        log = db.query(AuditLog).filter(AuditLog.action == "case_set_confirm").one()
        assert log.detail["actor_role"] == "owner" and log.detail["ok"] is True
        assert db.query(CaseAsset).filter(CaseAsset.source_case_set_id == "set-a").count() == 1
        assert db.query(CaseSetVersion).filter_by(case_set_id="set-a").count() == 1


def test_member_can_cancel_only_own_draft(case_auth_db):
    """User 可废弃本人未入库草稿；废弃他人草稿 403，Owner 可废弃任意草稿。"""
    case = case_auth_db
    case.set_user("u-b")
    denied = case.client.post(
        "/api/case-sets/set-a/cancel", json={"expected_revision": 0}
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "DENIED"
    with case.factory() as db:
        assert db.get(CaseSet, "set-a").status == "generated"

    case.set_user("u-a")
    own = case.client.post("/api/case-sets/set-a/cancel", json={"expected_revision": 0})
    assert own.status_code == 200, own.text
    assert own.json()["status"] == "cancelled"
    _assert_receipt_matches_detail(case.client, own.json())
    assert not any(own.json()["access"].values())
    with case.factory() as db:
        log = db.query(AuditLog).filter(AuditLog.action == "case_set_cancel").one()
        assert log.detail["actor_role"] == "member"

    case.set_user("u-owner")
    owner_cancel = case.client.post(
        "/api/case-sets/set-b/cancel", json={"expected_revision": 0}
    )
    assert owner_cancel.status_code == 200, owner_cancel.text


def test_delete_boundaries_own_draft_vs_others_and_confirmed(case_auth_db):
    """软删除：User 仅本人未入库草稿；他人草稿与已入库集合 403；Owner 可删任意集合。"""
    case = case_auth_db
    case.set_user("u-a")
    assert case.client.delete("/api/case-sets/set-b").status_code == 403
    assert case.client.delete("/api/case-sets/set-done").status_code == 403
    own = case.client.delete("/api/case-sets/set-a")
    assert own.status_code == 204, own.text
    with case.factory() as db:
        row = db.get(CaseSet, "set-a")
        assert row.deleted_at is not None and row.status == "cancelled"
        log = db.query(AuditLog).filter(AuditLog.action == "case_set_delete").one()
        assert log.detail["actor_role"] == "member"

    case.set_user("u-owner")
    done = case.client.delete("/api/case-sets/set-done")
    assert done.status_code == 204, done.text
    with case.factory() as db:
        assert db.get(CaseSet, "set-done").deleted_at is not None


def test_audit_mode_allows_member_confirm_and_records_would_deny(case_auth_db):
    """audit 模式不拦截旧调用（灰度），但写入 role_guard_would_deny 观察样本。"""
    case = case_auth_db
    case.monkeypatch.setattr(settings, "role_enforcement_mode", "audit")
    case.set_user("u-a")
    confirmed = _confirm(case.client, "set-a")
    assert confirmed.status_code == 200, confirmed.text
    with case.factory() as db:
        row = db.query(AuditLog).filter(AuditLog.action == "role_guard_would_deny").one()
        assert row.target_type == "route"
        assert row.target_id == "/api/case-sets/{set_id}/confirm"
        assert row.detail["actor_id"] == "u-a"
        assert row.detail["actor_role"] == "member"
        assert row.detail["method"] == "POST"
        assert row.detail["route_template"] == "/api/case-sets/{set_id}/confirm"
        assert row.detail["resource_type"] == "case_set"
        assert row.detail["resource_id"] == "set-a"
        assert row.detail["required_role"] == "owner"
        assert row.detail["mode"] == "audit"
        assert row.detail["ts"]
        assert "text" not in row.detail
        assert "password" not in row.detail
        log = db.query(AuditLog).filter(AuditLog.action == "case_set_confirm").one()
        assert log.detail["actor_role"] == "member"
