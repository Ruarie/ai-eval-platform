"""用例集删除回归：软删标记、列表/详情隐藏、审计留痕、行数据保留。

删用例集是这轮 UI 回归里唯一的功能缺口——只能建不能删。实现选择软删除：
即使已入库，版本快照与评审记录也要能追溯，因此不物理删除行。
"""

from __future__ import annotations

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import AuditLog, CaseItem, CaseReviewRequest, CaseSet, Notification, Task, User

_NEEDED_MODELS = (User, CaseSet, CaseItem, CaseReviewRequest, Notification, AuditLog, Task)


@pytest.fixture
def case_set_case():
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
                id="u-1",
                username="admin",
                display_name="管理员",
                password_hash="x",
                role="admin",
                disabled=False,
            )
        )
        db.add(
            CaseSet(
                id="set-1",
                name="草稿用例集",
                status="generated",
                generated_count=1,
                created_by="u-1",
                created_at=datetime.now(UTC),
            )
        )
        db.add(
            CaseSet(
                id="set-2",
                name="已入库用例集",
                status="confirmed",
                generated_count=1,
                confirmed_count=1,
                created_by="u-1",
                created_at=datetime.now(UTC),
            )
        )
        db.add(
            CaseItem(
                id="item-1",
                case_set_id="set-1",
                strategy="positive",
                priority="P1",
                name="登录成功",
                steps="1. 输入正确账号密码",
                expected="进入工作台",
            )
        )

    def current_user():
        with factory() as db:
            return db.get(User, "u-1")

    def database():
        with factory() as db:
            yield db

    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_db] = database
    client = TestClient(app)
    try:
        yield SimpleNamespace(client=client, factory=factory)
    finally:
        app.dependency_overrides = old_overrides


def test_delete_hides_from_list_and_detail(case_set_case):
    resp = case_set_case.client.delete("/api/case-sets/set-1")
    assert resp.status_code == 204, resp.text

    assert case_set_case.client.get("/api/case-sets/set-1").status_code == 404
    listed = case_set_case.client.get("/api/case-sets").json()
    assert [row["id"] for row in listed["items"]] == ["set-2"]


def test_case_detail_returns_safe_generation_scope_for_its_task(case_set_case):
    """只投影本集合任务的批次事实，过滤来源正文和其他私有字段。"""
    with case_set_case.factory.begin() as db:
        db.add(Task(id="task-1", kind="testcase", status="awaiting_case_confirm", created_by="u-1", result={
            "case_set_id": "set-1",
            "generation_scope": {"source_truncated": True, "source_text": "敏感原文", "batches": [
                {"status": "completed", "candidate_count": 3, "title": "敏感标题"},
                {"status": "failed", "candidate_count": 0},
            ]},
        }))
        db.get(CaseSet, "set-1").task_id = "task-1"
    detail = case_set_case.client.get("/api/case-sets/set-1")
    assert detail.status_code == 200
    assert detail.json()["agent_generation_scope"] == {"source_truncated": True, "batches": [
        {"status": "completed", "candidate_count": 3}, {"status": "failed", "candidate_count": 0},
    ]}
    assert "敏感" not in detail.text


def test_case_detail_keeps_legacy_and_invalid_generation_scope_unknown(case_set_case):
    """历史、跨集合、错误类型或坏状态不能伪装成完整范围。"""
    client = case_set_case.client
    assert client.get("/api/case-sets/set-1").json()["agent_generation_scope"] is None
    with case_set_case.factory.begin() as db:
        db.add(Task(id="task-1", kind="testcase", status="awaiting_case_confirm", created_by="u-1", result={
            "case_set_id": "set-2", "generation_scope": {"source_truncated": False, "batches": [
                {"status": "completed", "candidate_count": 1},
            ]},
        }))
        db.get(CaseSet, "set-1").task_id = "task-1"
    assert client.get("/api/case-sets/set-1").json()["agent_generation_scope"] is None
    with case_set_case.factory.begin() as db:
        task = db.get(Task, "task-1")
        task.result = {"case_set_id": "set-1", "generation_scope": {"source_truncated": False, "batches": [
            {"status": "invented", "candidate_count": True},
        ]}}
    assert client.get("/api/case-sets/set-1").json()["agent_generation_scope"] is None
    with case_set_case.factory.begin() as db:
        db.get(Task, "task-1").result = {"case_set_id": "set-1", "generation_scope": {"source_truncated": False,
            "batches": [{"status": {"invalid": "completed"}, "candidate_count": 1}]}}
    assert client.get("/api/case-sets/set-1").json()["agent_generation_scope"] is None


def test_delete_keeps_rows_and_writes_audit(case_set_case):
    assert case_set_case.client.delete("/api/case-sets/set-1").status_code == 204

    with case_set_case.factory() as db:
        case_set = db.get(CaseSet, "set-1")
        assert case_set is not None and case_set.deleted_at is not None
        # 行数据保留：审计回溯要能看到当时的内容。
        assert db.get(CaseItem, "item-1") is not None
        audit = db.query(AuditLog).filter(AuditLog.action == "case_set_delete").one()
        assert audit.target_id == "set-1"
        assert audit.detail["name"] == "草稿用例集"


def test_delete_is_idempotent_for_confirmed_set(case_set_case):
    """已入库同样可删（软删），且第二次删除返回 404 而不是 500。"""
    assert case_set_case.client.delete("/api/case-sets/set-2").status_code == 204
    assert case_set_case.client.delete("/api/case-sets/set-2").status_code == 404
    with case_set_case.factory() as db:
        assert db.get(CaseSet, "set-2").deleted_at is not None


def test_deleting_pending_draft_cancels_its_waiting_task(case_set_case):
    """删除待确认草稿时同步取消关联任务，会话不必等 72h 超时就能再次发起生成。"""
    with case_set_case.factory.begin() as db:
        db.add(Task(id="task-1", kind="testcase", status="awaiting_case_confirm",
                    created_by="u-1", session_id="s-1", config={}, progress={}, result={}))
        db.add(CaseSet(id="set-3", name="任务草稿", status="generated", task_id="task-1",
                       created_by="u-1", created_at=datetime.now(UTC)))
    assert case_set_case.client.delete("/api/case-sets/set-3").status_code == 204
    with case_set_case.factory() as db:
        task = db.get(Task, "task-1")
        assert task.status == "cancelled" and task.finished_at is not None
        assert db.get(CaseSet, "set-3").status == "cancelled"
        audit = db.query(AuditLog).filter(AuditLog.target_id == "set-3").one()
        assert audit.detail["cancelled_task_id"] == "task-1"


def test_deleting_confirmed_set_leaves_task_untouched(case_set_case):
    """已入库用例集的任务已是终态，删除只打标记，不改任务。"""
    with case_set_case.factory.begin() as db:
        db.add(Task(id="task-2", kind="testcase", status="succeeded",
                    created_by="u-1", config={}, progress={}, result={}))
        db.get(CaseSet, "set-2").task_id = "task-2"
    assert case_set_case.client.delete("/api/case-sets/set-2").status_code == 204
    with case_set_case.factory() as db:
        assert db.get(Task, "task-2").status == "succeeded"
        assert db.get(CaseSet, "set-2").status == "confirmed"
