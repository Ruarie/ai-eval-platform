"""外部试点反馈：本人隔离、幂等更新、输入边界与管理员聚合。"""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AuditLog, CaseSet, PilotFeedback, User

_NEEDED_MODELS = (User, CaseSet, PilotFeedback, AuditLog)


@pytest.fixture
def pilot_case():
    """建立最小 SQLite 表和可切换登录身份，不访问真实数据库。"""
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
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, expire_on_commit=False)
    state = {"user_id": "member"}
    with factory.begin() as db:
        db.add_all(
            [
                User(id="member", username="成员甲", password_hash="test", role="member"),
                User(id="other", username="成员乙", password_hash="test", role="member"),
                User(id="admin", username="管理员", password_hash="test", role="admin"),
                CaseSet(id="set-live", name="活动试点集合", created_by="member"),
                CaseSet(
                    id="set-deleted",
                    name="已删除试点集合",
                    created_by="member",
                    deleted_at=datetime.now(UTC),
                ),
            ]
        )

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
    case = SimpleNamespace(factory=factory, client=client, state=state)
    try:
        yield case
    finally:
        app.dependency_overrides = old_overrides


def _payload(**overrides):
    """返回合法基准请求，单个用例只覆盖需要验证的字段。"""
    return {
        "overall_rating": 4,
        "completed_without_help": True,
        "minutes_spent": 18,
        "most_valuable": "review",
        "would_recommend": True,
        "pain_point": "  希望减少改写步骤  ",
        "allow_follow_up": True,
        "case_set_id": "set-live",
        **overrides,
    }


def test_member_feedback_is_single_row_and_audit_excludes_free_text(pilot_case):
    """同成员复提更新原行；审计只保留结构化事实，不复制痛点正文。"""
    assert pilot_case.client.get("/api/pilot/feedback/mine").json() is None

    first = pilot_case.client.post("/api/pilot/feedback", json=_payload())
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["username"] == "成员甲"
    assert first_body["pain_point"] == "希望减少改写步骤"
    assert first_body["case_set_id"] == "set-live"

    second = pilot_case.client.post(
        "/api/pilot/feedback",
        json=_payload(overall_rating=5, most_valuable="generation", pain_point="第二次反馈"),
    )
    assert second.status_code == 200
    assert second.json()["id"] == first_body["id"]
    assert second.json()["overall_rating"] == 5
    assert pilot_case.client.get("/api/pilot/feedback/mine").json()["most_valuable"] == "generation"

    with pilot_case.factory() as db:
        rows = db.query(PilotFeedback).all()
        audits = db.query(AuditLog).filter(AuditLog.action == "pilot_feedback_submit").all()
        assert len(rows) == 1
        assert [audit.detail["created"] for audit in audits] == [True, False]
        assert all("pain_point" not in audit.detail for audit in audits)
        assert all("第二次反馈" not in str(audit.detail) for audit in audits)


def test_feedback_validation_and_unknown_case_are_rejected_without_writes(pilot_case):
    """越界评分、耗时、枚举、超长文本与失效集合均拒绝，数据库不留半成品。"""
    bad_payloads = [
        _payload(overall_rating=0),
        _payload(overall_rating=6),
        _payload(minutes_spent=0),
        _payload(minutes_spent=481),
        _payload(most_valuable="billing"),
        _payload(pain_point="x" * 2001),
    ]
    for payload in bad_payloads:
        response = pilot_case.client.post("/api/pilot/feedback", json=payload)
        assert response.status_code == 400

    assert pilot_case.client.post(
        "/api/pilot/feedback", json=_payload(case_set_id="missing")
    ).status_code == 404
    assert pilot_case.client.post(
        "/api/pilot/feedback", json=_payload(case_set_id="set-deleted")
    ).status_code == 404
    with pilot_case.factory() as db:
        assert db.query(PilotFeedback).count() == 0


def test_feedback_summary_is_admin_only_and_preserves_unknown_denominators(pilot_case):
    """普通成员不可读聚合；管理员空库看到 null，有样本后按真实行计算。"""
    pilot_case.state["user_id"] = "member"
    assert pilot_case.client.get("/api/pilot/feedback/summary").status_code == 403

    pilot_case.state["user_id"] = "admin"
    empty = pilot_case.client.get("/api/pilot/feedback/summary")
    assert empty.status_code == 200
    assert empty.json()["total"] == 0
    assert empty.json()["average_rating"] is None
    assert empty.json()["independent_completion_rate"] is None
    assert empty.json()["recommend_rate"] is None
    assert len(empty.json()["by_valuable"]) == 6
    assert all(item["count"] == 0 for item in empty.json()["by_valuable"])

    pilot_case.state["user_id"] = "member"
    assert pilot_case.client.post(
        "/api/pilot/feedback",
        json=_payload(overall_rating=5, completed_without_help=True, minutes_spent=20),
    ).status_code == 200
    pilot_case.state["user_id"] = "other"
    assert pilot_case.client.post(
        "/api/pilot/feedback",
        json=_payload(
            overall_rating=2,
            completed_without_help=False,
            minutes_spent=50,
            most_valuable="setup",
            would_recommend=False,
            case_set_id=None,
        ),
    ).status_code == 200

    pilot_case.state["user_id"] = "admin"
    summary = pilot_case.client.get("/api/pilot/feedback/summary").json()
    assert summary["total"] == 2
    assert summary["average_rating"] == 3.5
    assert summary["independent_completion_rate"] == 0.5
    assert summary["recommend_rate"] == 0.5
    assert summary["average_minutes"] == 35.0
    assert {item["value"]: item["count"] for item in summary["by_valuable"]}["review"] == 1
    assert {item["value"]: item["count"] for item in summary["by_valuable"]}["setup"] == 1
    assert {item["username"] for item in summary["recent"]} == {"成员甲", "成员乙"}
