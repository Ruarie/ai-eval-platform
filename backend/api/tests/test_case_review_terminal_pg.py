"""PostgreSQL 双连接验证用例终态、评审锁序和只读盘点。"""

import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.errors import AppError, ErrorCode
from app.models import (
    AuditLog,
    CaseReviewRequest,
    CaseSet,
    CaseSetVersion,
    Notification,
    Task,
    TaskEvent,
    User,
    utcnow,
)
from app.routers import case_reviews, cases, tasks
from app.schemas import CaseCancelIn, CaseConfirmIn, CaseReviewDecisionIn


@pytest.fixture
def review_pg():
    """随机 schema 完全隔离过期扫描，仅接受显式指定的测试数据库。"""
    url = os.environ.get("CASE_REVIEW_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 CASE_REVIEW_TEST_DATABASE_URL 指向隔离 PostgreSQL 测试库")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("评审终态测试只接受名称以 test_ 开头的 PostgreSQL 测试库")
    schema = "review_terminal_" + uuid4().hex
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
            for foreign in table.foreign_keys:
                include(foreign.column.table)

        for model in (CaseSet, CaseReviewRequest, CaseSetVersion, Notification, AuditLog, TaskEvent):
            include(model.__table__)
        for table in CaseSet.metadata.sorted_tables:
            if table in tables:
                table.create(engine)
        factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
        ids = {key: f"{key}-{uuid4().hex}" for key in ("owner", "reviewer", "task", "set", "request")}
        with factory.begin() as db:
            db.add_all([User(id=ids[key], username=ids[key], password_hash="test") for key in ("owner", "reviewer")])
            db.flush()
            db.add(Task(id=ids["task"], kind="testcase", status="awaiting_case_confirm", created_by=ids["owner"],
                        config={}, progress={}, result={}))
            db.flush()
            db.add(CaseSet(id=ids["set"], name="终态草稿", task_id=ids["task"], created_by=ids["owner"],
                           revision=0, review_state="reviewing", review_assignee_id=ids["reviewer"]))
            db.flush()
            extra = {"revision": 0} if hasattr(CaseReviewRequest, "revision") else {}
            db.add(CaseReviewRequest(id=ids["request"], case_set_id=ids["set"], created_by=ids["owner"],
                                     assignee_id=ids["reviewer"], status="pending", **extra))
            db.add(Notification(user_id=ids["reviewer"], type="review_requested", title="待评审", body="旧提醒",
                                link=f"/cases?set_id={ids['set']}", dedupe_key=f"review:{ids['request']}:requested"))
        yield factory, engine, ids, schema, url
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.mark.parametrize("action", ["cancel", "confirm_reject", "delete", "task_cancel"])
def test_terminal_commit_wins_against_waiting_decision(review_pg, action):
    """终态先持集合锁，等待中的旧评审不能产生通过快照。"""
    factory, engine, ids, _schema, _url = review_pg
    requested = Event()

    def observe(_conn, _cursor, statement, _parameters, _context, _executemany):
        if "FOR UPDATE" in statement.upper() and "case_sets" in statement:
            requested.set()

    def decide():
        extra = {"expected_revision": 0} if "expected_revision" in CaseReviewDecisionIn.model_fields else {}
        with factory() as db:
            try:
                case_reviews.decide_review_request(ids["set"], ids["request"],
                    CaseReviewDecisionIn(decision="approved", **extra), SimpleNamespace(client=None), db,
                    SimpleNamespace(id=ids["reviewer"]))
            except AppError as error:
                db.rollback()
                return error.code
        return None

    with factory() as first:
        first.query(CaseSet).filter_by(id=ids["set"]).with_for_update().one()
        event.listen(engine, "before_cursor_execute", observe)
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(decide)
                try:
                    assert requested.wait(5)
                    with pytest.raises(TimeoutError):
                        future.result(timeout=0.2)
                    request, owner = SimpleNamespace(client=None), SimpleNamespace(id=ids["owner"])
                    if action == "cancel":
                        cases.cancel_case_set(ids["set"], CaseCancelIn(expected_revision=0), request, first, owner)
                    elif action == "confirm_reject":
                        cases.confirm_case_set(ids["set"], CaseConfirmIn(ok=False, expected_revision=0), request, first, owner)
                    elif action == "delete":
                        cases.delete_case_set(ids["set"], request, first, owner)
                    else:
                        tasks.cancel_task(ids["task"], request, first, owner)
                finally:
                    first.rollback()
                assert future.result(timeout=5) in {ErrorCode.VALIDATION, ErrorCode.NOT_FOUND}
        finally:
            event.remove(engine, "before_cursor_execute", observe)
    with factory() as db:
        assert db.get(CaseSet, ids["set"]).status == "cancelled"
        assert db.get(CaseReviewRequest, ids["request"]).status == "cancelled"
        assert db.query(CaseSetVersion).filter_by(case_set_id=ids["set"]).count() == 0
        notice = db.query(Notification).filter_by(user_id=ids["reviewer"]).one()
        assert notice.type == "review_closed" and not notice.link


