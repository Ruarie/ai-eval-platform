"""成员开通接口回归：契约外字段必须被拒，且错误要能定位到具体字段。

背景：前端曾提交 ``role``，后端 ``extra="forbid"`` 直接 422 → 归一为 400 后只剩
一句「请检查标红字段」，表单无法标红，表现为「开通新成员总是失败且没有原因」。
本文件同时锁定两件事：① 错误体带 ``fields``；② 不带 role 时能正常创建。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AuditLog, Task, User

_NEEDED_MODELS = (User, AuditLog, Task)


@pytest.fixture
def users_case():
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
    factory = sessionmaker(engine, expire_on_commit=False)

    with factory.begin() as db:
        db.add(
            User(
                id="u-admin",
                username="admin",
                display_name="管理员",
                password_hash="x",
                role="admin",
                disabled=False,
            )
        )

    # 当前请求用户可按用例切换；默认管理员，保持既有分页/停用用例不受影响。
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
            set_user=lambda user_id: state.__setitem__("user_id", user_id),
        )
    finally:
        app.dependency_overrides = old_overrides


def test_extra_field_is_rejected_with_field_detail(users_case):
    """契约外字段必须失败，但错误体要告诉前端是哪个字段出的问题。"""
    resp = users_case.client.post(
        "/api/users",
        json={"username": "uitest01", "password": "UiTest2026x", "nickname": "x"},
    )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION"
    assert body["message"] == "请检查标红字段"
    assert "nickname" in body["fields"], body
    assert body["fields"]["nickname"]


def test_unknown_role_is_rejected_with_field_detail(users_case):
    """历史 engineer/readonly 已从角色枚举移除：未知角色按 400 字段错误拒绝。"""
    resp = users_case.client.post(
        "/api/users",
        json={"username": "uitest01", "password": "UiTest2026x", "role": "engineer"},
    )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION"
    assert "role" in body["fields"], body
    assert body["fields"]["role"]


def test_create_member_without_role_succeeds(users_case):
    """正常契约：只传用户名/密码/显示名，角色由服务端恒写 member。"""
    resp = users_case.client.post(
        "/api/users",
        json={
            "username": "uitest02",
            "password": "UiTest2026x",
            "display_name": "测试成员",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["username"] == "uitest02"
    assert body["display_name"] == "测试成员"
    assert body["role"] == "member"

    with users_case.factory() as db:
        saved = db.query(User).filter(User.username == "uitest02").one()
        assert saved.role == "member"
        actions = [row.action for row in db.query(AuditLog).all()]
        assert "user_create" in actions


def test_cannot_disable_last_active_admin(users_case):
    """有其他活跃成员时，也不能把最后一名管理员停用后锁死管理端。"""
    with users_case.factory.begin() as db:
        db.add(User(id="u-member", username="member", password_hash="x", role="member", disabled=False))
    resp = users_case.client.put("/api/users/u-admin/status", json={"disabled": True})
    assert resp.status_code == 400, resp.text
    assert "最后一名管理员" in resp.json()["message"]
    with users_case.factory() as db:
        assert db.get(User, "u-admin").disabled is False


def test_can_disable_admin_when_another_admin_exists(users_case):
    """保留至少一名活跃管理员时允许停用其他管理员。"""
    with users_case.factory.begin() as db:
        db.add(User(id="u-admin2", username="admin2", password_hash="x", role="admin", disabled=False))
    resp = users_case.client.put("/api/users/u-admin/status", json={"disabled": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["disabled"] is True


def test_members_with_equal_creation_time_are_stably_paginated(users_case):
    """同一时间创建的成员跨页读取时不遗漏或重复，停用账号仍计入目录。"""
    from datetime import UTC, datetime

    with users_case.factory.begin() as db:
        for index in range(201):
            db.add(User(id=f"same-{index:03}", username=f"member-{index:03}",
                        password_hash="x", disabled=index == 200,
                        created_at=datetime(2025, 1, 1, tzinfo=UTC)))
    ids = []
    for offset in range(0, 250, 50):
        response = users_case.client.get(f"/api/users?offset={offset}&limit=50")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 202
        ids.extend(item["id"] for item in data["items"])
    assert len(ids) == len(set(ids)) == 202
    assert [item for item in ids if item.startswith("same-")] == [f"same-{i:03}" for i in reversed(range(201))]


def _seed_directory_users(users_case) -> dict[str, tuple[str, str]]:
    """预置管理员、成员、团队负责人与停用成员，均带邮箱和最近登录信息。"""
    from datetime import UTC, datetime

    login_at = datetime(2025, 6, 1, 12, 30, tzinfo=UTC)
    expected = {
        "u-admin": ("admin@example.test", "10.0.0.1"),
        "u-member": ("member@example.test", "10.0.0.2"),
        "u-owner": ("owner@example.test", "10.0.0.3"),
        "u-disabled": ("disabled-member@example.test", "10.0.0.4"),
    }
    with users_case.factory.begin() as db:
        admin = db.get(User, "u-admin")
        admin.email, admin.last_login_ip = expected["u-admin"]
        admin.last_login_at = login_at
        for user_id, username, role, disabled in (
            ("u-member", "member", "member", False),
            ("u-owner", "owner", "owner", False),
            ("u-disabled", "disabled-member", "member", True),
        ):
            email, ip = expected[user_id]
            db.add(User(
                id=user_id,
                username=username,
                display_name=username,
                email=email,
                password_hash="x",
                role=role,
                disabled=disabled,
                last_login_at=login_at,
                last_login_ip=ip,
            ))
    return expected


def test_member_directory_masks_other_users_contact_and_login(users_case):
    """普通成员读取成员目录时，他人邮箱与最近登录信息置空，本人保留实际值（R-ROLE-07）。

    目录范围、总数、排序与分页不变，响应键名不删除，其它协作者选择字段保持原值。
    """
    expected = _seed_directory_users(users_case)
    admin_page = users_case.client.get("/api/users?offset=0&limit=50")
    assert admin_page.status_code == 200
    admin_items = admin_page.json()
    admin_by_id = {item["id"]: item for item in admin_items["items"]}

    users_case.set_user("u-member")
    response = users_case.client.get("/api/users?offset=0&limit=50")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == admin_items["total"]
    assert [item["id"] for item in data["items"]] == [item["id"] for item in admin_items["items"]]
    assert set(data) == set(admin_items)

    viewer_id = "u-member"
    by_id = {item["id"]: item for item in data["items"]}
    for user_id, item in by_id.items():
        assert {"email", "last_login_at", "last_login_ip"} <= set(item)
        if user_id == viewer_id:
            assert item["email"] == expected[user_id][0]
            assert item["last_login_ip"] == expected[user_id][1]
            assert item["last_login_at"] is not None
        else:
            assert item["email"] is None
            assert item["last_login_at"] is None
            assert item["last_login_ip"] is None
        # 其他成员仍可用于评审指派与展示，字段值与管理端视角一致。
        for key in ("username", "display_name", "role", "disabled", "must_change_password", "created_at"):
            assert item[key] == admin_by_id[user_id][key]

    # 分页读取同样返回脱敏结果且排序不变。
    page = users_case.client.get("/api/users?offset=1&limit=2")
    assert page.status_code == 200
    assert [item["id"] for item in page.json()["items"]] == [item["id"] for item in admin_items["items"][1:3]]
    assert page.json()["total"] == admin_items["total"]


def test_owner_directory_keeps_email_and_last_login_but_hides_ip(users_case):
    """团队负责人看他人可见邮箱与最近登录时间，但最后登录 IP 仅管理员与本人可见（Q-E）。"""
    expected = _seed_directory_users(users_case)
    users_case.set_user("u-owner")
    response = users_case.client.get("/api/users?offset=0&limit=50")
    assert response.status_code == 200, response.text
    by_id = {item["id"]: item for item in response.json()["items"]}
    for user_id, item in by_id.items():
        assert {"email", "last_login_at", "last_login_ip"} <= set(item)
        assert item["email"] == expected[user_id][0]
        assert item["last_login_at"] is not None
        if user_id == "u-owner":
            assert item["last_login_ip"] == expected[user_id][1]
        else:
            assert item["last_login_ip"] is None


@pytest.mark.parametrize("mode", ["off", "audit", "enforce"])
@pytest.mark.parametrize("actor", ["u-owner", "u-admin"])
def test_account_write_receipts_match_directory(users_case, monkeypatch, mode, actor):
    """资料与启停回执沿用目录可见范围，不能泄露或清除成员的登录 IP。"""
    monkeypatch.setattr(settings, "role_enforcement_mode", mode)
    expected = _seed_directory_users(users_case)
    users_case.set_user(actor)
    client = users_case.client
    url = "/api/users/u-member"
    for path, body in (
        (url, {"display_name": "新名称"}),
        (url + "/status", {"disabled": True}),
        (url + "/status", {"disabled": False}),
    ):
        response = client.put(path, json=body)
        assert response.status_code == 200
        items = client.get("/api/users").json()["items"]
        row = next(item for item in items if item["id"] == "u-member")
        assert response.json() == row
        assert row["email"] == expected["u-member"][0]
        assert row["last_login_at"]
        assert row["last_login_ip"] == (expected["u-member"][1] if actor == "u-admin" else None)
    with users_case.factory() as db:
        assert db.get(User, "u-member").last_login_ip == expected["u-member"][1]


def test_admin_directory_keeps_all_contact_and_login_values(users_case):
    """管理员读取成员目录时所有行（含停用成员）保留实际邮箱与最近登录信息。"""
    expected = _seed_directory_users(users_case)
    response = users_case.client.get("/api/users?offset=0&limit=50")
    assert response.status_code == 200
    items = {item["id"]: item for item in response.json()["items"]}
    for user_id, (email, ip) in expected.items():
        assert items[user_id]["email"] == email
        assert items[user_id]["last_login_ip"] == ip
        assert items[user_id]["last_login_at"] is not None
    assert items["u-disabled"]["disabled"] is True
    assert items["u-disabled"]["email"] == "disabled-member@example.test"


def _seed_account(users_case, user_id: str, role: str, password: str = "TestPass123") -> None:
    """直接落库一个带密码与角色的活跃账号，供 Owner/Admin 权限矩阵复用。"""
    from app.security import hash_password

    with users_case.factory.begin() as db:
        db.add(User(
            id=user_id,
            username=user_id,
            display_name=user_id,
            password_hash=hash_password(password),
            role=role,
            disabled=False,
        ))


def test_admin_can_create_owner_and_audit_records_role(users_case):
    """Admin 可任命任意角色；开户审计记录角色与操作者角色（R-ROLE-03/R-AUD-01）。"""
    resp = users_case.client.post(
        "/api/users",
        json={"username": "new-owner", "password": "OwnerPass123", "role": "owner"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["role"] == "owner"
    with users_case.factory() as db:
        saved = db.query(User).filter(User.username == "new-owner").one()
        assert saved.role == "owner"
        log = db.query(AuditLog).filter(AuditLog.action == "user_create").one()
        assert log.detail["role"] == "owner"
        assert log.detail["actor_role"] == "admin"


def test_owner_can_only_create_member_accounts(users_case):
    """Owner 开户缺省得到 member；传 owner/admin 返回 403 DENIED 且不创建账号。"""
    _seed_account(users_case, "u-owner", "owner")
    users_case.set_user("u-owner")
    for forbidden in ("owner", "admin"):
        resp = users_case.client.post(
            "/api/users",
            json={"username": f"bad-{forbidden}", "password": "MemberPass123", "role": forbidden},
        )
        assert resp.status_code == 403, resp.text
        assert resp.json()["code"] == "DENIED"
    default = users_case.client.post(
        "/api/users", json={"username": "new-member", "password": "MemberPass123"},
    )
    assert default.status_code == 201, default.text
    assert default.json()["role"] == "member"
    explicit = users_case.client.post(
        "/api/users",
        json={"username": "new-member-2", "password": "MemberPass123", "role": "member"},
    )
    assert explicit.status_code == 201, explicit.text
    with users_case.factory() as db:
        assert db.query(User).filter(User.username.in_(["bad-owner", "bad-admin"])).count() == 0


def test_owner_manages_only_member_accounts(users_case):
    """Owner 对 Owner/Admin 的任何账号写操作返回 403，对 member 正常（R-ROLE-05）。"""
    _seed_account(users_case, "u-owner", "owner")
    _seed_account(users_case, "u-member", "member", "MemberPass123")
    _seed_account(users_case, "u-owner2", "owner")
    users_case.set_user("u-owner")
    assert users_case.client.put("/api/users/u-admin", json={"display_name": "改名"}).status_code == 403
    assert users_case.client.put("/api/users/u-owner2/status", json={"disabled": True}).status_code == 403
    assert users_case.client.post(
        "/api/users/u-admin/reset-password",
        json={"password": "ResetPass123", "current_password": "TestPass123"},
    ).status_code == 403
    ok = users_case.client.put("/api/users/u-member", json={"display_name": "成员改名"})
    assert ok.status_code == 200, ok.text
    status = users_case.client.put("/api/users/u-member/status", json={"disabled": True})
    assert status.status_code == 200 and status.json()["disabled"] is True


def test_role_change_is_admin_only_with_protections(users_case):
    """角色变更仅 Admin；不可改自己；末位 Admin 不可降级/停用；变更递增 auth_version（R-ROLE-04/06）。"""
    _seed_account(users_case, "u-member", "member")
    _seed_account(users_case, "u-owner", "owner")
    _seed_account(users_case, "u-admin2", "admin")
    users_case.set_user("u-owner")
    denied = users_case.client.put("/api/users/u-member/role", json={"role": "owner"})
    assert denied.status_code == 403 and denied.json()["code"] == "DENIED"

    users_case.set_user("u-admin")
    self_change = users_case.client.put("/api/users/u-admin/role", json={"role": "member"})
    assert self_change.status_code == 400
    with users_case.factory() as db:
        before = db.get(User, "u-member").auth_version
        admin_before = db.get(User, "u-admin").auth_version
    changed = users_case.client.put("/api/users/u-member/role", json={"role": "owner"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["role"] == "owner"
    with users_case.factory() as db:
        member = db.get(User, "u-member")
        assert member.role == "owner" and member.auth_version == before + 1
        admin = db.get(User, "u-admin")
        assert admin.role == "admin" and admin.auth_version == admin_before
        log = db.query(AuditLog).filter(AuditLog.action == "role_change").one()
        assert log.detail == {
            "actor_id": "u-admin",
            "actor_role": "admin",
            "target_id": "u-member",
            "old_role": "member",
            "new_role": "owner",
        }

    # 两名活跃 Admin 时允许降级其中一名；降级后剩下的 Admin 不能停用/降级自己。
    downgrade_ok = users_case.client.put("/api/users/u-admin2/role", json={"role": "owner"})
    assert downgrade_ok.status_code == 200, downgrade_ok.text
    # 只剩 u-admin 一名管理员：不可改自己角色，也不可停用自己。
    assert users_case.client.put("/api/users/u-admin/role", json={"role": "member"}).status_code == 400
    assert users_case.client.put("/api/users/u-admin/status", json={"disabled": True}).status_code == 400


def test_owner_activity_and_audit_are_limited_to_members(users_case):
    """Owner 的活动统计与成员审计轨迹仅覆盖 member 范围；Admin 不受此限（B-56）。"""
    from datetime import UTC, datetime

    _seed_account(users_case, "u-owner", "owner")
    _seed_account(users_case, "u-member", "member")
    now = datetime.now(UTC)
    with users_case.factory.begin() as db:
        db.add_all([
            AuditLog(user_id="u-admin", action="login", ts=now),
            AuditLog(user_id="u-owner", action="login", ts=now),
            AuditLog(user_id="u-member", action="login", ts=now),
            AuditLog(user_id="u-member", action="user_update", ts=now),
            AuditLog(
                user_id="u-member",
                action="settings_update",
                ts=now,
                detail={"keys": ["max_running_tasks"]},
            ),
            AuditLog(
                user_id="u-member",
                action="role_guard_would_deny",
                ts=now,
                detail={"required_role": "admin"},
            ),
            AuditLog(
                user_id="u-member",
                action="agent_prompt_update",
                ts=now,
                detail={"overlay_length": 12},
            ),
        ])
    users_case.set_user("u-owner")
    summary = users_case.client.get("/api/users/activity-summary")
    assert summary.status_code == 200, summary.text
    kpis = summary.json()["kpis"]
    assert kpis["total_members"] == 1
    assert kpis["active_members"] == 1
    assert kpis["login_count"] == 1
    assert users_case.client.get("/api/users/u-admin/audit-logs").status_code == 403
    assert users_case.client.get("/api/users/u-owner/audit-logs").status_code == 403
    member_logs = users_case.client.get("/api/users/u-member/audit-logs")
    assert member_logs.status_code == 200, member_logs.text
    assert member_logs.json()["total"] == 2
    # 成员审计入口也必须套 Owner 动作白名单，不能绕过平台配置/灰度记录隔离。
    assert {item["action"] for item in member_logs.json()["items"]} == {"login", "user_update"}

    users_case.set_user("u-admin")
    admin_logs = users_case.client.get("/api/users/u-member/audit-logs")
    assert admin_logs.status_code == 200, admin_logs.text
    assert admin_logs.json()["total"] == 5
    assert "settings_update" in {item["action"] for item in admin_logs.json()["items"]}
