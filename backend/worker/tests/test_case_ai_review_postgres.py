"""在独立 PostgreSQL schema 中验证 AI 评审的事务和真实行锁。"""

import json
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import timedelta
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app import case_ai
from app.models import CaseAiJob, CaseItem, CaseReviewRun, CaseSet, User, utcnow


@pytest.fixture
def review_pg(monkeypatch):
    """只接受明确指定的测试库，随机 schema 隔离回收扫描并精确清理。"""
    url = os.environ.get("WORKER_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 WORKER_TEST_DATABASE_URL 指向隔离 PostgreSQL 测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("AI 评审行锁测试只接受名称以 test_ 开头的 PostgreSQL 测试库")
    schema = "review_" + uuid4().hex
    admin = create_engine(url, connect_args={"connect_timeout": 3})
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"connect_timeout": 3, "options": f"-csearch_path={schema}"})
    try:
        tables = set()

        def include(table):
            if table in tables:
                return
            tables.add(table)
            for fk in table.foreign_keys:
                include(fk.column.table)

        for model in (CaseSet, CaseItem, CaseAiJob, CaseReviewRun):
            include(model.__table__)
        for table in CaseSet.metadata.sorted_tables:
            if table in tables:
                table.create(engine)
        factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
        ids = {name: f"{name}-{uuid4().hex}" for name in ("user", "set", "case", "job")}
        with factory.begin() as db:
            db.add(User(id=ids["user"], username=ids["user"], password_hash="test"))
            db.flush()
            db.add(CaseSet(id=ids["set"], created_by=ids["user"], name="评审草稿", revision=3, checks=[]))
            db.flush()
            db.add(CaseItem(id=ids["case"], case_set_id=ids["set"], name="测试用例", priority="HX", strategy="正向"))
            db.add(CaseAiJob(id=ids["job"], user_id=ids["user"], kind="review", status="running",
                             required_capability="case_set:review",
                             payload={"case_set_id": ids["set"], "revision": 3},
                             claim_expires_at=utcnow() + timedelta(minutes=5)))
        monkeypatch.setattr(case_ai, "SessionLocal", factory)
        monkeypatch.setattr(case_ai, "_agent_profile", lambda _db: SimpleNamespace(
            id="test-profile", name="测试模型", model="test", protocol="openai_chat", anthropic_version=None,
        ))
        yield factory, engine, ids
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def _result():
    return SimpleNamespace(text=json.dumps({"score": 88, "verdict": "pass", "issues": []}))


@pytest.mark.parametrize("change", ["recovered", "confirmed", "cancelled", "revision"])
def test_waiting_review_rechecks_committed_state(review_pg, monkeypatch, change):
    """第二连接先修改并持锁，旧结果等待提交后必须被丢弃。"""
    factory, engine, ids = review_pg
    invoked, release, lock_requested = Event(), Event(), Event()

    def invoke(*_args, **_kwargs):
        invoked.set()
        assert release.wait(5)
        return _result()

    def observe(_conn, _cursor, statement, _parameters, _context, _executemany):
        table = "case_ai_jobs" if change == "recovered" else "case_sets"
        if "FOR UPDATE" in statement.upper() and table in statement:
            lock_requested.set()

    monkeypatch.setattr(case_ai, "_invoke", invoke)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(case_ai.run_case_ai_job, ids["job"])
        try:
            assert invoked.wait(5)
            with factory() as writer:
                if change == "recovered":
                    job = writer.query(CaseAiJob).filter_by(id=ids["job"]).with_for_update().one()
                    job.claim_expires_at = None
                else:
                    case_set = writer.query(CaseSet).filter_by(id=ids["set"]).with_for_update().one()
                    if change == "revision":
                        case_set.revision += 1
                    else:
                        case_set.status = change
                writer.flush()
                event.listen(engine, "before_cursor_execute", observe)
                try:
                    release.set()
                    assert lock_requested.wait(5)
                    with pytest.raises(TimeoutError):
                        future.result(timeout=0.2)
                    if change == "recovered":
                        assert case_ai.recover_expired_case_ai_jobs(writer) == 1
                    else:
                        writer.commit()
                finally:
                    event.remove(engine, "before_cursor_execute", observe)
            future.result(timeout=5)
        finally:
            release.set()
    with factory() as db:
        job = db.get(CaseAiJob, ids["job"])
        assert job.status == "failed"
        assert job.error_code == ("TIMEOUT" if change == "recovered" else "CONCURRENCY")
        assert db.query(CaseReviewRun).filter_by(case_set_id=ids["set"]).count() == 0
        assert not any(c.get("kind") == "ai_review" for c in db.get(CaseSet, ids["set"]).checks)


def test_concurrent_duplicate_consumers_commit_one_review(review_pg, monkeypatch):
    """两个消费者同时拿到输出，最终只有一次评分与历史。"""
    factory, _engine, ids = review_pg
    barrier = Barrier(2, timeout=5)

    def invoke(*_args, **_kwargs):
        barrier.wait()
        return _result()

    monkeypatch.setattr(case_ai, "_invoke", invoke)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(case_ai.run_case_ai_job, ids["job"]) for _ in range(2)]
        for future in futures:
            future.result(timeout=10)
    with factory() as db:
        assert db.get(CaseAiJob, ids["job"]).status == "succeeded"
        assert db.query(CaseReviewRun).filter_by(case_set_id=ids["set"]).count() == 1
        assert len([c for c in db.get(CaseSet, ids["set"]).checks if c.get("kind") == "ai_review"]) == 1


def test_interrupted_commit_rolls_back_all_review_writes(review_pg, monkeypatch):
    """真实写入已 flush 后模拟提交中断，检查项、历史和成功态一起回滚。"""
    factory, _engine, ids = review_pg
    monkeypatch.setattr(case_ai, "_invoke", lambda *_args, **_kwargs: _result())

    def fail(session):
        if any(isinstance(item, CaseReviewRun) for item in session.new):
            session.flush()
            raise RuntimeError("模拟提交中断")

    event.listen(Session, "before_commit", fail)
    try:
        case_ai.run_case_ai_job(ids["job"])
    finally:
        event.remove(Session, "before_commit", fail)
    with factory() as db:
        assert db.get(CaseAiJob, ids["job"]).status == "failed"
        assert db.query(CaseReviewRun).filter_by(case_set_id=ids["set"]).count() == 0
        assert not any(c.get("kind") == "ai_review" for c in db.get(CaseSet, ids["set"]).checks)
