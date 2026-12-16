"""评审请求失效/关闭时同步更新原待评审通知的回归（api-data-integrity-10）。"""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from shared.case_review_terminal import close_pending_reviews
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.case_review_service import invalidate_review_for_edit
from app.models import AuditLog, CaseReviewRequest, CaseSet, Notification, User
from app.routers import cases as routes
from app.schemas import CaseSetUpdate, ColumnSchemaItem

_NEEDED_MODELS = (User, CaseSet, CaseReviewRequest, Notification, AuditLog)
_REASON = "用例正文或列定义已变更，原评审请求失效"


@pytest.fixture
def notice_case():
    """建立仅含评审通知链路表的内存 SQLite 会话工厂。"""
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
        db.add_all([
            User(id="owner", username="owner", password_hash="fake"),
            User(id="other", username="other", password_hash="fake"),
            CaseSet(
                id="set-1",
                name="支付用例集",
                status="generated",
                revision=0,
                created_by="owner",
                review_state="reviewing",
                review_assignee_id="other",
            ),
        ])
    try:
        yield factory
    finally:
        engine.dispose()


def _preset_pending(db, *, assignee_id: str | None = "other", with_notice: bool = True):
    """预置待审请求及原待评审通知，返回通知初始已读时间。"""
    db.add(CaseReviewRequest(
        id="req-1",
        case_set_id="set-1",
        status="pending",
        assignee_id=assignee_id,
        note="原说明",
        revision=0,
    ))
    read_at = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    if with_notice and assignee_id:
        db.add(Notification(
            user_id=assignee_id,
            type="review_requested",
            title="有一份用例集待评审",
            body="旧提醒",
            link="/cases?set_id=set-1",
            dedupe_key="review:req-1:requested",
            read_at=read_at,
        ))
    db.commit()
    return read_at


def test_edit_invalidation_closes_request_and_original_notice(notice_case):
    """正文/列定义变更使待审失效时，原通知改为已关闭、清空跳转并保留已读状态。"""
    with notice_case() as db:
        _preset_pending(db)
        before_read_at = db.query(Notification).one().read_at
        assert before_read_at is not None
    with notice_case() as db:
        db.expire_all()
        case_set = db.get(CaseSet, "set-1")
        invalidate_review_for_edit(db, case_set, "owner")
        db.commit()

    with notice_case() as db:
        db.expire_all()
        review = db.get(CaseReviewRequest, "req-1")
        assert review.status == "cancelled"
        assert review.decision_note == _REASON
        assert review.decided_by == "owner" and review.decided_at is not None
        assert review.note == "原说明"
        notice = db.query(Notification).one()
        assert notice.type == "review_closed"
        assert notice.title == "评审请求已关闭"
        assert notice.body == f"支付用例集：{_REASON}"[:1000]
        assert notice.link == ""
        assert notice.read_at == before_read_at
        assert db.get(CaseSet, "set-1").review_assignee_id is None
        assert db.query(AuditLog).filter_by(action="case_review_invalidated").count() == 1


def test_edit_invalidation_tolerates_missing_assignee_and_notice(notice_case):
    """未指派或无原通知时正常取消请求，不报错也不产生新通知。"""
    with notice_case() as db:
        _preset_pending(db, assignee_id=None, with_notice=False)
    with notice_case() as db:
        invalidate_review_for_edit(db, db.get(CaseSet, "set-1"), "owner")
        db.commit()
    with notice_case() as db:
        assert db.get(CaseReviewRequest, "req-1").status == "cancelled"
        assert db.query(Notification).count() == 0


def test_edit_invalidation_tolerates_missing_notice_row(notice_case):
    """已指派但通知记录缺失时静默跳过，请求仍失效并写审计。"""
    with notice_case() as db:
        _preset_pending(db, with_notice=False)
    with notice_case() as db:
        invalidate_review_for_edit(db, db.get(CaseSet, "set-1"), "owner")
        db.commit()
    with notice_case() as db:
        assert db.get(CaseReviewRequest, "req-1").status == "cancelled"
        assert db.query(Notification).count() == 0
        assert db.query(AuditLog).filter_by(action="case_review_invalidated").count() == 1


def test_repeated_edit_invalidation_is_idempotent(notice_case):
    """重复调用不报错、不重复写审计，已关闭通知保持不变。"""
    with notice_case() as db:
        _preset_pending(db)
    with notice_case() as db:
        invalidate_review_for_edit(db, db.get(CaseSet, "set-1"), "owner")
        db.commit()
    with notice_case() as db:
        invalidate_review_for_edit(db, db.get(CaseSet, "set-1"), "owner")
        db.commit()
    with notice_case() as db:
        notice = db.query(Notification).one()
        assert notice.type == "review_closed" and notice.link == ""
        assert db.query(AuditLog).filter_by(action="case_review_invalidated").count() == 1


def test_update_case_set_column_schema_closes_notice(notice_case):
    """仅调整扩展列定义也会经路由调用 invalidate_review_for_edit 关闭原通知。"""
    with notice_case() as db:
        _preset_pending(db)
    with notice_case() as db:
        case_set = routes.update_case_set(
            "set-1",
            CaseSetUpdate(
                column_schema=[ColumnSchemaItem(key="extra", name="扩展列", type="string")],
                expected_revision=0,
            ),
            SimpleNamespace(client=None),
            db,
            SimpleNamespace(id="owner"),
        )
        assert case_set.revision == 1
    with notice_case() as db:
        db.expire_all()
        notice = db.query(Notification).one()
        assert notice.type == "review_closed"
        assert notice.title == "评审请求已关闭"
        assert notice.body == f"支付用例集：{_REASON}"[:1000]
        assert notice.link == ""
        assert db.get(CaseReviewRequest, "req-1").status == "cancelled"
        assert db.get(CaseSet, "set-1").review_state == "draft"


def test_close_pending_reviews_still_marks_notice_closed(notice_case):
    """终态清理复用同一通知关闭函数，返回关闭数量与原有状态口径不变。"""
    with notice_case() as db:
        _preset_pending(db)
    with notice_case() as db:
        case_set = db.get(CaseSet, "set-1")
        closed = close_pending_reviews(
            db, case_set, actor_id="owner", reason="用例集已废弃时关闭评审请求"
        )
        db.commit()
        assert closed == 1
        assert case_set.review_state == "draft"
        assert case_set.review_assignee_id is None
    with notice_case() as db:
        notice = db.query(Notification).one()
        assert notice.type == "review_closed"
        assert notice.body == "支付用例集：用例集已废弃时关闭评审请求"
        assert notice.link == ""
        assert db.get(CaseReviewRequest, "req-1").status == "cancelled"
