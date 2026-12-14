"""以隔离 PostgreSQL 双连接验证采纳意图的并发和事务边界。"""

import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event, get_ident
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.errors import AppError, ErrorCode
from app.models import AuditLog, CaseAdoptionReceipt, CaseItem, CaseSet, User
from app.routers import cases
from app.schemas import CaseSetFromCandidatesIn, CasesPayload


@pytest.fixture
def adoption_pg():
    """只使用明确指定的 test_ 库，并精确删除本次生成的数据。"""
    url = os.environ.get("CASE_ADOPTION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 CASE_ADOPTION_TEST_DATABASE_URL 指向隔离 PostgreSQL")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("仅允许 test_ 开头的 PostgreSQL 测试库")
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    user_id = f"adoption-{uuid4().hex}"
    set_id = f"set-{uuid4().hex}"
    with factory.begin() as db:
        db.add(User(id=user_id, username=user_id, password_hash="test"))
        db.flush()
        db.add(CaseSet(id=set_id, name="原草稿", created_by=user_id, revision=0))
    try:
        yield factory, engine, user_id, set_id
    finally:
        with factory.begin() as db:
            ids = [row[0] for row in db.query(CaseSet.id).filter_by(created_by=user_id).all()]
            db.execute(delete(AuditLog).where(AuditLog.target_id.in_(ids)))
            db.execute(delete(CaseAdoptionReceipt).where(CaseAdoptionReceipt.user_id == user_id))
            db.execute(delete(CaseItem).where(CaseItem.case_set_id.in_(ids)))
            db.execute(delete(CaseSet).where(CaseSet.id.in_(ids)))
            db.execute(delete(User).where(User.id == user_id))
        engine.dispose()


@pytest.mark.parametrize("mode", ["create", "changed", "append"])
def test_concurrent_intent_waits_and_commits_once(adoption_pg, mode):
    """先到事务未提交时后到请求等待；相同载荷重放，异内容冲突。"""
    factory, engine, user_id, set_id = adoption_pg
    inserted, release = Event(), Event()
    writer_thread = []
    item = {"name": "候选", "strategy": "正向", "priority": "HX"}
    first = (CasesPayload(cases=[item], expected_revision=0, save_intent_id="intent")
             if mode == "append" else
             CaseSetFromCandidatesIn(name="草稿", cases=[item], save_intent_id="intent"))
    second = first.model_copy(update={"name": "不同名称"}) if mode == "changed" else first

    def observe(_conn, _cursor, statement, _parameters, _context, _executemany):
        if writer_thread and get_ident() == writer_thread[0] and "insert into case_adoption_receipts" in statement.lower():
            inserted.set()
            if not release.wait(10):
                raise RuntimeError("测试未释放首个事务")

    def save(body, writer=False):
        if writer:
            writer_thread.append(get_ident())
        with factory() as db:
            try:
                if mode == "append":
                    return cases.save_cases(set_id, body, db, SimpleNamespace(id=user_id))
                return cases.create_case_set_from_candidates(body, SimpleNamespace(client=None), db,
                                                             SimpleNamespace(id=user_id)).model_dump(mode="json")
            except AppError as exc:
                db.rollback()
                return exc.code

    event.listen(engine, "after_cursor_execute", observe)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(save, first, True)
            try:
                assert inserted.wait(5)
                second_future = executor.submit(save, second)
                with pytest.raises(TimeoutError):
                    second_future.result(timeout=0.3)
            finally:
                release.set()
            original = first_future.result(timeout=10)
            replay = second_future.result(timeout=10)
        assert replay == (ErrorCode.CONCURRENCY if mode == "changed" else original)
        with factory() as db:
            assert db.query(CaseAdoptionReceipt).filter_by(user_id=user_id).count() == 1
            assert db.query(CaseSet).filter_by(created_by=user_id).count() == (1 if mode == "append" else 2)
            if mode == "append":
                assert db.get(CaseSet, set_id).revision == 1
                assert db.query(CaseItem).filter_by(case_set_id=set_id).count() == 1
    finally:
        event.remove(engine, "after_cursor_execute", observe)


def test_failed_transaction_leaves_intent_available(adoption_pg):
    """提交中断时草稿、审计和回执均回滚，原意图可重新执行。"""
    factory, _engine, user_id, _set_id = adoption_pg
    body = CaseSetFromCandidatesIn(name="草稿", cases=[
        {"name": "候选", "strategy": "正向", "priority": "HX"}], save_intent_id="retry")
    with factory() as db:
        def reject(_session):
            raise RuntimeError("模拟提交中断")
        event.listen(db, "before_commit", reject)
        with pytest.raises(RuntimeError):
            cases.create_case_set_from_candidates(body, SimpleNamespace(client=None), db, SimpleNamespace(id=user_id))
    with factory() as db:
        assert db.query(CaseAdoptionReceipt).filter_by(user_id=user_id).count() == 0
        assert db.query(CaseSet).filter_by(created_by=user_id).count() == 1
        saved = cases.create_case_set_from_candidates(body, SimpleNamespace(client=None), db,
                                                      SimpleNamespace(id=user_id))
        assert saved.id