def test_expiry_skips_locked_then_closes_once_in_worker_process(review_pg):
    """独立 Worker 在集合被占用时跳过，放锁后扫描并关闭请求。"""
    factory, _engine, ids, schema, url = review_pg
    with factory.begin() as db:
        db.get(CaseSet, ids["set"]).expires_at = utcnow() - timedelta(seconds=1)
    root = Path(__file__).resolve().parents[3]
    code = (
        "import os; from sqlalchemy import create_engine; from sqlalchemy.orm import sessionmaker; "
        "from app.main import _expire_stale_case_confirmations; "
        "engine=create_engine(os.environ['A03_TEST_URL'], connect_args={'options':'-csearch_path='+os.environ['A03_TEST_SCHEMA']}); "
        "db=sessionmaker(engine)(); print('A03_RESULT='+str(_expire_stale_case_confirmations(db))); db.close(); engine.dispose()"
    )
    env = {**os.environ, "A03_TEST_URL": url, "A03_TEST_SCHEMA": schema, "PYTHONPATH": ".;.." if os.name == "nt" else ".:.."}

    def scan():
        result = subprocess.run([sys.executable, "-c", code], cwd=root / "backend" / "worker", env=env,
                                capture_output=True, text=True, timeout=20, check=True)
        return result.stdout

    with factory() as writer:
        writer.query(CaseSet).filter_by(id=ids["set"]).with_for_update().one()
        assert "A03_RESULT=0" in scan()
        writer.commit()
    assert "A03_RESULT=1" in scan()
    assert "A03_RESULT=0" in scan()
    with factory() as db:
        assert db.get(CaseReviewRequest, ids["request"]).status == "cancelled"
        assert db.get(Task, ids["task"]).status == "cancelled"
        assert db.query(TaskEvent).filter_by(task_id=ids["task"], event="cancelled").count() == 1
        assert db.query(Notification).filter_by(user_id=ids["reviewer"]).one().type == "review_closed"


def test_inventory_reports_facts_without_changing_rows(review_pg):
    """盘点只列孤立请求事实；只读事务拒绝任何写入。"""
    factory, engine, ids, schema, url = review_pg
    with factory.begin() as db:
        case_set = db.get(CaseSet, ids["set"])
        case_set.status = "cancelled"
        case_set.deleted_at = utcnow()
    path = Path(__file__).resolve().parents[3] / "tools" / "review_orphan_inventory.py"
    spec = importlib.util.spec_from_file_location("review_orphan_inventory", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        records = list(module.iter_orphans(conn))
        assert len(records) == 1 and records[0]["request_id"] == ids["request"]
        assert records[0]["reasons"] == ["集合已软删除", "集合已结束"]
        assert "note" not in records[0]
        with pytest.raises(DBAPIError):
            conn.execute(text("UPDATE case_review_requests SET status='cancelled'"))
        conn.rollback()
    with factory() as db:
        assert db.get(CaseReviewRequest, ids["request"]).status == "pending"
    inventory_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    env = {**os.environ, "CASE_REVIEW_INVENTORY_DATABASE_URL": inventory_url.render_as_string(hide_password=False)}
    result = subprocess.run([sys.executable, str(path)], env=env, capture_output=True, text=True, timeout=10, check=True)
    output = [json.loads(line) for line in result.stdout.splitlines()]
    assert output[0]["request_id"] == ids["request"]
    assert output[-1] == {"record_type": "summary", "total": 1}
