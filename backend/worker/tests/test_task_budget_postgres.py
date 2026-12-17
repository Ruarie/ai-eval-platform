"""用真实 PostgreSQL 行锁验证同一任务的并发回执，临时 schema 隔离。"""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from shared.models import User, Workspace
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.models import Session, Setting, Task, UsageLedger
from app.task_budget import TaskBudget


def test_concurrent_attempts_add_to_one_ledger_without_overwriting_task():
    """模拟在途旧调用和新调用同时首次写入，分开使用进程内锁，验证数据库串行化。"""
    url = os.getenv("WORKER_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 WORKER_TEST_DATABASE_URL 连接独立测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("预算并发测试只允许名称以 test_ 开头的 PostgreSQL 测试库")
    schema = f"budget_{uuid4().hex}"
    engine = create_engine(url, connect_args={"connect_timeout": 3, "options": "-c lock_timeout=5000"})
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        with engine.begin() as conn:
            conn.execute(CreateSchema(schema))
        for model in (User, Workspace, Session, Setting, Task, UsageLedger):
            model.__table__.create(isolated)
        factory = sessionmaker(isolated, autoflush=False)
        with factory.begin() as db:
            db.add(User(id="owner", username="owner", password_hash="fixture"))
            db.flush()
            db.add(Task(id="task", kind="testcase", status="running", created_by="owner",
                        claimed_by_worker_id="active"))
            db.add(Setting(key="stress", value={"price_per_1k_tokens": 1}))
        gate = Barrier(2)

        def save_attempt(worker_id, tokens):
            """旧执行者只能记账，不能更新任务终态或覆盖当前执行者的用量。"""
            budget = TaskBudget(factory, "task", "profile", worker_id)
            gate.wait(10)
            budget.record(SimpleNamespace(usage={
                "prompt_tokens": tokens, "completion_tokens": 0, "total_tokens": tokens,
            }))
            return budget.stopped()

        with ThreadPoolExecutor(max_workers=2) as pool:
            old = pool.submit(save_attempt, "previous", 100)
            current = pool.submit(save_attempt, "active", 200)
            assert old.result(timeout=15) and not current.result(timeout=15)
        with factory() as db:
            row = db.query(UsageLedger).one()
            assert (row.total_tokens, row.est_cost_usd) == (300, 0.3)
            task = db.get(Task, "task")
            assert task.status == "running" and task.claimed_by_worker_id == "active"
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, if_exists=True, cascade=True))
        engine.dispose()
