"""引导管理员重启语义回归（R-ROLE-10 / AC-ROLE-09）。"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main as app_main
from app.config import settings
from app.models import AuditLog, Notification, User


def _factory():
    """构造仅含引导账号相关三张表的隔离 SQLite 会话工厂。"""
    metadata = MetaData()
    for model in (User, AuditLog, Notification):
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
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    return SimpleNamespace(
        engine=engine,
        factory=sessionmaker(engine, autoflush=False, expire_on_commit=False),
    )


def _configure(monkeypatch, case):
    monkeypatch.setattr(settings, "bootstrap_admin_username", "admin")
    monkeypatch.setattr(settings, "bootstrap_admin_password", "StrongPass123")
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(app_main, "SessionLocal", case.factory)
    revoked: list[str] = []
    monkeypatch.setattr(app_main.SESSION_CONNECTION_HUB, "revoke_user", revoked.append)
    return revoked


def test_bootstrap_keeps_explicit_role_when_another_active_admin_exists(monkeypatch):
    """存在活跃 Admin 时，重启不得把被显式改为 owner 的引导账号写回 admin。"""
    case = _factory()
    revoked = _configure(monkeypatch, case)
    with case.factory.begin() as db:
        db.add_all(
            [
                User(
                    id="bootstrap",
                    username="admin",
                    password_hash="x",
                    role="owner",
                    auth_version=3,
                ),
                User(
                    id="other-admin",
                    username="other-admin",
                    password_hash="x",
                    role="admin",
                    auth_version=1,
                ),
            ]
        )

    app_main._bootstrap_admin()

    with case.factory() as db:
        bootstrap = db.get(User, "bootstrap")
        assert bootstrap.role == "owner"
        assert bootstrap.auth_version == 3
        assert db.query(AuditLog).filter(AuditLog.action == "bootstrap_admin_restore").count() == 0
        assert db.query(Notification).filter(Notification.type == "role_changed").count() == 0
    assert revoked == []
    case.engine.dispose()


def test_bootstrap_restores_admin_only_when_no_active_admin_remains(monkeypatch):
    """无活跃 Admin 时恢复引导账号，递增 av、写审计、发通知并撤销旧连接。"""
    case = _factory()
    revoked = _configure(monkeypatch, case)
    with case.factory.begin() as db:
        db.add_all(
            [
                User(
                    id="bootstrap",
                    username="admin",
                    password_hash="x",
                    role="owner",
                    auth_version=4,
                ),
                User(
                    id="disabled-admin",
                    username="disabled-admin",
                    password_hash="x",
                    role="admin",
                    disabled=True,
                    auth_version=1,
                ),
            ]
        )

    app_main._bootstrap_admin()

    with case.factory() as db:
        bootstrap = db.get(User, "bootstrap")
        assert bootstrap.role == "admin"
        assert bootstrap.auth_version == 5
        audit = db.query(AuditLog).filter(AuditLog.action == "bootstrap_admin_restore").one()
        assert audit.detail["actor_role"] == "system"
        assert audit.detail["old_role"] == "owner"
        assert audit.detail["new_role"] == "admin"
        notice = db.query(Notification).filter(Notification.type == "role_changed").one()
        assert notice.user_id == "bootstrap"
        assert "团队负责人" in notice.body and "管理员" in notice.body
    assert revoked == ["bootstrap"]
    case.engine.dispose()
