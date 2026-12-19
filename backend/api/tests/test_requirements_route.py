"""需求基线与覆盖率的真实路由回归（SQLite 功能验证）。

SQLite 只验证路由、ORM 映射与事务流程，不声称覆盖 PostgreSQL 行锁或
并发语义；生产迁移仍以 Alembic 为准。
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.models import (
    AuditLog,
    CaseItem,
    CaseRequirementLink,
    CaseReviewRequest,
    CaseSet,
    RequirementBaseline,
    RequirementItem,
    User,
)

_NEEDED_MODELS = (
    User,
    CaseSet,
    CaseItem,
    CaseReviewRequest,
    RequirementBaseline,
    RequirementItem,
    CaseRequirementLink,
    AuditLog,
)


@pytest.fixture
def requirement_case():
    """建立最小 SQLite 表集合并注入登录用户与数据库会话。"""
    metadata = MetaData()
    for model in _NEEDED_MODELS:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            # SQLite 不支持 JSONB；测试只关心 JSON 结构，不改变共享 ORM。
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                # SQLite 只有 INTEGER PRIMARY KEY 才自增。
                column.type = Integer()
            # 只建最小表集合；移除指向未复制表的外键，避免建表排序失败。
            column.foreign_keys.clear()
        table.constraints = {
            constraint
            for constraint in table.constraints
            if not isinstance(constraint, ForeignKeyConstraint)
        }
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    # 逐表建表，避免 SQLAlchemy 为未复制的外键目标做拓扑排序。
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, expire_on_commit=False)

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
                    name="FR-101 手机号登录成功",
                    feature_point="FR-101",
                    expected="进入首页",
                ),
                CaseItem(
                    id="case-2",
                    case_set_id="set-1",
                    strategy="反向",
                    priority="YC",
                    module="登录",
                    name="手机号为空提示",
                    feature_point="手机号为空",
                    expected="提示请输入手机号",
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
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)
        engine.dispose()


def test_requirement_baseline_create_confirm_and_coverage(requirement_case):
    """创建 → 确认 → 绑定 → 自动候选 → 人工关联 → 覆盖率全链路。"""
    client = requirement_case.client

    created = client.post(
        "/api/requirement-baselines",
        json={
            "name": "登录需求 V1",
            "source_text": """
