"""用例评审与版本历史路由回归（SQLite 功能验证）。

SQLite 只验证路由、ORM 映射与事务流程，不覆盖 PostgreSQL 行锁与并发语义。
"""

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
    User,
    CaseSet,
    CaseItem,
    CaseReviewRequest,
    CaseReviewComment,
    CaseReviewRun,
    CaseSetVersion,
    Notification,
    AuditLog,
)


@pytest.fixture
def review_case():
    """建立最小 SQLite 表集合并注入登录用户与数据库会话。"""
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
        db.add(User(id="member", username="member", password_hash="test"))
        db.add(
            CaseSet(
                id="set-1",
                name="登录用例集",
                status="generated",
                generated_count=2,
                confirmed_count=0,
                revision=0,
                created_by="member",
            )
        )
        db.add_all(
            [
                CaseItem(
                    id="case-1",
                    case_set_id="set-1",
                    strategy="正向",
                    priority="HX",
                    module="登录",
                    name="手机号登录成功",
                    expected="进入首页",
                    sort_order=0,
                ),
                CaseItem(
                    id="case-2",
                    case_set_id="set-1",
                    strategy="反向",
                    priority="YC",
                    module="登录",
                    name="手机号为空提示",
                    expected="提示请输入手机号",
                    sort_order=1,
                ),
            ]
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


def test_review_request_comment_and_approve(review_case):
    """发起评审 → 评论 → 通过；通过后自动生成版本快照。"""
    client = review_case.client
    initial = client.get("/api/case-sets/set-1/review")
    assert initial.status_code == 200
    assert initial.json()["review_state"] == "draft"
    assert initial.json()["active_request"] is None

    created = client.post(
        "/api/case-sets/set-1/review-requests",
        json={"assignee_id": "member", "note": "请检查边界", "due_at": "2026-11-12T10:00:00Z", "expected_revision": 0},
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["review_state"] == "reviewing"
    assert body["active_request"]["status"] == "pending"
    request_id = body["active_request"]["id"]

    duplicate = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    assert duplicate.status_code == 409

    comment = client.post(
        "/api/case-sets/set-1/comments",
        json={"body": "第二条用例预期不明确", "case_item_id": "case-2"},
    )
    assert comment.status_code == 200, comment.text
    assert len(comment.json()["comments"]) == 1
    assert comment.json()["comments"][0]["case_item_id"] == "case-2"

    approved = client.post(
        f"/api/case-sets/set-1/review-requests/{request_id}/decision",
        json={"decision": "approved", "note": "可以入库", "expected_revision": 0},
    )
    assert approved.status_code == 200, approved.text
    data = approved.json()
    assert data["review_state"] == "approved"
    assert data["active_request"] is None
    assert data["latest_request"]["status"] == "approved"
    assert data["versions"][0]["reason"] == "review_approved"
    assert data["versions"][0]["case_count"] == 2


def test_changes_requested_requires_note(review_case):
    """要求修改必须填写原因；填写后状态变为 changes_requested。"""
    client = review_case.client
    created = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    request_id = created.json()["active_request"]["id"]

    missing = client.post(
        f"/api/case-sets/set-1/review-requests/{request_id}/decision",
        json={"decision": "changes_requested", "note": "", "expected_revision": 0},
    )
    assert missing.status_code == 400

    changed = client.post(
        f"/api/case-sets/set-1/review-requests/{request_id}/decision",
        json={"decision": "changes_requested", "note": "补充异常路径", "expected_revision": 0},
    )
    assert changed.status_code == 200
    assert changed.json()["review_state"] == "changes_requested"


def test_version_create_diff_and_restore(review_case):
    """手动存版、字段级 diff 与回滚为新草稿。"""
    client = review_case.client

    first = client.post("/api/case-sets/set-1/versions", json={"reason": "评审前"})
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1

    # 修改一条用例后再存版，第二版应能对比出字段变化。
    with review_case.factory.begin() as db:
        item = db.get(CaseItem, "case-1")
        item.priority = "FHX"
        item.expected = "进入工作台"

    second = client.post("/api/case-sets/set-1/versions", json={"reason": "评审后"})
    assert second.status_code == 200
    assert second.json()["version"] == 2

    diff = client.get("/api/case-sets/set-1/versions/2/diff")
    assert diff.status_code == 200, diff.text
    payload = diff.json()
    assert payload["base_version"] == 1
    assert payload["changed_count"] == 1
    fields = {entry["field"] for entry in payload["changed"][0]["fields"]}
    assert fields == {"priority", "expected"}

    restored = client.post("/api/case-sets/set-1/versions/1/restore")
    assert restored.status_code == 200, restored.text
    new_id = restored.json()["case_set_id"]
    assert new_id != "set-1"

    detail = client.get(f"/api/case-sets/{new_id}")
    assert detail.status_code == 200
    assert len(detail.json()["cases"]) == 2
    assert detail.json()["cases"][0]["priority"] == "HX"


def test_confirmed_set_is_read_only_for_review(review_case):
    """已确认用例集不再接受新的评审请求，但历史仍可查看。"""
    with review_case.factory.begin() as db:
        db.get(CaseSet, "set-1").status = "confirmed"

    created = review_case.client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    assert created.status_code == 400

    version = review_case.client.post("/api/case-sets/set-1/versions", json={"reason": "确认后"})
    assert version.status_code == 400

    workspace = review_case.client.get("/api/case-sets/set-1/review")
    assert workspace.status_code == 200
    assert workspace.json()["case_set_id"] == "set-1"


def test_decision_rejects_revision_changed_after_reviewer_read(review_case):
    """其他成员改稿后，旧页面不能为未读过的新正文生成通过快照。"""
    client = review_case.client
    created = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    assert created.status_code == 200, created.text
    request_id = created.json()["active_request"]["id"]

    with review_case.factory.begin() as db:
        db.get(CaseItem, "case-1").name = "首次登录后完成引导"
        db.get(CaseSet, "set-1").revision = 1

    decision = client.post(
        f"/api/case-sets/set-1/review-requests/{request_id}/decision",
        json={"decision": "approved", "expected_revision": 0},
    )
    assert decision.status_code == 409, decision.text
    with review_case.factory() as db:
        assert db.query(CaseSetVersion).count() == 0
        assert db.get(CaseReviewRequest, request_id).status == "pending"


def test_review_writes_require_the_revision_the_user_read(review_case):
    """旧客户端不传已读修订时拒绝发起和决策，避免回退到不安全的默认值。"""
    client = review_case.client
    assert client.post("/api/case-sets/set-1/review-requests", json={}).status_code == 400
    created = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    request_id = created.json()["active_request"]["id"]
    assert created.json()["active_request"]["revision"] == 0
    response = client.post(
        f"/api/case-sets/set-1/review-requests/{request_id}/decision", json={"decision": "approved"}
    )
    assert response.status_code == 400
    with review_case.factory() as db:
        assert db.query(CaseSetVersion).count() == 0


def test_request_diff_shows_changed_rows_and_column_definitions(review_case):
    """并发改稿后可以比较发起时的快照及实际当前正文。"""
    client = review_case.client
    created = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    request_id = created.json()["active_request"]["id"]
    with review_case.factory.begin() as db:
        db.get(CaseItem, "case-1").name = "新标题"
        case_set = db.get(CaseSet, "set-1")
        case_set.column_schema = [{"key": "region", "name": "区域"}]
        case_set.revision = 1
    response = client.get(f"/api/case-sets/set-1/review-requests/{request_id}/diff")
    assert response.status_code == 200
    diff = response.json()
    assert (diff["base_revision"], diff["current_revision"], diff["changed_count"]) == (0, 1, 1)
    assert diff["changed"][0]["fields"][0]["before"] == "手机号登录成功"
    assert diff["changed"][0]["fields"][0]["after"] == "新标题"
    assert diff["column_schema_before"] == []
    assert diff["column_schema_after"][0]["name"] == "区域"


def test_repeated_request_cannot_clear_objection_without_content_change(review_case):
    """相同正文再次发起和通过不能抹掉之前的明确修改意见。"""
    client = review_case.client
    first = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    first_id = first.json()["active_request"]["id"]
    changed = client.post(f"/api/case-sets/set-1/review-requests/{first_id}/decision", json={
        "decision": "changes_requested", "note": "补充异常路径", "expected_revision": 0,
    })
    assert changed.status_code == 200
    second = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    assert second.status_code == 200
    assert second.json()["review_state"] == "changes_requested"
    assert second.json()["outstanding_requests"][0]["id"] == first_id
    second_id = second.json()["active_request"]["id"]
    result = client.post(f"/api/case-sets/set-1/review-requests/{second_id}/decision", json={
        "decision": "approved", "expected_revision": 0,
    })
    assert result.status_code == 400
    with review_case.factory() as db:
        assert db.get(CaseReviewRequest, first_id).resolved_at is None
        assert db.query(CaseSetVersion).count() == 0


def test_new_content_approval_resolves_objection_with_audit(review_case):
    """明确修改正文后重新评审，才可用新结论解决旧意见。"""
    client = review_case.client
    first = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    first_id = first.json()["active_request"]["id"]
    assert client.post(f"/api/case-sets/set-1/review-requests/{first_id}/decision", json={
        "decision": "changes_requested", "note": "补充分支", "expected_revision": 0,
    }).status_code == 200
    with review_case.factory.begin() as db:
        db.get(CaseItem, "case-1").expected = "首次登录完成引导"
        db.get(CaseSet, "set-1").revision = 1
    second = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 1})
    second_id = second.json()["active_request"]["id"]
    result = client.post(f"/api/case-sets/set-1/review-requests/{second_id}/decision", json={
        "decision": "approved", "expected_revision": 1,
    })
    assert result.status_code == 200, result.text
    assert result.json()["outstanding_requests"] == []
    with review_case.factory() as db:
        objection = db.get(CaseReviewRequest, first_id)
        assert objection.resolved_at is not None and objection.resolution_request_id == second_id
        audit = db.query(AuditLog).filter(AuditLog.action == "case_review_decision").all()
        assert audit[-1].detail["resolved_requests"] == [first_id]


