"""用 PostgreSQL 双连接验证同修订入队与确认的串行化。"""

import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.errors import AppError, ErrorCode
from app.models import CaseAiJob, CaseItem, CaseSet, User
from app.routers import cases
from app.schemas import CaseAiReviewIn, CaseConfirmIn


@pytest.fixture
def review_pg():
    """使用调用方指定的已迁移测试库，并仅清理本次随机编号。"""
    url = os.environ.get("CASE_REVIEW_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 CASE_REVIEW_TEST_DATABASE_URL 指向隔离 PostgreSQL 测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("AI 评审并发测试只接受名称以 test_ 开头的 PostgreSQL 测试库")
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    ids = {name: f"ai-{name}-{uuid4().hex}" for name in ("owner", "other", "set", "case")}
    try:
        with factory.begin() as db:
            db.add_all([User(id=ids[k], username=ids[k], password_hash="test") for k in ("owner", "other")])
            db.flush()
            db.add(CaseSet(id=ids["set"], name="测试草稿", status="generated", revision=0, created_by=ids["owner"]))
            db.flush()
            db.add(CaseItem(id=ids["case"], case_set_id=ids["set"], name="测试用例", strategy="正向", priority="HX"))
        yield factory, engine, ids
    finally:
        with factory.begin() as db:
            db.execute(delete(CaseAiJob).where(CaseAiJob.user_id.in_([ids["owner"], ids["other"]])))
            db.execute(delete(CaseItem).where(CaseItem.id == ids["case"]))
            db.execute(delete(CaseSet).where(CaseSet.id == ids["set"]))
            db.execute(delete(User).where(User.id.in_([ids["owner"], ids["other"]])))
        engine.dispose()


@pytest.mark.parametrize("action", ["same_owner", "other_owner", "confirm"])
def test_enqueue_lock_serializes_second_request(review_pg, action):
    """第一个入队事务持锁时，后来的请求等待并读取已提交的在途作业。"""
    factory, engine, ids = review_pg
    requested = Event()

    def observe(_conn, _cursor, statement, _parameters, _context, _executemany):
        if "FOR UPDATE" in statement.upper() and "case_sets" in statement:
            requested.set()

    def second():
        with factory() as db:
            actor = SimpleNamespace(id=ids["other"] if action == "other_owner" else ids["owner"])
            if action == "confirm":
                try:
                    cases.confirm_case_set(ids["set"], CaseConfirmIn(ok=True, expected_revision=0),
                                           SimpleNamespace(client=None), db, actor)
                except AppError as error:
                    db.rollback()
                    return error.code
                return None
            return cases.ai_review_case_set(ids["set"], CaseAiReviewIn(), db, actor)

    with factory() as first:
        actor = SimpleNamespace(id=ids["owner"])
        payload = cases._prepare_review_payload(ids["set"], CaseAiReviewIn(), first, actor)
        event.listen(engine, "before_cursor_execute", observe)
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(second)
                try:
                    assert requested.wait(5)
                    with pytest.raises(TimeoutError):
                        future.result(timeout=0.2)
                    created = cases._enqueue_ai_review(first, actor, payload)
                finally:
                    first.rollback()
                result = future.result(timeout=5)
        finally:
            event.remove(engine, "before_cursor_execute", observe)
    if action == "same_owner":
        assert result == created
    elif action == "other_owner":
        assert result == {"status": "in_progress"}
    else:
        assert result == ErrorCode.VALIDATION
    with factory() as db:
        assert db.query(CaseAiJob).filter(CaseAiJob.user_id.in_([ids["owner"], ids["other"]])).count() == 1
        assert db.get(CaseSet, ids["set"]).status == "generated"