### 4.1 登录
| FR-101 | 支持手机号加密码登录 | P0 | 登录 |
| FR-102 | 手机号为空时提示 | P1 | 登录 |
""",
        },
    )
    assert created.status_code == 201, created.text
    baseline = created.json()
    assert baseline["status"] == "draft"
    assert baseline["requirement_count"] == 2
    assert [item["req_no"] for item in baseline["requirements"]] == ["FR-101", "FR-102"]
    baseline_id = baseline["id"]
    requirement_id = baseline["requirements"][0]["id"]

    # 草稿基线不能直接绑定。
    blocked = client.post(
        "/api/case-sets/set-1/requirement-baseline", json={"baseline_id": baseline_id}
    )
    assert blocked.status_code == 400
    assert blocked.json()["code"] == "VALIDATION"

    confirmed = client.post(f"/api/requirement-baselines/{baseline_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"

    bound = client.post(
        "/api/case-sets/set-1/requirement-baseline", json={"baseline_id": baseline_id}
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["coverage_percent"] == 0.0
    assert bound.json()["uncovered"][0]["req_no"] == "FR-101"

    auto = client.post(
        "/api/case-sets/set-1/requirements/auto-link",
        json={"baseline_id": baseline_id, "threshold": 0.3},
    )
    assert auto.status_code == 200, auto.text
    candidates = auto.json()["links"]
    assert any(link["case_item_id"] == "case-1" and link["confidence"] == 1.0 for link in candidates)

    linked = client.post(
        "/api/case-sets/set-1/requirements/link",
        json={
            "baseline_id": baseline_id,
            "expected_revision": bound.json()["case_revision"],
            "links": [{"case_item_id": "case-1", "requirement_ids": [requirement_id]}],
        },
    )
    assert linked.status_code == 200, linked.text

    coverage = client.get("/api/case-sets/set-1/coverage")
    assert coverage.status_code == 200, coverage.text
    body = coverage.json()
    assert body["total"] == 2
    assert body["covered"] == 1
    assert body["coverage_percent"] == 50.0
    assert body["p0_total"] == 1
    assert body["p0_percent"] == 100.0
    assert body["linked_case_count"] == 1
    assert body["unlinked_case_count"] == 1


@pytest.mark.parametrize("mode", ["off", "audit", "enforce"])
@pytest.mark.parametrize(
    ("role", "state"),
    [
        ("member", "expired"),
        ("owner", "expired"),
        ("owner", "confirmed"),
        ("admin", "confirmed"),
        ("admin", "cancelled"),
    ],
)
def test_closed_set_keeps_baseline_and_links(requirement_case, monkeypatch, mode, role, state):
    """角色灰度不能放宽生命周期，换绑、替换关联及复核均不得改写历史证据。"""
    monkeypatch.setattr(settings, "role_enforcement_mode", mode)
    with requirement_case.factory.begin() as db:
        db.get(User, "member").role = role
        target = db.get(CaseSet, "set-1")
        if state == "expired":
            target.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        else:
            target.status = state
        for key in ("old", "new"):
            db.add(RequirementBaseline(id=key, name=key, status="confirmed"))
        db.add(RequirementItem(id="req", baseline_id="old", req_no="FR-1", title="登录"))
        target.requirement_baseline_id = "old"
        db.add(CaseRequirementLink(
            id="link", case_set_id="set-1", case_item_id="case-1",
            requirement_id="req", verified_current=False,
        ))

    client = requirement_case.client
    url = "/api/case-sets/set-1"
    for case_id, reverify in (("case-2", False), ("case-1", True)):
        response = client.post(url + "/requirements/link", json={
            "baseline_id": "old", "expected_revision": 0, "reverify_only": reverify,
            "links": [{"case_item_id": case_id, "requirement_ids": ["req"]}],
        })
        assert response.status_code == 400
    result = client.post(url + "/requirement-baseline", json={"baseline_id": "new"})
    assert result.status_code == 400
    with requirement_case.factory() as db:
        assert db.get(CaseSet, "set-1").requirement_baseline_id == "old"
        row = db.query(CaseRequirementLink).one()
        assert (row.id, row.case_item_id, row.requirement_id) == ("link", "case-1", "req")
        assert row.verified_current is False
        assert db.query(AuditLog).count() == 0


def test_requirement_link_rejects_duplicate_case_entries(requirement_case):
    """同一用例重复出现在关联请求时拒绝，避免同事务合并两组关联或撞唯一键。"""
    client = requirement_case.client
    created = client.post(
        "/api/requirement-baselines",
        json={
            "name": "登录需求",
            "source_text": "### 4.1 登录\n| FR-101 | 支持登录 | P0 | 登录 |\n| FR-102 | 错误提示 | P1 | 登录 |\n",
        },
    )
    assert created.status_code == 201, created.text
    baseline = created.json()
    baseline_id = baseline["id"]
    req_ids = [item["id"] for item in baseline["requirements"]]
    assert client.post(f"/api/requirement-baselines/{baseline_id}/confirm").status_code == 200
    bound = client.post(
        "/api/case-sets/set-1/requirement-baseline", json={"baseline_id": baseline_id}
    )
    assert bound.status_code == 200, bound.text
    revision = bound.json()["case_revision"]

    duplicate = client.post(
        "/api/case-sets/set-1/requirements/link",
        json={
            "baseline_id": baseline_id,
            "expected_revision": revision,
            "links": [
                {"case_item_id": "case-1", "requirement_ids": [req_ids[0]]},
                {"case_item_id": "case-1", "requirement_ids": [req_ids[1]]},
            ],
        },
    )
    assert duplicate.status_code == 400, duplicate.text
    assert duplicate.json()["code"] == "VALIDATION"
    with requirement_case.factory() as db:
        assert db.query(CaseRequirementLink).count() == 0

    # 正常批量替换仍一次删除旧关联并写入全部用例的新关联。
    ok = client.post(
        "/api/case-sets/set-1/requirements/link",
        json={
            "baseline_id": baseline_id,
            "expected_revision": revision,
            "links": [
                {"case_item_id": "case-1", "requirement_ids": [req_ids[0]]},
                {"case_item_id": "case-2", "requirement_ids": [req_ids[1]]},
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    coverage = client.get("/api/case-sets/set-1/coverage").json()
    assert coverage["covered"] == 2 and coverage["coverage_percent"] == 100.0


def test_requirement_baseline_rejects_text_without_numbers(requirement_case):
    """没有编号时不创建空基线，避免覆盖率分母为 0 的假象。"""
    response = requirement_case.client.post(
        "/api/requirement-baselines",
        json={"name": "无编号需求", "source_text": "用户应该可以登录。"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION"


def test_requirement_coverage_requires_binding(requirement_case):
    """未绑定基线时明确拒绝，不返回 0% 冒充无缺口。"""
    response = requirement_case.client.get("/api/case-sets/set-1/coverage")
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION"


def test_requirement_version_diff_and_impact(requirement_case):
    """从已确认基线派生新版本，分析差异与受影响用例。"""
    client = requirement_case.client
    created = client.post(
        "/api/requirement-baselines",
        json={
            "name": "登录需求 V1",
            "source_text": """
