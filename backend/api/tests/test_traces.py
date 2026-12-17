"""历史轨迹查询回归（SQLite 功能验证）。"""

import json
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AgentEvent, Session, User
from app.routers import traces, usage

_NEEDED_MODELS = (User, Session, AgentEvent)


@pytest.fixture
def trace_case():
    """建立最小 SQLite 表集合并写入两个回合的事件。"""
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
        db.add(User(id="member", username="member", password_hash="test"))
        db.add(User(id="other", username="other", password_hash="test"))
        db.add(
            Session(
                id="session-1",
                user_id="member",
                title="轨迹会话",
                visibility="private",
                engine_version="agent_loop_v2",
            )
        )
        envelopes = [
            {
                "seq": 1,
                "ts": 100.0,
                "type": "turn/start",
                "data": {"turn": 1},
                "correlation": {"turn": 1},
            },
            {
                "seq": 2,
                "ts": 101.0,
                "type": "tool/call",
                "data": {"turn": 1, "name": "read", "call_id": "c1"},
                "correlation": {"turn": 1},
            },
            {
                "seq": 3,
                "ts": 102.0,
                "type": "tool/result",
                "data": {"turn": 1, "name": "read", "status": "succeeded", "duration_ms": 120},
                "correlation": {"turn": 1},
            },
            {
                "seq": 4,
                "ts": 103.0,
                "type": "assistant/message",
                "data": {
                    "turn": 1,
                    "turn_stats": {"usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}},
                },
                "correlation": {"turn": 1},
            },
            {
                "seq": 5,
                "ts": 104.0,
                "type": "turn/end",
                "data": {"turn": 1, "reason": "completed"},
                "correlation": {"turn": 1},
            },
            {
                "seq": 6,
                "ts": 200.0,
                "type": "turn/start",
                "data": {"turn": 2},
                "correlation": {"turn": 2},
            },
            {
                "seq": 7,
                "ts": 201.0,
                "type": "runtime/error",
                "data": {"turn": 2, "code": "UPSTREAM"},
                "correlation": {"turn": 2},
            },
        ]
        for envelope in envelopes:
            db.add(
                AgentEvent(
                    session_id="session-1",
                    seq=envelope["seq"],
                    type=envelope["type"],
                    envelope=envelope,
                )
            )

    def current_user():
        with factory() as db:
            return db.get(User, "member")

    def database():
        with factory() as db:
            yield db

    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_db] = database
    client = TestClient(app)
    case = SimpleNamespace(factory=factory, client=client)
    try:
        yield case
    finally:
        app.dependency_overrides = old_overrides


def test_trace_turns_summary_and_detail(trace_case):
    """摘要按回合倒序；详情只包含脱敏元数据。"""
    client = trace_case.client
    turns = client.get("/api/sessions/session-1/trace/turns")
    assert turns.status_code == 200, turns.text
    body = turns.json()
    assert [item["turn"] for item in body] == [2, 1]
    assert client.get("/api/sessions/session-1/trace/turns?limit=1").json() == body[:1]
    first = body[1]
    assert first["status"] == "completed"
    assert first["tool_calls"] == 1
    assert first["event_count"] == 5
    assert first["prompt_tokens"] == 10
    assert first["completion_tokens"] == 5
    assert first["total_tokens"] == 15
    assert body[0]["status"] == "failed"

    detail = client.get("/api/sessions/session-1/trace/turns/1")
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert data["summary"]["turn"] == 1
    assert [event["type"] for event in data["events"]] == [
        "turn/start",
        "tool/call",
        "tool/result",
        "assistant/message",
        "turn/end",
    ]
    tool = next(event for event in data["events"] if event["type"] == "tool/result")
    assert tool["name"] == "read"
    assert tool["status"] == "succeeded"
    assert tool["duration_ms"] == 120
    # 脱敏：不返回消息正文、工具参数或结果字段；token 统计允许出现。
    serialized = str(data)
    assert "content" not in serialized
    assert "arguments" not in serialized


def test_trace_private_session_not_visible(trace_case):
    """他人私有会话统一返回 404。"""
    def other_user():
        with trace_case.factory() as db:
            return db.get(User, "other")

    app.dependency_overrides[get_current_user] = other_user
    try:
        response = trace_case.client.get("/api/sessions/session-1/trace/turns")
        assert response.status_code == 404
    finally:
        def current_user():
            with trace_case.factory() as db:
                return db.get(User, "member")
        app.dependency_overrides[get_current_user] = current_user


