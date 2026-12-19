"""Token 用量中心聚合回归（SQLite 功能验证）。"""

from datetime import UTC, datetime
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
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AgentEvent, Message, ProtocolProfile, User
from app.models import Session as AgentSession

_NEEDED_MODELS = (User, AgentSession, Message, AgentEvent, ProtocolProfile)


@pytest.fixture
def usage_case():
    """建立最小 SQLite 表集合与两条会话的用量消息。"""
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

    now = datetime.now(UTC)
    with factory.begin() as db:
        db.add_all(
            [
                User(id="member", username="member", password_hash="test"),
                User(id="other", username="other", password_hash="test"),
                User(id="boss", username="boss", password_hash="test", role="owner"),
                User(id="admin", username="admin", password_hash="test", role="admin"),
            ]
        )
        db.add_all(
            [
                AgentSession(
                    id="session-1",
                    user_id="member",
                    title="登录会话",
                    visibility="private",
                    engine_version="agent_loop_v2",
                ),
                AgentSession(
                    id="session-2",
                    user_id="other",
                    title="支付会话",
                    visibility="private",
                    engine_version="agent_loop_v2",
                ),
            ]
        )
        db.add_all(
            [
                Message(
                    id="msg-1",
                    session_id="session-1",
                    role="assistant",
                    content="好的",
                    source_id="source-1",
                    profile_id="profile-a",
                    model_name="model-a",
                    turn_stats={"usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}},
                    created_at=now,
                ),
                Message(
                    id="msg-2",
                    session_id="session-1",
                    role="assistant",
                    content="继续",
                    source_id="source-2",
                    profile_id="profile-a",
                    model_name="model-a",
                    turn_stats={"usage": {"prompt_tokens": 50, "completion_tokens": 10}},
                    created_at=now,
                ),
                Message(
                    id="msg-3",
                    session_id="session-2",
                    role="assistant",
                    content="支付完成",
                    source_id="source-3",
                    profile_id="profile-b",
                    model_name="model-b",
                    turn_stats={"usage": {"input_tokens": 80, "output_tokens": 20}},
                    created_at=now,
                ),
                Message(
                    id="msg-user",
                    session_id="session-1",
                    role="user",
                    content="问题",
                    source_id="source-u",
                    created_at=now,
                ),
            ]
        )

    current = {"id": "member"}

    def current_user():
        with factory() as db:
            return db.get(User, current["id"])

    def database():
        with factory() as db:
            yield db

    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_db] = database
    client = TestClient(app)
    def as_user(user_id: str):
        current["id"] = user_id

    case = SimpleNamespace(factory=factory, client=client, engine=engine, as_user=as_user)
    try:
        yield case
    finally:
        app.dependency_overrides = old_overrides


def test_usage_summary_member_scope_is_self(usage_case):
    """成员仅聚合本人创建的会话，且不返回成员维度。"""
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["scope"] == "self"
    assert data["calls"] == 2
    assert data["sessions"] == 1
    assert data["users"] == 1
    assert data["prompt_tokens"] == 150
    assert data["completion_tokens"] == 30
    assert data["total_tokens"] == 180
    assert len(data["series"]) == 30
    assert data["series"][-1]["total_tokens"] == 180
    models = {item["model_name"]: item for item in data["by_model"]}
    assert models["model-a"]["calls"] == 2
    assert models["model-a"]["sessions"] == 1
    assert models["model-a"]["total_tokens"] == 180
    assert data["by_user"] == []
    assert [item["session_id"] for item in data["recent"]] == ["session-1"]
    assert all("content" not in item for item in data["recent"])
    assert data["truncated"] is False
    assert data["scanned_messages"] == 2
    assert data["sample_limit"] == 5000


def test_usage_summary_estimates_cost_only_for_matched_endpoint(usage_case, monkeypatch):
    """仅在 models.dev 同端点命中时估算参考费用；未配置/未命中模型保持未知。"""
    from app.model_catalog import _build_snapshot
    from app.routers import usage as usage_router

    with usage_case.factory.begin() as db:
        db.add(
            ProtocolProfile(
                id="profile-a",
                name="profile-a",
                protocol="openai_chat",
                base_url="https://api.example.com/v1",
                model="model-a",
                usages=["agent"],
            )
        )
    snapshot = _build_snapshot(
        {
            "demo": {
                "api": "https://api.example.com/v1",
                "models": {
                    "model-a": {
                        "name": "Model A",
                        "cost": {"input": 2.0, "output": 4.0},
                    }
                },
            }
        }
    )
    monkeypatch.setattr(usage_router, "get_cached_catalog", lambda: snapshot)
    usage_case.as_user("admin")
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["pricing_source"] == "models.dev"
    assert data["estimated_cost_usd"] == pytest.approx(0.00042)
    assert data["priced_tokens"] == 180
    assert data["unpriced_tokens"] == 100
    models = {item["model_name"]: item for item in data["by_model"]}
    assert models["model-a"]["estimated_cost_usd"] == pytest.approx(0.00042)
    # profile-b 在数据库中没有协议档端点，不能冒用 model-a 的价格。
    assert models["model-b"]["estimated_cost_usd"] is None