### 4.1 登录
| FR-101 | 支持手机号加密码登录 | P0 | 登录 |
| FR-102 | 手机号为空时提示 | P1 | 登录 |
""",
        },
    )
    assert created.status_code == 201, created.text
    base = created.json()
    base_id = base["id"]
    req_101 = base["requirements"][0]["id"]
    assert client.post(f"/api/requirement-baselines/{base_id}/confirm").status_code == 200
    assert client.post(
        "/api/case-sets/set-1/requirement-baseline", json={"baseline_id": base_id}
    ).status_code == 200
    assert client.post(
        "/api/case-sets/set-1/requirements/link",
        json={
            "baseline_id": base_id,
            "expected_revision": 0,
            "links": [{"case_item_id": "case-1", "requirement_ids": [req_101]}],
        },
    ).status_code == 200

    version = client.post(
        f"/api/requirement-baselines/{base_id}/versions",
        json={
            "name": "登录需求 V2",
            "source_text": """
### 4.1 登录
| FR-101 | 支持手机号加密码或验证码登录 | P0 | 登录 |
| FR-103 | 支持图形验证码 | P1 | 登录 |
""",
        },
    )
    assert version.status_code == 201, version.text
    target = version.json()
    target_id = target["id"]
    assert target["parent_id"] == base_id
    assert target["status"] == "draft"
    assert [item["req_no"] for item in target["requirements"]] == ["FR-101", "FR-103"]

    diff = client.get(f"/api/requirement-baselines/{target_id}/diff")
    assert diff.status_code == 200, diff.text
    body = diff.json()
    assert body["base_id"] == base_id
    assert body["added_count"] == 1
    assert body["removed_count"] == 1
    assert body["changed_count"] == 1
    assert body["removed"][0]["req_no"] == "FR-102"
    assert body["changed"][0]["req_no"] == "FR-101"

    impact = client.get(f"/api/requirement-baselines/{target_id}/impact")
    assert impact.status_code == 200, impact.text
    report = impact.json()
    assert report["affected_set_count"] == 1
    assert report["affected_case_count"] == 1
    assert report["sets"][0]["case_set_id"] == "set-1"
    assert report["cases"][0]["case_item_id"] == "case-1"
    assert report["cases"][0]["change_type"] == "changed"

    # 草稿版本不能作为新版本的父级；必须先确认。
    draft_child = client.post(
        f"/api/requirement-baselines/{target_id}/versions",
        json={"name": "V3", "source_text": "| FR-101 | 登录 | P0 | 登录 |"},
    )
    assert draft_child.status_code == 400

    assert client.post(f"/api/requirement-baselines/{target_id}/confirm").status_code == 200
    confirmed_child = client.post(
        f"/api/requirement-baselines/{target_id}/versions",
        json={"name": "V3", "source_text": "| FR-101 | 登录 | P0 | 登录 |"},
    )
    assert confirmed_child.status_code == 201


def _seed_impact_versions(db):
    """准备一条修改、一条删除和一条新增需求。"""
    db.add(RequirementBaseline(id="impact-base", name="旧版", status="confirmed"))
    db.flush()
    db.add(RequirementBaseline(id="impact-target", name="新版", status="draft", parent_id="impact-base"))
    db.flush()
    db.add_all([
        RequirementItem(id="impact-req-1", baseline_id="impact-base", req_no="FR-1", title="原内容"),
        RequirementItem(id="impact-req-2", baseline_id="impact-base", req_no="FR-2", title="被删除"),
        RequirementItem(id="impact-req-new-1", baseline_id="impact-target", req_no="FR-1", title="新内容"),
        RequirementItem(id="impact-req-new-3", baseline_id="impact-target", req_no="FR-3", title="新增"),
    ])
    db.flush()


def _impact_set(index, *, created_at, deleted_at=None):
    """创建已绑定旧基线的合成用例集。"""
    return CaseSet(
        id=f"impact-set-{index:04d}",
        name=f"用例集 {index}",
        status="generated",
        requirement_baseline_id="impact-base",
        created_at=created_at,
        deleted_at=deleted_at,
    )


def _impact_item(index, set_id):
    """创建可关联的合成用例。"""
    return CaseItem(
        id=f"impact-case-{index:04d}", case_set_id=set_id,
        strategy="正向", priority="P1", name=f"用例 {index}",
    )


def test_impact_counts_unique_cases_across_all_sets_and_retains_reasons(requirement_case):
    """最老的第 101 个集合也要检查，同一用例的不同原因不能重复计数。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        _seed_impact_versions(db)
        db.add_all(_impact_set(i, created_at=timestamp + timedelta(seconds=i)) for i in range(101))
        db.add(_impact_set(101, created_at=timestamp + timedelta(seconds=102), deleted_at=timestamp))
        db.flush()
        db.add_all([_impact_item(0, "impact-set-0000"), _impact_item(101, "impact-set-0101")])
        db.flush()
        db.add_all([
            CaseRequirementLink(case_set_id="impact-set-0000", case_item_id="impact-case-0000", requirement_id="impact-req-1", verified_current=True),
            CaseRequirementLink(case_set_id="impact-set-0000", case_item_id="impact-case-0000", requirement_id="impact-req-2", verified_current=True),
            CaseRequirementLink(case_set_id="impact-set-0101", case_item_id="impact-case-0101", requirement_id="impact-req-1", verified_current=True),
        ])

    response = requirement_case.client.get("/api/requirement-baselines/impact-target/impact")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["affected_set_count"] == 1
    assert report["affected_case_count"] == 1
    assert report["sets"][0]["affected_cases"] == 1
    assert {(row["req_no"], row["change_type"]) for row in report["cases"]} == {
        ("FR-1", "changed"), ("FR-2", "removed")
    }
    assert report["diff"]["added_count"] == 1
    assert report["truncated"] is False