def test_withdrawing_objection_requires_reason_and_preserves_decision(review_case):
    """撤回须留理由和审计，原来的要求修改结论不被覆盖。"""
    client = review_case.client
    first = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    request_id = first.json()["active_request"]["id"]
    assert client.post(f"/api/case-sets/set-1/review-requests/{request_id}/decision", json={
        "decision": "changes_requested", "note": "补充分支", "expected_revision": 0,
    }).status_code == 200
    url = f"/api/case-sets/set-1/review-requests/{request_id}/withdraw"
    assert client.post(url, json={"reason": "  ", "expected_revision": 0}).status_code == 400
    response = client.post(url, json={"reason": "需求已澄清", "expected_revision": 0})
    assert response.status_code == 200, response.text
    assert response.json()["review_state"] == "draft"
    with review_case.factory() as db:
        review = db.get(CaseReviewRequest, request_id)
        assert (review.status, review.decision_note, review.resolution_note) == (
            "changes_requested", "补充分支", "需求已澄清",
        )
        assert db.query(AuditLog).filter(AuditLog.action == "case_review_withdraw").one().detail["reason"] == "需求已澄清"


def test_incrementing_revision_without_changed_content_does_not_resolve_objection(review_case):
    """空保存不能伪装为修改正文并清除要求修改。"""
    client = review_case.client
    first = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    first_id = first.json()["active_request"]["id"]
    assert client.post(f"/api/case-sets/set-1/review-requests/{first_id}/decision", json={
        "decision": "changes_requested", "note": "补充异常路径", "expected_revision": 0,
    }).status_code == 200
    with review_case.factory.begin() as db:
        db.get(CaseSet, "set-1").revision = 1
    second = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 1})
    second_id = second.json()["active_request"]["id"]
    result = client.post(f"/api/case-sets/set-1/review-requests/{second_id}/decision", json={
        "decision": "approved", "expected_revision": 1,
    })
    assert result.status_code == 400
    with review_case.factory() as db:
        assert db.get(CaseReviewRequest, first_id).resolved_at is None


