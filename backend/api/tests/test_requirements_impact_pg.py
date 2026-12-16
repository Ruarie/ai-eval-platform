"""在显式指定、已迁移的隔离 PostgreSQL 库上重放需求影响回归。"""

import os
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import (
    CaseItem,
    CaseRequirementLink,
    CaseSet,
    RequirementBaseline,
    RequirementItem,
    User,
)
from app.requirement_change_service import impact_baselines
from tests.test_requirements_route import (
    test_impact_case_detail_limit_is_reported_only_when_exceeded as test_impact_case_detail_limit_is_reported_only_when_exceeded,
)
from tests.test_requirements_route import (
    test_impact_counts_unique_cases_across_all_sets_and_retains_reasons as test_impact_counts_unique_cases_across_all_sets_and_retains_reasons,
)
from tests.test_requirements_route import (
    test_impact_ignores_cross_set_inconsistent_link as test_impact_ignores_cross_set_inconsistent_link,
)
from tests.test_requirements_route import (
    test_impact_set_limit_is_reported_only_when_exceeded as test_impact_set_limit_is_reported_only_when_exceeded,
)
from tests.test_requirements_route import (
    test_impact_uses_changes_beyond_diff_display_limit as test_impact_uses_changes_beyond_diff_display_limit,
)


def _test_pg_url():
    """只接受显式提供的独立 PostgreSQL 测试库。"""
    url = os.getenv("REQUIREMENTS_IMPACT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要 REQUIREMENTS_IMPACT_TEST_DATABASE_URL 指向已迁移的隔离 PostgreSQL")
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").startswith("test_"):
        pytest.fail("需求影响回归需要名称以 test_ 开头的隔离 PostgreSQL 测试库")
    return url


@pytest.fixture
def requirement_case():
    """共用外层事务，回滚每个用例创建的全部测试记录。"""
    url = _test_pg_url()
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    connection = engine.connect()
    transaction = connection.begin()
    factory = sessionmaker(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    with factory.begin() as db:
        db.add(User(id="member", username="member", password_hash="test"))

    def current_user():
        with factory() as db:
            return db.get(User, "member")

    def database():
        with factory() as db:
            yield db

    overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_db] = database
    client = TestClient(app)
    try:
        yield SimpleNamespace(factory=factory, client=client)
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(overrides)
        transaction.rollback()
        connection.close()
        engine.dispose()


def test_impact_snapshot_remains_consistent_when_set_is_deleted():
    """统计查询结束后并发软删，当前响应仍来自同一数据库快照。"""
    engine = create_engine(_test_pg_url(), connect_args={"connect_timeout": 3})
    factory = sessionmaker(engine, expire_on_commit=False)
    token = str(uuid4())
    base_id, target_id = f"base-{token}", f"target-{token}"
    req_id, set_id, case_id = f"req-{token}", f"set-{token}", f"case-{token}"
    changed = False
    try:
        with factory.begin() as db:
            db.add(RequirementBaseline(id=base_id, name="旧版", status="confirmed"))
            db.flush()
            db.add(RequirementBaseline(id=target_id, name="新版", status="draft", parent_id=base_id))
            db.flush()
            db.add_all([
                RequirementItem(id=req_id, baseline_id=base_id, req_no="FR-1", title="旧"),
                RequirementItem(id=f"target-req-{token}", baseline_id=target_id, req_no="FR-1", title="新"),
            ])
            db.add(CaseSet(id=set_id, name="用例集", status="generated", requirement_baseline_id=base_id))
            db.flush()
            db.add(CaseItem(id=case_id, case_set_id=set_id, strategy="正向", priority="P1", name="用例"))
            db.flush()
            db.add(CaseRequirementLink(case_set_id=set_id, case_item_id=case_id, requirement_id=req_id,
                                       verified_current=True))

        def delete_after_statistics(conn, cursor, statement, parameters, context, executemany):
            """让另一个连接在影响统计查询返回后完成软删。"""
            nonlocal changed
            if not changed and "sum(" in statement.lower() and "case_requirement_links" in statement:
                changed = True
                with engine.begin() as other:
                    other.execute(update(CaseSet).where(CaseSet.id == set_id).values(deleted_at=datetime.now(UTC)))

        event.listen(engine, "after_cursor_execute", delete_after_statistics)
        try:
            with factory() as db:
                base = db.get(RequirementBaseline, base_id)
                target = db.get(RequirementBaseline, target_id)
                before = impact_baselines(db, base, target)
                after = impact_baselines(db, base, target)
        finally:
            event.remove(engine, "after_cursor_execute", delete_after_statistics)
        assert changed
        assert (before.affected_set_count, before.affected_case_count) == (1, 1)
        assert [row.case_set_id for row in before.sets] == [set_id]
        assert [row.case_item_id for row in before.cases] == [case_id]
        assert (after.affected_set_count, after.affected_case_count) == (0, 0)
        assert not after.sets and not after.cases
    finally:
        # 只清理本测试 UUID 对应的行，绝不清空整库或删除其他数据。
        with factory.begin() as db:
            db.execute(delete(CaseRequirementLink).where(CaseRequirementLink.case_set_id == set_id))
            db.execute(delete(CaseItem).where(CaseItem.case_set_id == set_id))
            db.execute(delete(CaseSet).where(CaseSet.id == set_id))
            db.execute(delete(RequirementItem).where(RequirementItem.baseline_id.in_([base_id, target_id])))
            db.execute(delete(RequirementBaseline).where(RequirementBaseline.id == target_id))
            db.execute(delete(RequirementBaseline).where(RequirementBaseline.id == base_id))
        engine.dispose()