def test_usage_pricing_sync_endpoint_returns_catalog_summary(usage_case, monkeypatch):
    from app.model_catalog import _build_snapshot
    from app.routers import usage as usage_router

    snapshot = _build_snapshot(
        {"demo": {"api": "https://api.example.com/v1", "models": {"m": {"cost": {"input": 1, "output": 2}}}}}
    )
    monkeypatch.setattr(usage_router, "sync_catalog", lambda force=True: snapshot)
    response = usage_case.client.post("/api/usage/pricing/sync")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ok"] is True and data["provider_count"] == 1 and data["model_count"] == 1


def test_usage_summary_owner_team_scope(usage_case):
    """Owner 聚合团队活跃账号与成员维度，但 recent 仍不展示他人私有会话标题。"""
    usage_case.as_user("boss")
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["scope"] == "team"
    assert data["calls"] == 3
    assert data["sessions"] == 2
    assert data["users"] == 2
    assert data["total_tokens"] == 280
    users = {item["username"]: item for item in data["by_user"]}
    assert users["member"]["total_tokens"] == 180
    assert users["other"]["total_tokens"] == 100
    assert data["recent"] == []


def test_usage_summary_admin_scope_hides_private_titles(usage_case):
    """Admin 可聚合全部账号，但 recent 不获得他人私有会话标题例外。"""
    usage_case.as_user("admin")
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["scope"] == "all"
    assert data["calls"] == 3
    assert data["total_tokens"] == 280
    assert len(data["by_user"]) == 2
    assert data["recent"] == []


def test_usage_recent_follows_visibility_and_soft_delete(usage_case):
    """最近记录不泄露他人私有/已删除会话；团队会话仍可见。"""
    usage_case.as_user("boss")
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200
    assert {item["session_id"] for item in response.json()["recent"]} == set()

    with usage_case.factory.begin() as db:
        db.get(AgentSession, "session-2").visibility = "team"
    visible = usage_case.client.get("/api/usage/summary", params={"days": 30}).json()
    assert {item["session_id"] for item in visible["recent"]} == {"session-2"}

    with usage_case.factory.begin() as db:
        db.get(AgentSession, "session-2").deleted_at = datetime.now(UTC)
    deleted = usage_case.client.get("/api/usage/summary", params={"days": 30}).json()
    assert deleted["recent"] == []


def test_usage_summary_marks_truncated_sample(usage_case, monkeypatch):
    """超过扫描上限时必须回传 truncated/scanned_messages，页面据此提示非全量。"""
    from app.routers import usage as usage_router

    monkeypatch.setattr(usage_router, "MAX_MESSAGES", 1)
    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["truncated"] is True
    assert data["scanned_messages"] == 1
    assert data["sample_limit"] == 1
    # 只统计本人最近一条（created_at 相同，按 SQLite 返回顺序取一条），总量应小于本人全量 180
    assert data["total_tokens"] < 180


def test_usage_summary_skips_message_body(usage_case):
    """用量聚合不得把消息正文和附件读进内存。"""
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(usage_case.engine, "before_cursor_execute", capture)
    try:
        response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    finally:
        event.remove(usage_case.engine, "before_cursor_execute", capture)

    assert response.status_code == 200, response.text
    selects = [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "messages" in statement
    ]
    assert selects, "未捕获到用量消息查询"
    assert all(".content" not in statement and ".attachments" not in statement for statement in selects), selects


def test_usage_summary_reads_loop_events_without_double_count(usage_case):
    """当前 Agent 回合的 usage 在事实里；已投影到 turn_stats 的同一条不能再算一次。"""
    now = datetime.now(UTC)
    with usage_case.factory.begin() as db:
        db.add_all(
            [
                AgentEvent(
                    id="evt-new",
                    session_id="session-1",
                    seq=1,
                    type="assistant/message",
                    envelope={
                        "event_id": "evt-loop-new",
                        "data": {
                            "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50},
                            "message": {"source": {"model": "loop-model"}},
                        },
                    },
                    created_at=now,
                ),
                AgentEvent(
                    id="evt-old",
                    session_id="session-1",
                    seq=2,
                    type="assistant/message",
                    envelope={
                        "event_id": "source-1",
                        "data": {
                            "usage": {"prompt_tokens": 999, "completion_tokens": 999, "total_tokens": 1998},
                        },
                    },
                    created_at=now,
                ),
            ]
        )

    response = usage_case.client.get("/api/usage/summary", params={"days": 30})
    assert response.status_code == 200, response.text
    data = response.json()
    # 本人原有 180，加上尚未投影的 50；source-1 已在消息 turn_stats 里，不再加 1998。
    assert data["total_tokens"] == 230
    assert data["calls"] == 3
    models = {item["model_name"]: item for item in data["by_model"]}
    assert models["loop-model"]["total_tokens"] == 50


def test_usage_summary_days_validation(usage_case):
    """days 越界按统一 VALIDATION 返回 400。"""
    assert usage_case.client.get("/api/usage/summary", params={"days": 0}).status_code == 400
    assert usage_case.client.get("/api/usage/summary", params={"days": 366}).status_code == 400