def test_impact_exposes_case_context_and_review_eligibility(requirement_case):
    """影响清单带精简用例定位信息；只有可编辑且无在途评审的草稿可一键发起复核。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        _seed_impact_versions(db)
        first = _impact_set(0, created_at=timestamp)
        first.revision = 4
        second = _impact_set(1, created_at=timestamp + timedelta(seconds=1))
        second.revision = 2
        third = _impact_set(2, created_at=timestamp + timedelta(seconds=2))
        third.status = "confirmed"
        third.revision = 7
        third.review_state = "approved"
        fourth = _impact_set(3, created_at=timestamp + timedelta(seconds=3))
        fourth.revision = 5
        fourth.expires_at = datetime(2025, 1, 1, tzinfo=UTC)
        db.add_all([first, second, third, fourth])
        db.flush()
        cases = [
            _impact_item(i, case_set.id)
            for i, case_set in enumerate((first, second, third, fourth))
        ]
        cases[0].module = "退款"
        cases[0].submodule = "关闭"
        cases[0].feature_point = "FR-1 原状态"
        cases[0].priority = "P0"
        db.add_all(cases)
        db.flush()
        db.add_all(
            CaseRequirementLink(
                case_set_id=case_set.id,
                case_item_id=case_item.id,
                requirement_id="impact-req-1",
                verified_current=True,
            )
            for case_set, case_item in zip((first, second, third, fourth), cases, strict=True)
        )
        db.add(
            CaseReviewRequest(
                id="impact-active-review",
                case_set_id=second.id,
                status="pending",
                revision=second.revision,
                created_by="member",
            )
        )

    report = requirement_case.client.get("/api/requirement-baselines/impact-target/impact").json()
    sets = {row["case_set_id"]: row for row in report["sets"]}
    assert sets["impact-set-0000"] == {
        "case_set_id": "impact-set-0000",
        "name": "用例集 0",
        "status": "generated",
        "affected_cases": 1,
        "revision": 4,
        "review_state": "draft",
        "expires_at": None,
        "active_review_request_id": None,
        "can_request_review": True,
    }
    assert sets["impact-set-0001"]["active_review_request_id"] == "impact-active-review"
    assert sets["impact-set-0001"]["can_request_review"] is False
    assert sets["impact-set-0002"]["status"] == "confirmed"
    assert sets["impact-set-0002"]["can_request_review"] is False
    assert sets["impact-set-0003"]["status"] == "generated"
    assert sets["impact-set-0003"]["can_request_review"] is False

    cases_by_set = {row["case_set_id"]: row for row in report["cases"]}
    row = cases_by_set["impact-set-0000"]
    assert row["case_name"] == "用例 0"
    assert (row["module"], row["submodule"], row["feature_point"], row["priority"]) == (
        "退款",
        "关闭",
        "FR-1 原状态",
        "P0",
    )


@pytest.mark.parametrize("count", [99, 100, 101])
def test_impact_set_limit_is_reported_only_when_exceeded(requirement_case, count):
    """集合总数全量计数，相同时间按稳定 ID 排序，超过上限才截断。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        _seed_impact_versions(db)
        sets = [_impact_set(i, created_at=timestamp) for i in range(count)]
        db.add_all(sets)
        db.flush()
        cases = [_impact_item(i, case_set.id) for i, case_set in enumerate(sets)]
        db.add_all(cases)
        db.flush()
        db.add_all(CaseRequirementLink(
            case_set_id=case_set.id, case_item_id=case.id, requirement_id="impact-req-1", verified_current=True
        ) for case_set, case in zip(sets, cases, strict=True))

    report = requirement_case.client.get("/api/requirement-baselines/impact-target/impact").json()
    assert report["affected_set_count"] == count
    assert report["affected_case_count"] == count
    assert len(report["sets"]) == min(count, 100)
    assert report["truncated"] is (count > 100)
    assert [row["case_set_id"] for row in report["sets"]] == sorted(
        row["case_set_id"] for row in report["sets"]
    )


