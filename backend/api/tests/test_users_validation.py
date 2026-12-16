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

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AuditLog, User

_NEEDED_MODELS = (User, AuditLog)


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
    """多带 role 必须失败，但错误体要告诉前端是哪个字段出的问题。"""
    resp = users_case.client.post(
        "/api/users",
        json={"username": "uitest01", "password": "UiTest2026x", "role": "member"},
    )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION"
    assert body["message"] == "请检查标红字段"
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
    """预置管理员、三种非管理角色与停用成员，均带邮箱和最近登录信息。"""
    from datetime import UTC, datetime

    login_at = datetime(2025, 6, 1, 12, 30, tzinfo=UTC)
    expected = {
        "u-admin": ("admin@example.test", "10.0.0.1"),
        "u-member": ("member@example.test", "10.0.0.2"),
        "u-engineer": ("engineer@example.test", "10.0.0.3"),
        "u-readonly": ("readonly@example.test", "10.0.0.4"),
        "u-disabled": ("disabled-member@example.test", "10.0.0.5"),
    }
    with users_case.factory.begin() as db:
        admin = db.get(User, "u-admin")
        admin.email, admin.last_login_ip = expected["u-admin"]
        admin.last_login_at = login_at
        for user_id, username, role, disabled in (
            ("u-member", "member", "member", False),
            ("u-engineer", "engineer", "engineer", False),
            ("u-readonly", "readonly", "readonly", False),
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


@pytest.mark.parametrize("viewer_id", ["u-member", "u-engineer", "u-readonly"])
def test_non_admin_directory_masks_other_users_contact_and_login(users_case, viewer_id):
    """非管理员读取成员目录时，他人邮箱与最近登录信息置空，本人保留实际值。

    目录范围、总数、排序与分页不变，响应键名不删除，其它协作者选择字段保持原值。
    """
    expected = _seed_directory_users(users_case)
    admin_page = users_case.client.get("/api/users?offset=0&limit=50")
    assert admin_page.status_code == 200
    admin_items = admin_page.json()
    admin_by_id = {item["id"]: item for item in admin_items["items"]}

    users_case.set_user(viewer_id)
    response = users_case.client.get("/api/users?offset=0&limit=50")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == admin_items["total"]
    assert [item["id"] for item in data["items"]] == [item["id"] for item in admin_items["items"]]
    assert set(data) == set(admin_items)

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