def test_trace_turn_validation(trace_case):
    """limit 越界按统一 VALIDATION 返回 400。"""
    response = trace_case.client.get(
        "/api/sessions/session-1/trace/turns", params={"limit": 0}
    )
    assert response.status_code == 400


@pytest.mark.parametrize(("retryable", "count"), [(False, 1), (True, 2)])
@pytest.mark.asyncio
async def test_real_attempts_are_counted_once(trace_case, retryable, count):
    """真实智能体图写出的开始、失败和成功消息，轨迹次数必须等于适配器调用次数。"""
    from tests.test_loop_runtime import (
        Done,
        LlmRequestError,
        LoopSettings,
        ScriptedAdapter,
        TextDelta,
        make_runtime,
    )

    adapter = ScriptedAdapter(
        [LlmRequestError("模拟失败", code="provider", retryable=retryable)],
        [TextDelta("正文仅测试"), Done("stop", {"prompt_tokens": 3, "completion_tokens": 2})],
    )
    runtime = await make_runtime(adapter, settings=LoopSettings(dsh_model_retry_delay_seconds=0))
    try:
        await runtime.start_turn("轨迹统计")
        await runtime.wait()
        events = runtime.log.read()
    finally:
        await runtime.close()
    with trace_case.factory.begin() as db:
        db.add(Session(id="retry", user_id="member", title="测试回合", engine_version="agent_loop_v2"))
        for item in events:
            db.add(AgentEvent(session_id="retry", seq=item["seq"], type=item["type"], envelope=item))

    route = "/api/sessions/retry/trace/turns"
    listing = trace_case.client.get(route)
    assert listing.status_code == 200
    summary, = listing.json()
    detail = trace_case.client.get(f"{route}/{summary['turn']}", params={"limit": 1})
    assert detail.status_code == 200
    assert detail.json()["summary"] == summary
    assert len(detail.json()["events"]) == 1
    assert summary["model_attempts"] == len(adapter.requests) == count
    assert summary["total_tokens"] == (5 if retryable else 0)


@pytest.mark.parametrize(("events", "expected"), [
    ([("attempt_start", "a"), ("attempt", "a"), ("attempt", "a")], 1),
    ([("attempt", "a"), ("attempt_start", "b")], 2),
    ([("attempt_start", None), ("attempt", None), ("attempt_start", None), ("message", None)], 2),
    ([("attempt_start", "a"), ("attempt", None)], 1),
    ([("attempt", None), ("message", None)], 2),
])
def test_trace_partial_or_legacy_attempts(events, expected):
    """旧事件无 ID 时按可证实的次数计数，窗口中只剩开始或结束也要计入。"""
    facts = [{"type": f"assistant/{kind}", "data": {"turn": turn, "attempt_id": value}}
             for turn in (1, 2) for kind, value in events]
    assert [row.model_attempts for row in traces._summaries(facts)] == [expected, expected]


