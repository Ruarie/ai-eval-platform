"""调度内核路由单测（不依赖数据库连接）。

心跳超时判定为纯函数单测；未登录请求在依赖注入阶段即被 401 拒绝。
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shared.models import JSONB
from sqlalchemy import Integer, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import (
    AuditLog,
    CaseAiJob,
    DatasetImport,
    DispatchEvent,
    DispatchWorker,
    Setting,
    Task,
)
from app.routers.dispatch import HEARTBEAT_TIMEOUT, _effective_state


def _worker(state: str, heartbeat: datetime | None = None) -> SimpleNamespace:
    """构造仅含心跳判定所需字段的节点替身。"""
    return SimpleNamespace(state=state, last_heartbeat_at=heartbeat)


class TestEffectiveState:
    """心跳超时的 busy/idle 节点按离线对待，显式治理状态原样保留。"""

    def test_fresh_idle_stays_idle(self) -> None:
        assert _effective_state(_worker("idle", datetime.now(UTC))) == "idle"

    def test_fresh_busy_stays_busy(self) -> None:
        assert _effective_state(_worker("busy", datetime.now(UTC))) == "busy"

    def test_stale_busy_becomes_offline(self) -> None:
        stale = datetime.now(UTC) - HEARTBEAT_TIMEOUT - timedelta(seconds=1)
        assert _effective_state(_worker("busy", stale)) == "offline"

    def test_missing_heartbeat_is_offline(self) -> None:
        assert _effective_state(_worker("idle", None)) == "offline"

    def test_naive_heartbeat_treated_as_utc(self) -> None:
        """无时区心跳按 UTC 解释（兼容数据库返回 naive datetime）。"""
        naive = datetime.now(UTC).replace(tzinfo=None)
        assert _effective_state(_worker("idle", naive)) == "idle"

    def test_explicit_states_preserved(self) -> None:
        """draining/offline 为显式治理状态，不参与心跳超时降级。"""
        for state in ("draining", "offline", "restarting"):
            assert _effective_state(_worker(state, datetime.now(UTC))) == state


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/dispatch/overview", None),
        ("GET", "/api/dispatch/workers", None),
        ("POST", "/api/dispatch/workers", {"id": "w-1", "name": "节点一"}),
        ("PUT", "/api/dispatch/workers/w-1", {"state": "draining"}),
        ("PUT", "/api/dispatch/config", {"strategy": "负载均衡"}),
        ("PUT", "/api/dispatch/config", {"paused": True}),
        ("POST", "/api/dispatch/workers/w-1/restart", None),
        ("GET", "/api/dispatch/events", None),
    ],
)
def test_dispatch_endpoints_require_auth(method: str, path: str, body) -> None:
    """未登录一律 401 UNAUTHORIZED。"""
    client = TestClient(app)
    resp = client.request(method, path, json=body)
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHORIZED"


@pytest.fixture
def dispatch_db(monkeypatch):
    """用真实 ORM 读写独立内存库，且不启动平台 lifespan。"""
    compiles(JSONB, "sqlite")(lambda *_args, **_kwargs: "JSON")
    monkeypatch.setattr(AuditLog.__table__.c.id, "type", Integer())
    monkeypatch.setattr(DispatchEvent.__table__.c.id, "type", Integer())
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    for model in (Task, CaseAiJob, DatasetImport, DispatchEvent, DispatchWorker, Setting, AuditLog):
        model.__table__.create(engine)
    with Session(engine) as db:
        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id="ops"))
        yield db, TestClient(app)
    engine.dispose()


def test_overview_separates_live_workloads_from_history_and_manual_review(dispatch_db):
    db, client = dispatch_db
    for index, (kind, status) in enumerate([
        ("testcase", "queued"), ("testcase", "running"), ("testcase", "awaiting_case_confirm"),
        ("testcase", "succeeded"), ("benchmark", "queued"), ("stress", "running"),
    ]):
        db.add(Task(id=f"task-{index}", kind=kind, status=status, created_by="someone"))
    for index, (kind, status) in enumerate([
        ("generate", "queued"), ("compare", "queued"), ("review", "running"), ("review", "failed"),
    ]):
        db.add(CaseAiJob(id=f"job-{index}", user_id="private-owner", kind=kind, status=status,
                         payload={"source_text": "private-body"}))
    for index, status in enumerate(["queued", "downloading", "validating", "parsing", "review_ready"]):
        db.add(DatasetImport(id=f"import-{index}", dataset_id="d", catalog_release_id="r",
                             request_fingerprint=str(index), manifest_hash="m",
                             status=status, created_by="private-owner"))
    db.add(Setting(key="max_running_tasks", value=True))
    db.commit()
    response = client.get("/api/dispatch/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["workloads"] == {
        "testcase": {"queued": 1, "running": 1, "awaiting_confirmation": 1},
        "case_ai": {"queued": 2, "running": 1},
        "dataset_import": {"queued": 1, "running": 3},
    }
    assert body["max_running_tasks"] == 3
    assert "private-owner" not in response.text and "private-body" not in response.text


def test_registered_worker_can_join_and_heartbeat_is_separate_from_governance(dispatch_db):
    db, client = dispatch_db
    response = client.post("/api/dispatch/workers", json={"id": "worker-new", "name": "新节点"})
    assert response.status_code == 201
    assert response.json()["state"] == "offline"
    row = db.get(DispatchWorker, "worker-new")
    assert row.state == "idle"  # 首次 Worker 心跳可接管，不能写成永久维护
    assert response.json()["heartbeat_alive"] is False

    now = datetime.now(UTC)
    row.last_heartbeat_at = now
    row.state = "draining"
    row.current_task_id = "testcase-123"
    db.add(Task(id=row.current_task_id, kind="testcase", status="running", created_by="ops"))
    db.commit()
    node, = client.get("/api/dispatch/workers").json()["items"]
    assert node["state"] == "draining"
    assert node["heartbeat_alive"] is True
    assert node["current_task_id"] == "testcase-123"

    row.last_heartbeat_at = now - timedelta(minutes=2)
    db.commit()
    node, = client.get("/api/dispatch/workers").json()["items"]
    assert node["state"] == "draining"
    assert node["heartbeat_alive"] is False
    assert node["current_task_id"] is None and node["current_task"] is None


_WRITE_CALLS = [
    ("POST", "/api/dispatch/workers", {"id": "w-guard", "name": "守卫测试节点"}),
    ("PUT", "/api/dispatch/workers/w-guard", {"state": "draining"}),
    ("PUT", "/api/dispatch/config", {"paused": True}),
    ("POST", "/api/dispatch/workers/w-guard/restart", None),
]


def test_dispatch_writes_and_reads_require_roles_in_enforce_mode(dispatch_db, monkeypatch):
    """enforce 模式下调度读写收口：普通成员写与读均为 403 DENIED（R-PLAT-02/B-60）。"""
    from app.config import settings

    _, client = dispatch_db
    monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")
    for method, path, body in _WRITE_CALLS:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 403, (method, path, resp.text)
        assert resp.json()["code"] == "DENIED"
    for path in ("/api/dispatch/overview", "/api/dispatch/workers", "/api/dispatch/events"):
        resp = client.get(path)
        assert resp.status_code == 403, (path, resp.text)
        assert resp.json()["code"] == "DENIED"


def test_admin_can_write_dispatch_in_enforce_mode(dispatch_db, monkeypatch):
    """Admin 在 enforce 模式下可登记节点、改配置、治理与重启节点。"""
    from app.config import settings

    _, client = dispatch_db
    monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id="ops", role="admin"))
    created = client.post("/api/dispatch/workers", json={"id": "w-admin", "name": "管理员节点"})
    assert created.status_code == 201, created.text
    configured = client.put("/api/dispatch/config", json={"paused": True, "max_running_tasks": 2})
    assert configured.status_code == 200, configured.text
    assert configured.json()["max_running_tasks"] == 2
    updated = client.put("/api/dispatch/workers/w-admin", json={"state": "draining"})
    assert updated.status_code == 200, updated.text
    restarted = client.post("/api/dispatch/workers/w-admin/restart")
    assert restarted.status_code == 200, restarted.text


def test_audit_mode_records_would_deny_but_allows_request(dispatch_db, monkeypatch):
    """audit 模式下普通成员写请求放行并写 role_guard_would_deny（R-AUD-02）。"""
    from app.config import settings

    db, client = dispatch_db
    monkeypatch.setattr(settings, "role_enforcement_mode", "audit")
    resp = client.post("/api/dispatch/workers", json={"id": "w-audit", "name": "审计节点"})
    assert resp.status_code == 201, resp.text
    db.expire_all()
    rows = db.query(AuditLog).filter(AuditLog.action == "role_guard_would_deny").all()
    assert len(rows) == 1
    assert rows[0].target_type == "route"
    assert rows[0].target_id == "/api/dispatch/workers"
    assert rows[0].detail["actor_role"] == "unknown"
    assert rows[0].detail["method"] == "POST"
    assert rows[0].detail["route_template"] == "/api/dispatch/workers"
    assert rows[0].detail["resource_type"] == "route"
    assert rows[0].detail["required_role"] == "admin"
    assert rows[0].detail["mode"] == "audit"
    assert rows[0].detail["ts"]


def test_off_mode_allows_without_audit(dispatch_db, monkeypatch):
    """off 模式保持旧行为且不写 would-deny 审计。"""
    from app.config import settings

    db, client = dispatch_db
    monkeypatch.setattr(settings, "role_enforcement_mode", "off")
    resp = client.post("/api/dispatch/workers", json={"id": "w-off", "name": "关闭模式节点"})
    assert resp.status_code == 201, resp.text
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "role_guard_would_deny").count() == 0


def test_unknown_role_enforcement_mode_fails_closed(dispatch_db, monkeypatch):
    """非法 ROLE_ENFORCEMENT_MODE 按 enforce 处理，不能因配置拼写错误放开权限。"""
    from app.config import settings

    _, client = dispatch_db
    monkeypatch.setattr(settings, "role_enforcement_mode", "bogus")
    resp = client.post("/api/dispatch/workers", json={"id": "w-typo", "name": "错误配置"})
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "DENIED"