def test_reordering_cases_does_not_resolve_objection(review_case):
    """只调整用例顺序不是正文修改，不能解除要求修改阻断。"""
    client = review_case.client
    first = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    first_id = first.json()["active_request"]["id"]
    assert client.post(f"/api/case-sets/set-1/review-requests/{first_id}/decision", json={
        "decision": "changes_requested", "note": "补充异常路径", "expected_revision": 0,
    }).status_code == 200
    with review_case.factory.begin() as db:
        # 交换两条用例顺序并递增 revision，业务字段保持不变。
        db.get(CaseItem, "case-1").sort_order = 1
        db.get(CaseItem, "case-2").sort_order = 0
        db.get(CaseSet, "set-1").revision = 1
    second = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 1})
    second_id = second.json()["active_request"]["id"]
    result = client.post(f"/api/case-sets/set-1/review-requests/{second_id}/decision", json={
        "decision": "approved", "expected_revision": 1,
    })
    assert result.status_code == 400
    with review_case.factory() as db:
        assert db.get(CaseReviewRequest, first_id).resolved_at is None
        assert db.query(CaseSetVersion).count() == 0


def test_legacy_approval_without_revision_is_only_historical(review_case):
    """旧记录无法证明当前正文通过评审，也不能生成虚构差异。"""
    with review_case.factory.begin() as db:
        db.get(CaseSet, "set-1").review_state = "approved"
        db.add(CaseReviewRequest(id="legacy", case_set_id="set-1", status="approved", created_by="member"))
    workspace = review_case.client.get("/api/case-sets/set-1/review").json()
    assert workspace["review_state"] == "draft"
    assert workspace["latest_request"]["status"] == "approved"
    assert workspace["latest_request"]["revision"] is None
    diff = review_case.client.get("/api/case-sets/set-1/review-requests/legacy/diff").json()
    assert diff == {"available": False, "base_revision": None, "current_revision": 0}


def test_legacy_objection_requires_explicit_withdrawal(review_case):
    """无法证明历史反对意见对应修订时，新通过不能自动替它作结。"""
    with review_case.factory.begin() as db:
        db.get(CaseSet, "set-1").review_state = "changes_requested"
        db.add(CaseReviewRequest(id="legacy-objection", case_set_id="set-1", status="changes_requested",
                                 decision_note="历史意见", created_by="member"))
    client = review_case.client
    created = client.post("/api/case-sets/set-1/review-requests", json={"expected_revision": 0})
    request_id = created.json()["active_request"]["id"]
    result = client.post(f"/api/case-sets/set-1/review-requests/{request_id}/decision", json={
        "decision": "approved", "expected_revision": 0,
    })
    assert result.status_code == 400
    withdrawn = client.post("/api/case-sets/set-1/review-requests/legacy-objection/withdraw", json={
        "reason": "经核对已不适用", "expected_revision": 0,
    })
    assert withdrawn.status_code == 200 and withdrawn.json()["review_state"] == "reviewing"
    approved = client.post(f"/api/case-sets/set-1/review-requests/{request_id}/decision", json={
        "decision": "approved", "expected_revision": 0,
    })
    assert approved.status_code == 200
