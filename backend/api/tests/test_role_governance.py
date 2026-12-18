"""三端角色治理回归：灰度计数、Owner 审计脱敏、角色通知与待确认通知。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shared.role_notifications import (
    notify_case_set_terminal,
    notify_pending_case_confirm,
    notify_role_changed,
)
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.errors import AppError, ErrorCode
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
    RoleDenialCounter,
    Session,
    Task,
    TaskEvent,
    User,
)
from app.security import TOKEN_TYPE_ACCESS, create_token

_MODELS = (
    User,
    CaseSet,
    CaseItem,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSetVersion,
    CaseAsset,
    CaseAiJob,
    Notification,
    AuditLog,
    RoleDenialCounter,
    Session,
    Task,
    TaskEvent,
)


def _sqlite_metadata(metadata: MetaData) -> None:
    """把 PostgreSQL 专用类型降级为可建表的 SQLite 近似类型。"""
    for table in metadata.tables.values():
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


@pytest.fixture
def governance_db(monkeypatch):
    """隔离 SQLite 与四类角色，覆盖 `/api/admin`、`/api/owner` 与 `/api/users`。"""
    monkeypatch.setattr(settings, "role_enforcement_mode", "off")
    metadata = MetaData()
    for model in _MODELS:
        model.__table__.to_metadata(metadata)
    _sqlite_metadata(metadata)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    now = datetime.now(UTC)
    with factory.begin() as db:
        db.add_all(
            [
                User(id="u-member", username="member", password_hash="x", role="member"),
                User(id="u-other", username="other", password_hash="x", role="member"),
                User(id="u-owner", username="owner", password_hash="x", role="owner"),
                User(id="u-admin", username="admin", password_hash="x", role="admin"),
                CaseSet(
                    id="set-a",
                    name="治理草稿",
                    status="generated",
                    revision=0,
                    generated_count=1,
                    confirmed_count=0,
                    created_by="u-member",
                    expires_at=now + timedelta(hours=24),
                ),
                CaseItem(
                    id="case-a",
                    case_set_id="set-a",
                    strategy="正向",
                    priority="HX",
                    module="登录",
                    name="手机号登录成功",
                    precondition="已注册",
                    steps="1. 输入手机号与密码\n2. 点击登录",
                    expected="进入首页",
                    test_type="功能测试",
                    sort_order=0,
                ),
            ]
        )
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


def test_enforce_denials_are_aggregated_and_admin_can_query(governance_db):
    """enforce 拒绝不逐条写审计，按路由聚合；Admin 查询接口只读且受角色保护。"""
    case = governance_db
    case.monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")
    case.set_user("u-member")
    for _ in range(2):
        denied = case.client.post(
            "/api/case-sets/set-a/confirm",
            json={"ok": True, "expected_revision": 0},
        )
        assert denied.status_code == 403, denied.text
        assert denied.json()["code"] == "DENIED"
        assert denied.json()["details"]["scope"] == "role"

    with case.factory() as db:
        rows = db.query(RoleDenialCounter).all()
        assert len(rows) == 1
        assert rows[0].actor_role == "member"
        assert rows[0].method == "POST"
        assert rows[0].route_template == "/api/case-sets/{set_id}/confirm"
        assert rows[0].required_role == "owner"
        assert rows[0].count == 2
        assert db.query(AuditLog).filter(AuditLog.action == "role_guard_would_deny").count() == 0

    forbidden = case.client.get("/api/admin/role-enforcement")
    assert forbidden.status_code == 403
    case.set_user("u-admin")
    report = case.client.get("/api/admin/role-enforcement")
    assert report.status_code == 200, report.text
    data = report.json()
    assert data["mode"] == "enforce"
    assert data["enforce"]["total"] == 2
    assert data["enforce"]["counters"][0]["count"] == 2
    assert data["audit"]["total"] == 0


def test_unknown_role_only_reads_me_and_fails_closed_elsewhere(governance_db):
    """历史/未知角色可在 /me 安全展示，但访问任何业务接口均为 403 DENIED。"""
    from starlette.requests import Request

    from app.deps import get_current_user

    case = governance_db
    with case.factory.begin() as db:
        db.add(User(id="u-unknown", username="legacy", password_hash="x", role="readonly"))
    token = create_token("u-unknown", 1, TOKEN_TYPE_ACCESS, 60)
    cookie = f"aieval_session={token}".encode()

    def request(path: str) -> Request:
        return Request({
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(b"cookie", cookie)],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        })

    with case.factory() as db:
        assert get_current_user(request("/api/auth/me"), db).id == "u-unknown"
        with pytest.raises(AppError) as caught:
            get_current_user(request("/api/users"), db)
        assert caught.value.code == ErrorCode.DENIED
        assert caught.value.details["scope"] == "role"


def test_owner_audit_is_whitelisted_sanitized_and_without_ip(governance_db):
    """Owner 审计只返回业务/成员白名单，去掉 IP、原因正文与嵌套敏感字段。"""
    case = governance_db
    with case.factory.begin() as db:
        db.add_all(
            [
                AuditLog(
                    user_id="u-owner",
                    action="case_set_confirm",
                    target_type="case_set",
                    target_id="set-a",
                    ip="10.0.0.9",
                    detail={
                        "name": "治理草稿",
                        "ok": True,
                        "actor_role": "owner",
                        "reason": "SECRET_SOURCE_BODY",
                        "password": "secret",
                        "nested": {"text": "private"},
                    },
                ),
                AuditLog(
                    user_id="u-owner",
                    action="case_review_decision",
                    target_type="case_set",
                    target_id="set-a",
                    detail={"decision": "approved", "reason": "请按意见修改正文"},
                ),
                AuditLog(
                    user_id="u-owner",
                    action="role_change",
                    target_type="user",
                    target_id="u-member",
                    detail={"old_role": "member", "new_role": "owner", "actor_role": "admin"},
                ),
                AuditLog(
                    user_id="u-owner",
                    action="settings_update",
                    target_type="settings",
                    detail={"actor_role": "admin", "keys": ["max_running_tasks"]},
                ),
                AuditLog(
                    user_id="u-owner",
                    action="role_guard_would_deny",
                    target_type="route",
                    target_id="/api/dispatch/config",
                    detail={"actor_role": "member", "required_role": "admin"},
                ),
            ]
        )
    case.set_user("u-member")
    assert case.client.get("/api/owner/audit-logs").status_code == 403

    case.set_user("u-owner")
    response = case.client.get("/api/owner/audit-logs", params={"limit": 50})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 3
    actions = {item["action"] for item in data["items"]}
    assert actions == {"case_set_confirm", "case_review_decision", "role_change"}
    for item in data["items"]:
        assert "ip" not in item
        assert "reason" not in item["detail"]
        assert "password" not in item["detail"]
        assert "nested" not in item["detail"]
    by_action = {item["action"]: item for item in data["items"]}
    assert by_action["case_review_decision"]["detail"]["actor_role"] == "unknown"
    assert by_action["case_set_confirm"]["detail"]["ok"] is True

    # 显式请求白名单外动作仍返回空，不泄露平台级记录是否存在。
    hidden = case.client.get("/api/owner/audit-logs", params={"action": "settings_update"})
    assert hidden.status_code == 200
    assert hidden.json() == {"items": [], "total": 0}
    catalog = case.client.get("/api/owner/audit-actions")
    assert catalog.status_code == 200
    assert {item["action"] for item in catalog.json()["items"]} == actions

    # 灰度观察动作不进入 Admin 默认动作目录，仅显式 include_hidden 可查。
    case.set_user("u-admin")
    default_catalog = case.client.get("/api/admin/audit-actions").json()["items"]
    assert "role_guard_would_deny" not in {item["action"] for item in default_catalog}
    hidden_catalog = case.client.get(
        "/api/admin/audit-actions", params={"include_hidden": True}
    ).json()["items"]
    assert "role_guard_would_deny" in {item["action"] for item in hidden_catalog}


def test_role_change_writes_durable_notification(governance_db):
    """角色变更后目标即使旧会话失效，重新登录也能看到角色通知。"""
    case = governance_db
    changed = case.client.put("/api/users/u-member/role", json={"role": "owner"})
    assert changed.status_code == 200, changed.text
    with case.factory() as db:
        member = db.get(User, "u-member")
        assert member.role == "owner"
        notice = db.query(Notification).filter_by(user_id="u-member").one()
        assert notice.type == "role_changed"
        assert notice.dedupe_key == f"role_changed:u-member:{member.auth_version}"
        assert "成员" in notice.body and "团队负责人" in notice.body
        assert notice.link == "/notifications"


def test_case_ai_enqueue_records_capability_snapshot(governance_db):
    """页面 AI 作业入队写入能力码快照，不保存角色名。"""
    from app.routers.cases import _enqueue_case_ai

    case = governance_db
    with case.factory() as db:
        user = db.get(User, "u-member")
        review = _enqueue_case_ai(db, user, "review", {"case_set_id": "set-a", "revision": 0})
        generate = _enqueue_case_ai(db, user, "generate", {"source_text": "unit"})
        assert db.get(CaseAiJob, review["job_id"]).required_capability == "case_set:review"
        assert db.get(CaseAiJob, generate["job_id"]).required_capability == "account:active"


def test_owner_casegen_ratio_is_not_called_candidate_adoption(governance_db):
    """Owner 概览的 confirmed/generated 口径不裁剪、不改名为候选逐条采纳率。"""
    from app.routers.owner import _casegen_window

    case = governance_db
    now = datetime.now(UTC)
    with case.factory.begin() as db:
        db.add(Task(
            id="task-ratio",
            kind="testcase",
            status="succeeded",
            created_by="u-member",
            result={"generated_count": 2},
            created_at=now,
        ))
        db.add(CaseSet(
            id="set-ratio",
            name="人工增补集",
            status="confirmed",
            task_id="task-ratio",
            generated_count=2,
            confirmed_count=3,
            created_by="u-member",
            created_at=now,
        ))
    with case.factory() as db:
        result = _casegen_window(db, now, 7)
    assert result["generated"] == 2
    assert result["confirmed"] == 3
    assert result["confirmed_ratio"] == 1.5
    assert "adoption_rate" not in result


def test_pending_and_terminal_notifications_use_owner_then_admin_fallback(governance_db):
    """新待确认草稿优先通知 Owner，无 Owner 时回退 Admin；终态通知创建人且幂等。"""
    case = governance_db
    with case.factory.begin() as db:
        created = notify_pending_case_confirm(db, db.get(CaseSet, "set-a"))
        assert {row.user_id for row in created} == {"u-owner"}
        # 同事件重复调用不产生第二条。
        assert notify_pending_case_confirm(db, db.get(CaseSet, "set-a")) == []
        owner = db.get(User, "u-owner")
        owner.disabled = True
        second = CaseSet(
            id="set-b",
            name="无 Owner 草稿",
            status="generated",
            generated_count=1,
            created_by="u-member",
        )
        db.add(second)
        db.flush()
        rows = notify_pending_case_confirm(db, second)
        assert {row.user_id for row in rows} == {"u-admin"}

    with case.factory.begin() as db:
        db.add(User(id="u-terminal-owner", username="to", password_hash="x", role="owner"))
        creator = db.get(User, "u-member")
        creator.disabled = False
        target = db.get(CaseSet, "set-a")
        rows = notify_case_set_terminal(db, target, event="confirmed", actor_id="u-terminal-owner")
        assert [row.type for row in rows] == ["case_set_confirmed"]
        assert rows[0].user_id == "u-member"
        assert notify_case_set_terminal(db, target, event="confirmed", actor_id="u-terminal-owner") == []
        # 创建人自己操作不重复通知。
        assert notify_case_set_terminal(db, target, event="cancelled", actor_id="u-member") == []

    with case.factory.begin() as db:
        rows = notify_role_changed(
            db, user_id="u-other", old_role="member", new_role="admin", event_version=2
        )
        assert len(rows) == 1
        assert rows[0].type == "role_changed"
        assert notify_role_changed(
            db, user_id="u-other", old_role="member", new_role="admin", event_version=2
        ) == []


@pytest.mark.parametrize("mode", ["audit", "enforce"])
@pytest.mark.parametrize(
    ("actor", "visibility", "visible"),
    [
        ("u-owner", "private", False),
        ("u-admin", "private", False),
        ("u-owner", None, False),
        ("u-admin", "deleted", False),
        ("u-owner", "team", True),
        ("u-member", "private", True),
    ],
)
def test_cancel_matches_detail_source_visibility(governance_db, mode, actor, visibility, visible):
    """首次和重复取消都按查看者裁剪原文，且不改写原始任务快照。"""
    case = governance_db
    case.monkeypatch.setattr(settings, "role_enforcement_mode", mode)
    source = {"text": "仅用于回归的需求原文"}
    with case.factory.begin() as db:
        if visibility:
            deleted = visibility == "deleted"
            db.add(Session(
                id="source", user_id="u-member", visibility="team" if deleted else visibility,
                deleted_at=datetime.now(UTC) if deleted else None,
            ))
        db.add(Task(
            id="t-source", kind="testcase", status="queued", created_by="u-member",
            session_id="source" if visibility else None,
            config={"case_source": source}, progress={}, result={},
        ))

    case.set_user(actor)
    url = "/api/tasks/t-source"
    expected = source if visible else {"text_chars": len(source["text"])}
    for response in (case.client.get(url), case.client.post(url + "/cancel"),
                     case.client.post(url + "/cancel")):
        assert response.status_code == 200
        assert response.json()["config"]["case_source"] == expected
    with case.factory() as db:
        assert db.get(Task, "t-source").config["case_source"] == source
        assert db.query(AuditLog).filter_by(action="task_cancel").count() == 1


def test_owner_cancels_other_member_waiting_task_with_linked_side_effects(governance_db):
    """Owner 可取消成员待确认任务，同事务废弃草稿/关闭评审/通知创建人并审计。"""
    case = governance_db
    now = datetime.now(UTC)
    with case.factory.begin() as db:
        db.add_all(
            [
                Task(
                    id="t-cancel",
                    kind="testcase",
                    status="awaiting_case_confirm",
                    created_by="u-member",
                    config={},
                    progress={},
                    result={},
                ),
                CaseSet(
                    id="set-cancel",
                    name="待确认草稿",
                    status="generated",
                    task_id="t-cancel",
                    created_by="u-member",
                    generated_count=1,
                    confirmed_count=0,
                    revision=0,
                    expires_at=now + timedelta(hours=24),
                ),
                CaseReviewRequest(
                    id="req-cancel",
                    case_set_id="set-cancel",
                    assignee_id="u-other",
                    status="pending",
                    created_by="u-member",
                    revision=0,
                ),
            ]
        )

    # 列表能力位由服务端计算：Owner 可取消，但不能重跑他人任务。
    case.set_user("u-owner")
    records = case.client.get("/api/case-sets/generation-records")
    assert records.status_code == 200, records.text
    row = next(item for item in records.json()["items"] if item["id"] == "t-cancel")
    assert row["can_cancel"] is True
    assert row["can_retry"] is False

    # 普通成员仍不能取消他人任务，且拒绝不留下半条副作用。
    case.set_user("u-other")
    denied = case.client.post("/api/tasks/t-cancel/cancel")
    assert denied.status_code == 403, denied.text

    case.set_user("u-owner")
    cancelled = case.client.post("/api/tasks/t-cancel/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

    with case.factory() as db:
        assert db.get(Task, "t-cancel").status == "cancelled"
        linked = db.get(CaseSet, "set-cancel")
        assert linked.status == "cancelled" and linked.review_assignee_id is None
        review = db.get(CaseReviewRequest, "req-cancel")
        assert review.status == "cancelled" and review.decided_by == "u-owner"
        notice = db.query(Notification).filter_by(
            user_id="u-member", dedupe_key="case_set:cancelled:set-cancel:u-member"
        ).one()
        assert notice.type == "case_set_cancelled"
        audits = {
            log.action: log
            for log in db.query(AuditLog)
            .filter(AuditLog.action.in_(["task_cancel", "case_set_cancel"]))
            .all()
        }
        assert set(audits) == {"task_cancel", "case_set_cancel"}
        assert audits["task_cancel"].detail["actor_role"] == "owner"
        assert audits["case_set_cancel"].detail["actor_role"] == "owner"
        assert audits["case_set_cancel"].detail["source"] == "task_cancel"

    # Owner/Admin 重跑他人任务仍不开放。
    rerun = case.client.post("/api/tasks/t-cancel/rerun")
    assert rerun.status_code == 403, rerun.text
