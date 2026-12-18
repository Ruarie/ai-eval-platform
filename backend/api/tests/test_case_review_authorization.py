"""人工评审授权矩阵回归：自审、被指派人、未指派、改派/撤回与到期门禁（R-BIZ-04/14）。

在 ``ROLE_ENFORCEMENT_MODE=enforce`` 下验证：普通成员只能决策被指派的请求，
Owner/Admin 可处理他人（含未指派）请求但不得决策自己发起的请求；发起人不能
撤回他人提出的修改意见；`expires_at` 已过的草稿拒绝一切评审写操作。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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
    CaseItem,
    CaseReviewComment,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSet,
    CaseSetVersion,
    Notification,
    User,
)

_NEEDED_MODELS = (
    User, CaseSet, CaseItem, CaseReviewRequest, CaseReviewComment, CaseReviewRun,
    CaseSetVersion, Notification, AuditLog,
)


@pytest.fixture
def review_auth_case(monkeypatch):
    """隔离 SQLite + 五个身份；强制 enforce 模式。"""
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

    with factory.begin() as db:
        for user_id, role in (
            ("u-a", "member"), ("u-b", "member"), ("u-c", "member"),
            ("u-owner", "owner"), ("u-admin", "admin"),
        ):
            db.add(User(id=user_id, username=user_id, password_hash="x", role=role))
        for set_id, owner, case_id in (("set-a", "u-a", "case-a"), ("set-b", "u-b", "case-b")):
            db.add(CaseSet(
                id=set_id, name=f"草稿 {set_id}", status="generated", revision=0,
                generated_count=1, confirmed_count=0, created_by=owner,
            ))
            db.add(CaseItem(
                id=case_id, case_set_id=set_id, strategy="正向", priority="HX",
                module="登录", name="手机号登录成功", precondition="已注册",
                steps="1. 输入手机号与密码\n2. 点击登录", expected="进入首页",
                test_type="功能测试", sort_order=0,
            ))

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


def _request_review(client: TestClient, set_id: str, *, assignee_id: str | None = None) -> str:
    payload: dict[str, object] = {"expected_revision": 0}
    if assignee_id is not None:
        payload["assignee_id"] = assignee_id
    created = client.post(f"/api/case-sets/{set_id}/review-requests", json=payload)
    assert created.status_code == 200, created.text
    return created.json()["active_request"]["id"]


def _decide(client: TestClient, set_id: str, request_id: str, decision: str = "approved",
            note: str = ""):
    return client.post(
        f"/api/case-sets/{set_id}/review-requests/{request_id}/decision",
        json={"decision": decision, "note": note, "expected_revision": 0},
    )


def _withdraw(client: TestClient, set_id: str, request_id: str, reason: str = "经核对不适用"):
    return client.post(
        f"/api/case-sets/{set_id}/review-requests/{request_id}/withdraw",
        json={"reason": reason, "expected_revision": 0},
    )


def test_self_review_and_non_assignee_are_denied(review_auth_case):
    """发起人自审、第三人代批均 403；被指派人通过后关闭原待评审通知。"""
    case = review_auth_case
    case.set_user("u-a")
    request_id = _request_review(case.client, "set-a", assignee_id="u-b")

    self_review = _decide(case.client, "set-a", request_id)
    assert self_review.status_code == 403, self_review.text
    assert self_review.json()["code"] == "DENIED"
    assert "自己发起" in self_review.json()["message"]

    case.set_user("u-c")
    third = _decide(case.client, "set-a", request_id)
    assert third.status_code == 403, third.text
    assert third.json()["code"] == "DENIED"
    with case.factory() as db:
        assert db.get(CaseReviewRequest, request_id).status == "pending"

    case.set_user("u-b")
    approved = _decide(case.client, "set-a", request_id)
    assert approved.status_code == 200, approved.text
    assert approved.json()["latest_request"]["status"] == "approved"
    with case.factory() as db:
        notice = db.query(Notification).filter_by(
            user_id="u-b", dedupe_key=f"review:{request_id}:requested"
        ).one()
        assert notice.type == "review_decided"
        assert notice.title == "用例评审已结束"
        assert notice.link == "/cases?set_id=set-a"


@pytest.mark.parametrize("mode", ["off", "audit", "enforce"])
def test_empty_assignee_matches_mode_and_notifications(review_auth_case, monkeypatch, mode):
    """留空时旧模式仍默认指派自己，仅强制模式进入负责人队列。"""
    case = review_auth_case
    monkeypatch.setattr(settings, "role_enforcement_mode", mode)
    case.set_user("u-a")
    key = _request_review(case.client, "set-a")
    with case.factory() as db:
        expected = None if mode == "enforce" else "u-a"
        assert db.get(CaseReviewRequest, key).assignee_id == expected
        assert db.get(CaseSet, "set-a").review_assignee_id == expected
        notices = [(n.user_id, n.type) for n in db.query(Notification).all()]
        assert notices == ([("u-owner", "review_unassigned")] if mode == "enforce" else [])


@pytest.mark.parametrize("action", ["approve", "withdraw", "edit", "cancel", "delete", "reassign"])
def test_unassigned_notices_close_for_all_recipients(review_auth_case, action):
    """所有接收人的队列提醒都随同一请求关闭，保留已读时间，不串改其他请求。"""
    case = review_auth_case
    with case.factory.begin() as db:
        db.add(User(id="owner2", username="owner2", password_hash="x", role="owner"))
    case.set_user("u-b")
    other = _request_review(case.client, "set-b")
    case.set_user("u-a")
    key = _request_review(case.client, "set-a")
    with case.factory.begin() as db:
        notice = db.query(Notification).filter_by(dedupe_key=f"review_unassigned:{key}:owner2").one()
        notice.read_at = datetime(2026, 1, 1, tzinfo=UTC)
    url = "/api/case-sets/set-a"
    if action == "approve":
        case.set_user("u-owner")
        response = _decide(case.client, "set-a", key)
    elif action == "withdraw":
        response = _withdraw(case.client, "set-a", key)
    elif action == "edit":
        response = case.client.put(url, json={"expected_revision": 0, "column_schema": []})
    elif action == "cancel":
        response = case.client.post(url + "/cancel", json={"expected_revision": 0})
    elif action == "delete":
        response = case.client.delete(url)
    else:
        response = case.client.post(
            f"{url}/review-requests/{key}/reassign",
            json={"assignee_id": "u-c", "expected_revision": 0},
        )
    assert response.status_code == (204 if action == "delete" else 200), response.text
    with case.factory() as db:
        for recipient in ("u-owner", "owner2"):
            closed = db.query(Notification).filter_by(
                dedupe_key=f"review_unassigned:{key}:{recipient}"
            ).one()
            assert closed.type == ("review_decided" if action == "approve" else "review_closed")
            assert "等待团队负责人" not in closed.body
            assert closed.read_at == (datetime(2026, 1, 1) if recipient == "owner2" else None)
            untouched = db.query(Notification).filter_by(
                dedupe_key=f"review_unassigned:{other}:{recipient}"
            ).one()
            assert untouched.type == "review_unassigned"


def test_repeated_reassignment_has_one_live_notice_per_change(review_auth_case):
    """同一对成员再次改派仍须收到新通知，重复提交当前指派则不重复通知或审计。"""
    case = review_auth_case
    case.set_user("u-a")
    key = _request_review(case.client, "set-a", assignee_id="u-b")
    for index, recipient in enumerate(("u-c", "u-b", "u-c"), start=1):
        for _ in range(2):
            result = case.client.post(
                f"/api/case-sets/set-a/review-requests/{key}/reassign",
                json={"assignee_id": recipient, "expected_revision": 0},
            )
            assert result.status_code == 200
            assert result.json()["active_request"]["assignee_id"] == recipient
            with case.factory() as db:
                live = db.query(Notification).filter_by(type="review_requested").one()
                assert live.user_id == recipient and live.read_at is None
                assert db.query(Notification).filter_by(type="review_closed").count() == index
                assert db.query(AuditLog).filter_by(action="case_review_reassign").count() == index
    case.set_user("u-c")
    assert _decide(case.client, "set-a", key).status_code == 200
    with case.factory() as db:
        assert db.query(Notification).filter_by(type="review_requested").count() == 0
        assert db.query(Notification).filter_by(type="review_decided", user_id="u-c").count() == 1


def test_unassigned_request_can_only_be_decided_by_owner_or_admin(review_auth_case):
    """未指派请求进入「待负责人处理」：成员与被指派人语义均 403，Owner 可决策。"""
    case = review_auth_case
    case.set_user("u-a")
    request_id = _request_review(case.client, "set-a", assignee_id=None)
    with case.factory() as db:
        assert db.get(CaseReviewRequest, request_id).assignee_id is None

    for actor in ("u-a", "u-b", "u-c"):
        case.set_user(actor)
        denied = _decide(case.client, "set-a", request_id)
        assert denied.status_code == 403, (actor, denied.text)
        assert denied.json()["code"] == "DENIED"

    case.set_user("u-owner")
    approved = _decide(case.client, "set-a", request_id)
    assert approved.status_code == 200, approved.text
    assert approved.json()["active_request"] is None


def test_reassign_request_requires_authority_and_notifies_new_assignee(review_auth_case):
    """发起人/Owner 可改派 pending；不能派给请求发起人；旧提醒关闭、新提醒送达并写审计。"""
    case = review_auth_case
    case.set_user("u-a")
    request_id = _request_review(case.client, "set-a", assignee_id="u-b")

    # 改派是新增能力，即使灰度 off/audit 也不能让普通第三方越过权限。
    case.monkeypatch.setattr(settings, "role_enforcement_mode", "off")
    case.set_user("u-b")
    denied = case.client.post(
        f"/api/case-sets/set-a/review-requests/{request_id}/reassign",
        json={"assignee_id": "u-c", "expected_revision": 0},
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "DENIED"
    case.monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")

    case.set_user("u-a")
    to_creator = case.client.post(
        f"/api/case-sets/set-a/review-requests/{request_id}/reassign",
        json={"assignee_id": "u-a", "expected_revision": 0},
    )
    assert to_creator.status_code == 400, to_creator.text
    assert "发起人" in to_creator.json()["message"]

    moved = case.client.post(
        f"/api/case-sets/set-a/review-requests/{request_id}/reassign",
        json={"assignee_id": "u-c", "expected_revision": 0},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["active_request"]["assignee_id"] == "u-c"
    with case.factory() as db:
        old_notice = db.query(Notification).filter_by(
            user_id="u-b", dedupe_key=f"review:{request_id}:requested"
        ).one()
        assert old_notice.type == "review_closed"
        new_notice = db.query(Notification).filter_by(user_id="u-c").one()
        assert new_notice.type == "review_requested"
        assert request_id in new_notice.dedupe_key
        audit = db.query(AuditLog).filter_by(action="case_review_reassign").one()
        assert audit.detail["previous_assignee_id"] == "u-b"
        assert audit.detail["assignee_id"] == "u-c"
        assert audit.detail["actor_role"] == "member"

    # 新负责人可正常决策；Owner 也可改派他人发起的请求。
    case.set_user("u-c")
    assert _decide(case.client, "set-a", request_id).status_code == 200
    case.set_user("u-b")
    other_id = _request_review(case.client, "set-b", assignee_id="u-a")
    case.set_user("u-owner")
    owner_moved = case.client.post(
        f"/api/case-sets/set-b/review-requests/{other_id}/reassign",
        json={"assignee_id": "u-c", "expected_revision": 0},
    )
    assert owner_moved.status_code == 200, owner_moved.text
    assert owner_moved.json()["active_request"]["assignee_id"] == "u-c"


def test_member_cannot_request_review_on_others_draft(review_auth_case):
    """User 只能对本人未入库草稿发起评审；Owner/Admin 可对任意草稿发起。"""
    case = review_auth_case
    case.set_user("u-b")
    denied = case.client.post(
        "/api/case-sets/set-a/review-requests",
        json={"assignee_id": "u-c", "expected_revision": 0},
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "DENIED"

    case.set_user("u-owner")
    created = case.client.post(
        "/api/case-sets/set-a/review-requests",
        json={"assignee_id": "u-c", "expected_revision": 0},
    )
    assert created.status_code == 200, created.text


def test_owner_can_decide_others_request_but_not_own(review_auth_case):
    """Owner 可决策他人请求，但不得决策自己发起的请求（任何角色都不例外）。"""
    case = review_auth_case
    case.set_user("u-a")
    first_id = _request_review(case.client, "set-a", assignee_id="u-b")
    case.set_user("u-owner")
    assert _decide(case.client, "set-a", first_id).status_code == 200

    # Owner 在他人草稿上发起属于自己的评审请求，再尝试自审。
    own_id = _request_review(case.client, "set-a", assignee_id="u-b")
    own_review = _decide(case.client, "set-a", own_id)
    assert own_review.status_code == 403, own_review.text
    assert "自己发起" in own_review.json()["message"]
    case.set_user("u-admin")
    assert _decide(case.client, "set-a", own_id).status_code == 200


def test_withdraw_permissions_and_objection_authority(review_auth_case):
    """待审请求由发起人/Owner 撤回；已提修改意见只能由原评审人或 Owner 撤回。"""
    case = review_auth_case
    case.set_user("u-b")
    pending_id = _request_review(case.client, "set-b", assignee_id="u-a")

    case.set_user("u-c")
    assert _withdraw(case.client, "set-b", pending_id).status_code == 403
    case.set_user("u-b")
    closed = _withdraw(case.client, "set-b", pending_id, reason="需求已澄清")
    assert closed.status_code == 200, closed.text
    assert closed.json()["active_request"] is None

    # 重新发起并由被指派人提出修改意见。
    objection_id = _request_review(case.client, "set-b", assignee_id="u-a")
    case.set_user("u-a")
    changed = _decide(case.client, "set-b", objection_id, "changes_requested", "请补充异常分支")
    assert changed.status_code == 200, changed.text

    case.set_user("u-b")  # 发起人不能撤回他人意见
    requester_withdraw = _withdraw(case.client, "set-b", objection_id)
    assert requester_withdraw.status_code == 403, requester_withdraw.text
    case.set_user("u-c")
    assert _withdraw(case.client, "set-b", objection_id).status_code == 403
    case.set_user("u-a")  # 原评审人可撤回
    withdrawn = _withdraw(case.client, "set-b", objection_id, reason="已核对不适用")
    assert withdrawn.status_code == 200, withdrawn.text
    with case.factory() as db:
        review = db.get(CaseReviewRequest, objection_id)
        assert review.status == "changes_requested"
        assert review.resolution_note == "已核对不适用"
    assert withdrawn.json()["review_state"] == "draft"


def test_expired_draft_review_writes_are_rejected(review_auth_case):
    """确认期限已过的草稿不得再发起/决策/撤回评审或创建版本，避免生成 review_approved 快照。"""
    case = review_auth_case
    case.set_user("u-a")
    request_id = _request_review(case.client, "set-a", assignee_id="u-b")
    expired_at = datetime.now(UTC) - timedelta(hours=1)
    with case.factory.begin() as db:
        db.get(CaseSet, "set-a").expires_at = expired_at
        db.get(CaseSet, "set-b").expires_at = expired_at

    case.set_user("u-b")
    decision = _decide(case.client, "set-a", request_id)
    assert decision.status_code == 400, decision.text
    assert decision.json()["code"] == "VALIDATION"
    assert "确认已超时" in decision.json()["message"]
    with case.factory() as db:
        assert db.get(CaseReviewRequest, request_id).status == "pending"
        assert db.query(CaseSetVersion).count() == 0

    case.set_user("u-b")
    new_request = case.client.post(
        "/api/case-sets/set-b/review-requests", json={"expected_revision": 0}
    )
    assert new_request.status_code == 400, new_request.text
    assert "确认已超时" in new_request.json()["message"]

    version = case.client.post(
        "/api/case-sets/set-b/versions", json={"reason": "超时后存版"}
    )
    assert version.status_code == 400, version.text
    assert "确认已超时" in version.json()["message"]