@pytest.mark.parametrize("count", [999, 1000, 1001])
def test_impact_case_detail_limit_is_reported_only_when_exceeded(requirement_case, count):
    """恰好 1000 条不是截断；超出时仍返回完整总数。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        _seed_impact_versions(db)
        case_set = _impact_set(0, created_at=timestamp)
        db.add(case_set)
        db.flush()
        cases = [_impact_item(i, case_set.id) for i in range(count)]
        db.add_all(cases)
        db.flush()
        db.add_all(CaseRequirementLink(
            case_set_id=case_set.id, case_item_id=case.id, requirement_id="impact-req-1",
            created_at=timestamp, id=f"impact-link-{i:04d}", verified_current=True,
        ) for i, case in enumerate(cases))

    report = requirement_case.client.get("/api/requirement-baselines/impact-target/impact").json()
    assert report["affected_set_count"] == 1
    assert report["affected_case_count"] == count
    assert report["sets"][0]["affected_cases"] == count
    assert len(report["cases"]) == min(count, 1000)
    assert report["truncated"] is (count > 1000)
    assert [row["case_item_id"] for row in report["cases"]] == sorted(
        row["case_item_id"] for row in report["cases"]
    )


def test_impact_uses_changes_beyond_diff_display_limit(requirement_case):
    """差异展示截断时仍分析第 501 条需求的关联。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        db.add(RequirementBaseline(id="impact-base", name="旧版", status="confirmed"))
        db.flush()
        db.add(RequirementBaseline(id="impact-target", name="新版", status="draft", parent_id="impact-base"))
        db.flush()
        for i in range(501):
            db.add_all([
                RequirementItem(id=f"old-{i}", baseline_id="impact-base", req_no=f"FR-{i}", title="旧", sort_order=i),
                RequirementItem(id=f"new-{i}", baseline_id="impact-target", req_no=f"FR-{i}", title="新", sort_order=i),
            ])
        db.flush()
        case_set = _impact_set(0, created_at=timestamp)
        case = _impact_item(0, case_set.id)
        db.add(case_set)
        db.flush()
        db.add(case)
        db.flush()
        db.add(CaseRequirementLink(case_set_id=case_set.id, case_item_id=case.id, requirement_id="old-500",
                                   verified_current=True))

    report = requirement_case.client.get("/api/requirement-baselines/impact-target/impact").json()
    assert report["diff"]["truncated"] is True
    assert report["diff"]["changed_count"] == 501
    assert report["affected_case_count"] == 1
    assert report["cases"][0]["req_no"] == "FR-500"


def test_impact_ignores_cross_set_inconsistent_link(requirement_case):
    """异常关联指向其他集合的用例时不得计入影响。"""
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with requirement_case.factory.begin() as db:
        _seed_impact_versions(db)
        db.add_all([_impact_set(0, created_at=timestamp), _impact_set(1, created_at=timestamp)])
        db.flush()
        db.add(_impact_item(1, "impact-set-0001"))
        db.flush()
        db.add(CaseRequirementLink(
            case_set_id="impact-set-0000", case_item_id="impact-case-0001", requirement_id="impact-req-1",
            verified_current=True,
        ))

    report = requirement_case.client.get("/api/requirement-baselines/impact-target/impact").json()
    assert report["affected_set_count"] == 0
    assert report["affected_case_count"] == 0
    assert report["cases"] == []
    assert report["truncated"] is False
