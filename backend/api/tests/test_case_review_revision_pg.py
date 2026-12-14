"""在显式指定的隔离 PostgreSQL 验证人工评审与改稿的行锁顺序。"""

import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.case_review_service import build_snapshot, invalidate_review_for_edit
from app.errors import AppError, ErrorCode
from app.models import AuditLog, CaseItem, CaseReviewRequest, CaseSet, CaseSetVersion, User
from app.routers.case_reviews import decide_review_request
from app.schemas import CaseReviewDecisionIn


def _url():
    """只允许连接调用方显式指定且名称以 test_ 开头的隔离库。"""
    value = os.getenv("CASE_REVIEW_TEST_DATABASE_URL")
    if not value:
        pytest.skip("需要 CASE_REVIEW_TEST_DATABASE_URL 指向已迁移的隔离 PostgreSQL")
    parsed = make_url(value)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("人工评审并发测试只接受名称以 test_ 开头的 PostgreSQL 测试库")
    return value


def test_decision_waiting_for_save_lock_rejects_the_old_revision():
    """先改稿再放锁，等待中的旧页面不能生成新正文的通过快照。"""
    engine = create_engine(_url(), connect_args={"connect_timeout": 3})
    factory = sessionmaker(engine, expire_on_commit=False)
    token = uuid4().hex
    set_id, user_id, case_id, request_id = (f"review-{kind}-{token}" for kind in ("set", "user", "case", "request"))
    started = Event()
    try:
        with factory.begin() as db:
            db.add(User(id=user_id, username=user_id, password_hash="test"))
            db.flush()
            db.add(CaseSet(id=set_id, name="测试集合", status="generated", revision=0, created_by=user_id))
            db.flush()
            db.add(CaseItem(id=case_id, case_set_id=set_id, strategy="正向", priority="HX", name="旧正文"))
            db.flush()
            db.add(CaseReviewRequest(id=request_id, case_set_id=set_id, status="pending", revision=0,
                                     snapshot=build_snapshot(db, db.get(CaseSet, set_id)), created_by=user_id))

        def observe_lock(conn, cursor, statement, parameters, context, executemany):
            """在决策连接发出集合行锁时通知主线程。"""
            if "FOR UPDATE" in statement.upper() and "case_sets" in statement:
                started.set()

        def decide():
            with factory() as db:
                try:
                    decide_review_request(set_id, request_id,
                                          CaseReviewDecisionIn(decision="approved", expected_revision=0),
                                          SimpleNamespace(client=None), db, SimpleNamespace(id=user_id))
                except AppError as error:
                    db.rollback()
                    return error.code
                return None

        with factory() as writer:
            locked = writer.query(CaseSet).filter(CaseSet.id == set_id).with_for_update().one()
            writer.get(CaseItem, case_id).name = "新正文"
            locked.revision = 1
            invalidate_review_for_edit(writer, locked, user_id)
            writer.flush()
            event.listen(engine, "before_cursor_execute", observe_lock)
            try:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(decide)
                    try:
                        assert started.wait(5), "决策连接未发出集合行锁"
                        with pytest.raises(TimeoutError):
                            future.result(timeout=0.25)
                    finally:
                        writer.commit()
                    assert future.result(timeout=5) == ErrorCode.CONCURRENCY
            finally:
                event.remove(engine, "before_cursor_execute", observe_lock)

        with factory() as db:
            assert db.get(CaseReviewRequest, request_id).status == "cancelled"
            assert db.get(CaseSet, set_id).review_state == "draft"
            assert db.query(CaseSetVersion).filter(CaseSetVersion.case_set_id == set_id).count() == 0
    finally:
        # 精确清除本次随机编号的测试数据，不触碰其他测试或业务记录。
        with factory.begin() as db:
            db.execute(delete(AuditLog).where(AuditLog.target_id == set_id))
            db.execute(delete(CaseSetVersion).where(CaseSetVersion.case_set_id == set_id))
            db.execute(delete(CaseReviewRequest).where(CaseReviewRequest.case_set_id == set_id))
            db.execute(delete(CaseItem).where(CaseItem.case_set_id == set_id))
            db.execute(delete(CaseSet).where(CaseSet.id == set_id))
            db.execute(delete(User).where(User.id == user_id))
        engine.dispose()