@pytest.mark.parametrize(("values", "expected"), [
    ({"prompt_tokens": 3, "completion_tokens": 2}, (3, 2, 5)),
    ({"input_tokens": 4, "output_tokens": 3}, (4, 3, 7)),
    ({"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 8}, (3, 2, 8)),
    ({"prompt_tokens": -3, "completion_tokens": 2, "total_tokens": True}, (0, 2, 2)),
    ({"prompt_tokens": False, "output_tokens": "3", "total_tokens": 0}, (0, 0, 0)),
    ({}, (0, 0, 0)),
])
def test_trace_and_usage_center_share_token_counts(values, expected):
    """历史及新格式、有效零和异常分项均使用相同的 token 算法。"""
    stats = {"usage": values}
    assert traces._usage(stats) == traces._usage({"turn_stats": stats}) == expected
    assert usage._usage(SimpleNamespace(turn_stats=stats)) == expected


def _assert_projection(db, session_id):
    """直接检查数据库返回的投影行，避免仅在序列化时去掉已送入应用的长正文。"""
    marker = "不应出现在查询结果中" * 300
    records = [
        ("turn/start", {"turn": 99}),
        ("assistant/attempt", {"error": {"code": "UPSTREAM", "message": marker}}),
        ("assistant/attempt_start", {"attempt_id": "second", "history_selection": marker}),
        ("assistant/message", {"attempt_id": "second", "content": marker,
                               "turn_stats": {"usage": {"input_tokens": 3, "output_tokens": 2}}}),
        ("tool/result", {"name": "read", "duration_ms": 18, "result": marker, "status": "succeeded"}),
    ]
    for i, (kind, data) in enumerate(records, start=1):
        envelope = {"type": kind, "seq": i, "ts": float(i), "data": data,
                    "correlation": {"turn": "7", "attempt_id": "first"}}
        db.add(AgentEvent(session_id=session_id, seq=i, type=kind, envelope=envelope))
    db.flush()
    for fields in (traces._SUMMARY_FIELDS, traces._SUMMARY_FIELDS + traces._DETAIL_FIELDS):
        rows = db.execute(traces._metadata_query(db, session_id, fields)).all()
        assert len(rows) == 4
        assert all(marker not in json.dumps(list(row), ensure_ascii=False) for row in rows)
    events = traces._load_events(db, session_id, detail_turn=7)
    assert [item["seq"] for item in events] == [2, 3, 4, 5]
    assert traces._load_events(db, session_id, detail_turn=99) == []
    summary, = traces._summaries(traces._load_events(db, session_id))
    assert summary.turn == 7 and summary.total_tokens == 5 and summary.model_attempts == 2
    assert traces._safe_event(events[0]).error_code == "UPSTREAM"
    tool = traces._safe_event(events[-1])
    assert tool.name == "read" and tool.status == "succeeded" and tool.duration_ms == 18

    # 异常记录仍占窗口，不能从窗口外补入旧回合，也不能让合法记录整页失败。
    for seq, value in enumerate((None, ["旧格式"], 42, {"data": {"turn": "²"}}), start=6):
        db.add(AgentEvent(session_id=session_id, seq=seq, type="turn/start", envelope=value))
    db.flush()
    rows = db.execute(traces._metadata_query(db, session_id, traces._SUMMARY_FIELDS)).all()
    assert [row.seq for row in rows] == [9, 8, 7, 6]
    assert traces._load_events(db, session_id, turn_limit=1) == []


def test_trace_turn_limit_keeps_all_interleaved_events(trace_case, monkeypatch):
    """先截事件窗口再选数字最大的回合。交错的事件不能按到达次序简化成取尾部。"""
    monkeypatch.setattr(traces, "MAX_EVENTS", 6)
    with trace_case.factory.begin() as db:
        db.add(Session(id="mixed", user_id="member", title="交错回合", engine_version="agent_loop_v2"))
        facts = [
            ("turn/start", {"turn": 99}),
            ("turn/start", {"turn": "010"}),
            ("assistant/message", {"turn": 9, "usage": {"total_tokens": 30}}),
            ("assistant/message", {"turn": None, "usage": {"total_tokens": 7}}),
            ("turn/start", {"turn": False}),
            ("turn/end", {"turn": 10, "reason": "completed"}),
            ("turn/end", {"turn": 9, "reason": "failed"}),
        ]
        for seq, (kind, data) in enumerate(facts, start=1):
            envelope = {"data": data, "correlation": {"turn": "10"}, "ts": seq}
            db.add(AgentEvent(session_id="mixed", seq=seq, type=kind, envelope=envelope))
        db.flush()
        first = traces._load_events(db, "mixed", turn_limit=1)
        assert [item["seq"] for item in first] == [2, 4, 6]
        assert first == traces._load_events(db, "mixed", detail_turn=10)
        summary, = traces._summaries(first)
        assert (summary.turn, summary.status, summary.total_tokens) == (10, "completed", 7)
        assert (summary.started_at, summary.finished_at, summary.event_count) == (2, 6, 3)
        both = traces._summaries(traces._load_events(db, "mixed", turn_limit=2))
        assert [item.turn for item in both] == [10, 9]
        assert both[0] == summary


def test_trace_projection_keeps_latest_window_and_order(trace_case, monkeypatch):
    """SQLite 的事件窗口、嵌套错误码、关联回合与用量投影保持兼容。"""
    monkeypatch.setattr(traces, "MAX_EVENTS", 4)
    with trace_case.factory.begin() as db:
        db.add(Session(id="window", user_id="member", title="测试窗口", engine_version="agent_loop_v2"))
        _assert_projection(db, "window")


def test_trace_jsonb_projection_postgres(monkeypatch):
    """只在已迁移隔离库执行真实 JSONB 查询，用户、会话和事件随测试事务整体回滚。"""
    url = os.getenv("LOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 LOOP_TEST_DATABASE_URL 指向已迁移的测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("轨迹查询只允许连接名称以 test_ 开头的 PostgreSQL 测试库")
    monkeypatch.setattr(traces, "MAX_EVENTS", 4)
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with sessionmaker(engine)() as db:
            key = uuid4().hex
            db.add(User(id=key, username=key, password_hash="fixture"))
            db.flush()
            db.add(Session(id=key, user_id=key, title="测试窗口", engine_version="agent_loop_v2"))
            db.flush()
            _assert_projection(db, key)
    finally:
        engine.dispose()
