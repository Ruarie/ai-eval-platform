"""PostgreSQL 上的 SKIP LOCKED 领取语义，以及多连接容量锁。

本地没有数据库时跳过。CI 的 worker job 会提供 WORKER_TEST_DATABASE_URL。
SQLite 夹具不会真正锁行，所以这两条不能并进普通 worker 测试。
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from threading import Event, Thread

import pytest
from shared.models import User, Workspace
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import main
from app.models import CaseAiJob, Session, Setting, Task

pytestmark = pytest.mark.skipif(
    not os.environ.get("WORKER_TEST_DATABASE_URL"),
    reason="未设置 WORKER_TEST_DATABASE_URL，跳过 PostgreSQL 行锁测试",
)


def test_skip_locked_claim_skips_held_testcase_row():
    """第一连接持有最早的 testcase 时，第二连接领到下一条 testcase，不领 benchmark。"""
    engine = create_engine(os.environ["WORKER_TEST_DATABASE_URL"])
    claim = text(
        "SELECT id FROM claim_probe "
        "WHERE status = 'queued' AND kind = 'testcase' "
        "ORDER BY created_at "
        "FOR UPDATE SKIP LOCKED "
        "LIMIT 1"
    )
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS claim_probe"))
        conn.execute(text(
            "CREATE TABLE claim_probe ("
            "id text PRIMARY KEY, status text NOT NULL, kind text NOT NULL, created_at timestamptz NOT NULL)"
        ))
        conn.execute(text(
            "INSERT INTO claim_probe (id, status, kind, created_at) VALUES "
            "('a', 'queued', 'testcase', now()), "
            "('b', 'queued', 'benchmark', now() + interval '1 second'), "
            "('c', 'queued', 'testcase', now() + interval '2 seconds')"
        ))
    first = engine.connect()
    second = engine.connect()
    tx1 = first.begin()
    tx2 = second.begin()
    try:
        held = first.execute(claim).scalar_one()
        nxt = second.execute(claim).scalar_one()
        assert held == "a"
        assert nxt == "c"
    finally:
        tx1.rollback()
        tx2.rollback()
        first.close()
        second.close()
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS claim_probe"))
        engine.dispose()


def test_two_connections_cannot_both_claim_when_the_limit_is_one():
    """两个连接同时领取时，容量锁让第二个等到第一条已经是 running 再计数。"""
    url = os.environ["WORKER_TEST_DATABASE_URL"]
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS claim_gate CASCADE"))
        conn.execute(text("CREATE SCHEMA claim_gate"))
    admin.dispose()
    engine = create_engine(url, connect_args={"options": "-csearch_path=claim_gate"})
    try:
        for model in (User, Workspace, Session, Setting, Task, CaseAiJob):
            model.__table__.create(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        now = datetime.now(UTC)
        db = factory()
        db.add(User(id="owner", username="owner", password_hash="x"))
        # 属主先落库。和任务放在同一次 flush 时，外键行可能还没写入。
        db.flush()
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(Task(
            id="a", kind="testcase", status="queued", created_by="owner",
            created_at=now, config={}, progress={}, result={},
        ))
        db.add(Task(
            id="b", kind="testcase", status="queued", created_by="owner",
            created_at=now + timedelta(seconds=1), config={}, progress={}, result={},
        ))
        db.commit()
        db.close()

        held, release = Event(), Event()
        entered = {"n": 0}
        results: dict[str, tuple[str | None, str | None]] = {}
        original = main.lock_claim_capacity

        def locked(session):
            original(session)
            entered["n"] += 1
            if entered["n"] == 1:
                held.set()
                release.wait(5)

        def run(name):
            session = factory()
            try:
                results[name] = main.claim_bounded_work(session, name)
            finally:
                session.close()

        main.lock_claim_capacity = locked
        try:
            first = Thread(target=run, args=("w1",))
            first.start()
            assert held.wait(5)
            second = Thread(target=run, args=("w2",))
            second.start()
            second.join(0.4)
            assert second.is_alive()
            release.set()
            first.join(5)
            second.join(5)
        finally:
            main.lock_claim_capacity = original
            release.set()
        assert not first.is_alive() and not second.is_alive()
        claimed = [item[0] for item in results.values() if item[0]]
        assert claimed == ["a"]
        check = factory()
        try:
            assert check.get(Task, "a").status == "running"
            assert check.get(Task, "b").status == "queued"
        finally:
            check.close()
    finally:
        engine.dispose()
        cleanup = create_engine(url)
        with cleanup.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS claim_gate CASCADE"))
        cleanup.dispose()
