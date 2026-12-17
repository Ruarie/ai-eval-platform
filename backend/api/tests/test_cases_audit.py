"""用例工作台缺陷回归：真实 ORM 覆盖来源权限、终态、映射及保存契约。"""

import asyncio
import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import JSON, BigInteger, Integer, MetaData, create_engine, event, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import case_review_service
from app.db import get_db
from app.deps import get_current_user
from app.errors import AppError, ErrorCode
from app.harness.execution.task_tools import cancel_task_safe
from app.models import (
    AuditLog,
    CaseAdoptionReceipt,
    CaseAiJob,
    CaseFolder,
    CaseItem,
    CaseRequirementLink,
    CaseReviewComment,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSet,
    CaseSetVersion,
    Dataset,
    DatasetFolder,
    DatasetRow,
    Notification,
    RequirementBaseline,
    RequirementItem,
    StoredFile,
    Task,
    TaskEvent,
    User,
    utcnow,
)
from app.routers import case_reviews, requirements
from app.routers import cases as routes
from app.routers import datasets as dataset_routes
from app.routers import tasks as task_routes
from app.schemas import (
    CaseAiCompareIn,
    CaseAiFillIn,
    CaseAiGenerateIn,
    CaseAiReviewIn,
    CaseCancelIn,
    CaseConfirmIn,
    CaseCoverageIn,
    CaseMapIn,
    CaseRequirementLinkIn,
    CaseReviewCommentIn,
    CaseReviewDecisionIn,
    CaseReviewRequestIn,
    CaseReviewWithdrawIn,
    CaseSetFromCandidatesIn,
    CaseSetUpdate,
    CasesPayload,
    CaseVersionCreateIn,
    DatasetUpdate,
)


@pytest.fixture
def cases_db():
    """仅在内存库复制相关 DDL；保留 ORM 行为与事务，适配 JSONB 和自增主键。"""
    metadata = MetaData()
    pending = [model.__table__ for model in (
        User, CaseFolder, CaseSet, CaseItem, CaseAiJob, CaseAdoptionReceipt, CaseReviewRun, CaseReviewRequest,
        Task, TaskEvent, Dataset, DatasetRow, StoredFile, AuditLog, Notification, CaseSetVersion,
        CaseRequirementLink, CaseReviewComment,
    )]
    while pending:
        table = pending.pop()
        if table.name in metadata.tables:
            continue
        copied = table.to_metadata(metadata)
        for column in copied.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif column.primary_key and isinstance(column.type, BigInteger):
                column.type = Integer()
        for index in copied.indexes:
            condition = index.dialect_options["postgresql"].get("where")
            if condition is not None:
                index.dialect_options["sqlite"]["where"] = condition
        pending.extend(foreign.column.table for foreign in table.foreign_keys)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata.create_all(engine)
    try:
        with sessionmaker(engine, autoflush=False)() as db:
            db.add_all([
                User(id="owner", username="owner", password_hash="fake"),
                User(id="other", username="other", password_hash="fake"),
            ])
            db.add(CaseSet(id="set", name="需求用例", created_by="owner"))
            db.commit()
            yield db
    finally:
        engine.dispose()


def _actor():
    """返回固定测试成员，避免读取真实登录状态。"""
    return SimpleNamespace(id="owner")


def _request():
    """审计测试不包含真实客户端地址。"""
    return SimpleNamespace(client=None)


def _add_case(db, case_id="case", **overrides):
    """插入真实用例，缺省为完整的核心正向样本。"""
    row = CaseItem(**{
        "id": case_id, "case_set_id": "set", "name": case_id,
        "strategy": "正向", "priority": "HX", "steps": "1. 打开页面\n2. 提交有效数据",
        "expected": "进入成功页", **overrides,
    })
    db.add(row)
    db.commit()
    return row


@pytest.fixture
def quality_draft(cases_db, monkeypatch):
    """建立完整草稿，保留真实门禁 ORM；版本/资产物化不属于这些失败路径探针。"""
    _add_case(cases_db)
    monkeypatch.setattr(routes, "create_version", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "materialize_case_set", lambda *args, **kwargs: None)
    return cases_db


def test_restore_keeps_requirement_gate_but_never_reuses_score_or_changes_original_task(cases_db, monkeypatch):
    """恢复草稿须核对同一生成需求；原集合已有的评审仅留在原历史。"""
    db = cases_db
    task = _waiting_task(db)
    task.config = {"case_source": {"text": "| FR-101 | 提交 | P0 |\n| FR-204 | 撤回 | P0 |"},
                   "strategy_weights": {"positive": 100}, "max_cases": 1}
    original = db.get(CaseSet, "set")
    original.checks = [{"kind": "ai_review", "revision": 0, "score": 90, "verdict": "pass", "case_count": 1}]
    task.status = "cancelled"
    _add_case(db, name="提交成功", feature_point="FR-101 提交", expected="已提交")
    version = case_review_service.create_version(db, original, user_id="owner")
    db.commit()
    restored_id = case_reviews.restore_case_version("set", 1, _request(), db, _actor()).case_set_id
    restored = db.get(CaseSet, restored_id)
    assert restored.task_id is None and not restored.checks
    assert version.snapshot["checks"][0]["score"] == 90
    preview = routes._prepare_review_payload(restored_id, CaseAiReviewIn(), db, _actor())
    assert preview["source_kind"] == "generation" and "FR-204" in preview["source_text"]

    # 旧代码创建的恢复稿也不得展示本集合没有实际记录的评分。
    restored.checks = version.snapshot["checks"]
    db.commit()
    assert routes.get_case_set(restored_id, db, _actor()).checks == []
    with pytest.raises(AppError, match="FR-204"):
        routes.confirm_case_set(restored_id, CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    monkeypatch.setattr(routes, "materialize_case_set", lambda *args, **kwargs: None)
    confirmed = routes.confirm_case_set(
        restored_id, CaseConfirmIn(ok=True, expected_revision=0, p0_waiver_reason="人工确认暂缓撤回"),
        _request(), db, _actor(),
    )
    assert confirmed.status == "confirmed" and task.status == "cancelled"
    assert case_reviews._workspace(db, confirmed).confirmation_method == "direct"


def test_restored_unreadable_source_cannot_be_treated_as_manual_draft(cases_db):
    """恢复回执仍在但任务原文缺失时，明确阻断入库与默认 AI 评审。"""
    db = cases_db
    task = _waiting_task(db)
    _add_case(db)
    case_review_service.create_version(db, db.get(CaseSet, "set"), user_id="owner")
    db.commit()
    restored_id = case_reviews.restore_case_version("set", 1, _request(), db, _actor()).case_set_id
    task.config = {"case_source": {"file_id": "removed"}}
    db.commit()
    with pytest.raises(AppError):
        routes._prepare_review_payload(restored_id, CaseAiReviewIn(), db, _actor())
    with pytest.raises(AppError):
        routes.confirm_case_set(restored_id, CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())


def test_coverage_edits_require_reverification_and_keep_reordering_valid(cases_db):
    """使用真实保存和覆盖计算核对排序、内容修改、旧修订、历史关联与人工复核。"""
    db = cases_db
    _add_case(db, feature_point="FR-101 登录")
    _add_case(db, case_id="second")
    baseline = RequirementBaseline(id="baseline", name="登录", status="confirmed")
    db.add(baseline)
    db.add(RequirementItem(id="req", baseline_id="baseline", req_no="FR-101", title="登录", priority="P0"))
    case_set = db.get(CaseSet, "set")
    case_set.requirement_baseline_id = baseline.id
    db.add(CaseRequirementLink(case_set_id="set", case_item_id="case", requirement_id="req"))
    db.commit()
    initial = requirements._coverage_for(db, case_set, baseline)
    assert initial.p0_covered == 0 and initial.requirements[0].stale_case_ids == ["case"]
    payload = {"baseline_id": "baseline", "links": [{"case_item_id": "case", "requirement_ids": ["req"]}]}
    requirements.link_case_requirements(
        "set", CaseRequirementLinkIn(expected_revision=0, **payload), _request(), db, _actor(),
    )
    saved = [routes._case_to_item(db.get(CaseItem, uid)) for uid in ("second", "case")]
    routes.save_cases("set", CasesPayload(expected_revision=0, cases=saved), db, _actor())
    assert requirements._coverage_for(db, case_set, baseline).p0_covered == 1
    saved[-1].update(name="退款", feature_point="退款", steps="选择订单后退款", expected="完成退款")
    routes.save_cases("set", CasesPayload(expected_revision=1, cases=saved), db, _actor())
    coverage = requirements._coverage_for(db, case_set, baseline)
    assert coverage.case_revision == 2 and coverage.p0_covered == 0
    assert coverage.requirements[0].stale_case_ids == ["case"]
    assert coverage.requirements[0].case_names == []
    assert coverage.requirements[0].stale_case_names == ["退款"]
    with pytest.raises(AppError, match="用例正文已变更"):
        requirements.link_case_requirements(
            "set", CaseRequirementLinkIn(expected_revision=1, **payload), _request(), db, _actor(),
        )
    untouched = CaseRequirementLink(case_set_id="set", case_item_id="second", requirement_id="req")
    db.add(untouched)
    db.commit()
    requirements.link_case_requirements(
        "set", CaseRequirementLinkIn(
            expected_revision=2, reverify_only=True, baseline_id="baseline",
            links=[{"case_item_id": "second", "requirement_ids": ["req"]}],
        ), _request(), db, _actor(),
    )
    checked = requirements._coverage_for(db, case_set, baseline)
    assert checked.requirements[0].case_ids == ["second"]
    assert checked.requirements[0].stale_case_ids == ["case"]


def test_page_draft_can_select_confirmed_baseline_without_inheriting_navigation_source(cases_db):
    """候选导航作业不提供需求证据，只有显式选择的已确认基线进入评审。"""
    db = cases_db
    db.add(CaseAiJob(id="generate", user_id="owner", kind="generate", status="succeeded",
                     payload={"source_text": "未经选择的原文"}, result={}))
    db.add(RequirementBaseline(id="baseline", name="校对基线", status="draft"))
    db.add(RequirementItem(id="req", baseline_id="baseline", req_no="FR-100", title="可使用的需求"))
    db.commit()
    created = routes.create_case_set_from_candidates(
        CaseSetFromCandidatesIn(name="采纳草稿", source_job_id="generate", cases=[{
            "name": "校对", "strategy": "正向", "priority": "HX", "steps": "执行", "expected": "成功",
        }]),
        _request(), db, _actor(),
    )
    default = routes._prepare_review_payload(created.id, CaseAiReviewIn(), db, _actor())
    assert default["source_kind"] == "structure" and not default["source_text"]
    request = CaseAiReviewIn(source_baseline_id="baseline")
    with pytest.raises(AppError, match="只能选择已确认"):
        routes._prepare_review_payload(created.id, request, db, _actor())
    db.get(RequirementBaseline, "baseline").status = "confirmed"
    db.commit()
    prepared = routes._prepare_review_payload(created.id, request, db, _actor())
    assert prepared["source_kind"] == "baseline" and "FR-100" in prepared["source_text"]
    assert "未经选择" not in prepared["source_text"] and prepared["source_baseline_id"] == "baseline"
    assert db.get(CaseSet, created.id).requirement_baseline_id is None


def test_confirm_blocks_changes_requested_review(quality_draft):
    """评审人要求修改后，作者不能直接确认入库并覆盖评审结论。"""
    db = quality_draft
    db.get(CaseSet, "set").review_state = "changes_requested"
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set(
            "set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor()
        )
    assert error.value.code == ErrorCode.VALIDATION
    assert "评审要求修改" in error.value.message
    assert db.get(CaseSet, "set").status == "generated"


def test_confirm_blocks_outstanding_objection_even_when_state_is_reviewing(quality_draft):
    """新请求不应掩盖之前仍未解决的修改意见。"""
    db = quality_draft
    db.get(CaseSet, "set").review_state = "reviewing"
    db.add(CaseReviewRequest(case_set_id="set", status="changes_requested", revision=0,
                             decision_note="补充边界", created_by="owner"))
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert db.get(CaseSet, "set").status == "generated"


def test_confirm_requires_pending_manual_review_to_finish_or_be_withdrawn(quality_draft):
    """已发起的人工评审不能被直接确认悄然取消。"""
    db = quality_draft
    db.get(CaseSet, "set").review_state = "reviewing"
    db.add(CaseReviewRequest(case_set_id="set", status="pending", revision=0, created_by="owner"))
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert db.query(CaseReviewRequest).one().status == "pending"


@pytest.mark.parametrize("operation", ["save", "import", "columns"])
def test_content_edit_invalidates_approved_review_and_pending_request(quality_draft, operation):
    """保存、导入和列定义变化后不再显示旧通过，关闭旧请求并记审计。"""
    db = quality_draft
    case_set = db.get(CaseSet, "set")
    case_set.review_state = "approved"
    pending = CaseReviewRequest(case_set_id="set", status="pending", revision=0, created_by="owner")
    db.add(pending)
    db.commit()
    row = {"id": "case", "name": "新正文", "strategy": "正向", "priority": "HX",
           "steps": "1. 填写完整数据\n2. 点击登录", "expected": "进入工作台"}
    if operation == "save":
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[row]), db, _actor())
    elif operation == "import":
        routes._write_imported_cases(db, case_set, [row], "xlsx", 0, "replace", "修改.xlsx", _request(), _actor())
        db.commit()
    else:
        routes.update_case_set("set", CaseSetUpdate(expected_revision=0, column_schema=[]), _request(), db, _actor())
    assert case_set.revision == 1 and case_set.review_state == "draft"
    assert pending.status == "cancelled"
    assert db.query(AuditLog).filter(AuditLog.action == "case_review_invalidated").count() == 1


def test_rename_does_not_invalidate_review(quality_draft):
    """仅改集合名称不使正文评审过期。"""
    db = quality_draft
    case_set = db.get(CaseSet, "set")
    case_set.review_state = "approved"
    db.commit()
    routes.update_case_set("set", CaseSetUpdate(name="新的集合名"), _request(), db, _actor())
    assert case_set.revision == 0 and case_set.review_state == "approved"


def test_ai_review_same_revision_deduplicates_without_exposing_foreign_job(cases_db):
    """同一修订只保留一个在途评审，其他成员不能取得其个人作业编号。"""
    _add_case(cases_db)
    owner = _actor()
    first = routes.ai_review_case_set("set", CaseAiReviewIn(), cases_db, owner)
    repeated = routes.ai_review_case_set("set", CaseAiReviewIn(), cases_db, owner)
    other = routes.ai_review_case_set("set", CaseAiReviewIn(), cases_db, SimpleNamespace(id="other"))
    assert repeated["job_id"] == first["job_id"]
    assert other == {"status": "in_progress"}
    assert cases_db.query(CaseAiJob).count() == 1


def test_confirm_blocks_current_inflight_ai_review(quality_draft):
    """当前修订已请求 AI 评审时，评审未结束不能先确认入库。"""
    db = quality_draft
    db.add(CaseAiJob(user_id="owner", kind="review", status="queued", payload={"case_set_id": "set", "revision": 0}))
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert db.get(CaseSet, "set").status == "generated"


@pytest.mark.parametrize("status", ["confirmed", "cancelled"])
def test_ended_case_set_cannot_enqueue_ai_review(cases_db, status):
    """结束状态不能发起将用于入库的 AI 评审。"""
    _add_case(cases_db)
    cases_db.get(CaseSet, "set").status = status
    cases_db.commit()
    with pytest.raises(AppError) as error:
        routes.ai_review_case_set("set", CaseAiReviewIn(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.query(CaseAiJob).count() == 0


@pytest.mark.parametrize("field,value", [("name", " "), ("steps", ""), ("expected", " "), ("test_type", "待澄清")])
def test_confirm_blocks_incomplete_actual_rows_even_with_waiver(quality_draft, field, value):
    """前端待补全标记、计数与 P0 豁免都不能覆盖实际正文缺项。"""
    db = quality_draft
    item = db.get(CaseItem, "case")
    setattr(item, field, value)
    item.pending_complete = False
    db.get(CaseSet, "set").generated_count = 100
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0, p0_waiver_reason="人工范围豁免"),
                                _request(), db, _actor())
    assert error.value.code == ErrorCode.VALIDATION and "cases" in error.value.fields
    assert db.get(CaseSet, "set").status == "generated"


@pytest.mark.parametrize("verdict,score", [("needs_fix", 65), ("reject", 20), ("pass", 79), ("reject", 95)])
def test_confirm_blocks_failed_current_revision_ai_review(quality_draft, verdict, score):
    """分数和 verdict 都必须达标，当前版本失败评审不能直接入库。"""
    db = quality_draft
    db.get(CaseSet, "set").checks = [{"kind": "ai_review", "revision": 0, "verdict": verdict, "score": score}]
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert error.value.code == ErrorCode.VALIDATION and "ai_review" in error.value.fields
    assert db.get(CaseSet, "set").status == "generated"


def test_confirm_accepts_current_pass_and_counts_actual_rows(quality_draft):
    """有效当前评审允许确认，历史 generated_count 偏差按真实条数修正。"""
    db = quality_draft
    case_set = db.get(CaseSet, "set")
    case_set.checks = [{"kind": "ai_review", "revision": 0, "verdict": "pass", "score": 80, "case_count": 1}]
    case_set.generated_count = 0
    db.commit()
    confirmed = routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert confirmed.status == "confirmed" and confirmed.confirmed_count == confirmed.generated_count == 1


@pytest.mark.parametrize("operation", ["save", "import", "columns"])
def test_edit_preserves_failed_review_as_stale_and_requires_rereview(quality_draft, operation):
    """保存、替换导入和列修改均保留失败评审，不能借重算 checks 逃过门禁。"""
    db = quality_draft
    case_set = db.get(CaseSet, "set")
    failed = {"kind": "ai_review", "revision": 0, "verdict": "needs_fix", "score": 65}
    case_set.checks = [failed]
    db.commit()
    row = {"id": "case", "name": "已修复登录", "strategy": "正向", "priority": "HX",
           "steps": "1. 填写完整数据\n2. 点击登录", "expected": "进入工作台"}
    if operation == "save":
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[row]), db, _actor())
    elif operation == "import":
        routes._write_imported_cases(db, case_set, [row], "xlsx", 0, "replace", "修复.xlsx", _request(), _actor())
        db.commit()
    else:
        routes.update_case_set("set", CaseSetUpdate(expected_revision=0, column_schema=[]), _request(), db, _actor())
    assert case_set.revision == 1 and failed in case_set.checks
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=1), _request(), db, _actor())
    assert "过期" in error.value.message and "ai_review" in error.value.fields
    case_set.checks = [{"kind": "ai_review", "revision": 1, "verdict": "pass", "score": 90, "case_count": 1}]
    db.commit()
    assert routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=1), _request(), db, _actor()).status == "confirmed"


def test_review_history_cannot_be_bypassed_by_clearing_checks(quality_draft):
    """历史评审存在但兼容 checks 丢失时，必须重新评审而非当成从未评审。"""
    db = quality_draft
    db.add(CaseReviewRun(case_set_id="set", verdict="reject", score=20, case_count=1, created_by="owner"))
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert "ai_review" in error.value.fields


@pytest.mark.parametrize("count", [None, True, 0, 2, "1"])
def test_ai_review_must_explicitly_cover_all_actual_rows(quality_draft, count):
    """缺失、伪造类型或只评审部分用例的高分都不能批准入库。"""
    db = quality_draft
    review = {"kind": "ai_review", "revision": 0, "verdict": "pass", "score": 95}
    if count is not None:
        review["case_count"] = count
    db.get(CaseSet, "set").checks = [review]
    db.commit()
    with pytest.raises(AppError) as caught:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert caught.value.code == ErrorCode.VALIDATION and "ai_review" in caught.value.fields
    assert db.get(CaseSet, "set").status == "generated"


def test_real_repaired_generation_78_point_review_is_not_admitted(quality_draft):
    """正式新代码真实探针的 30 条完整用例仍因 78 分评审被门禁拒绝，不虚报质量通过。"""
    fixture = json.loads((Path(__file__).parent / "fixtures" / "casegen_repaired_golden.json").read_text(encoding="utf-8"))
    db = quality_draft
    saved = routes.save_cases("set", CasesPayload(expected_revision=0, cases=fixture["cases"]), db, _actor())
    case_set = db.get(CaseSet, "set")
    case_set.checks = [{"kind": "ai_review", **fixture["review"], "revision": saved["revision"], "case_count": 30}]
    db.commit()
    with pytest.raises(AppError) as caught:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=saved["revision"]), _request(), db, _actor())
    assert caught.value.code == ErrorCode.VALIDATION and "AI 评审未通过" in caught.value.message
    assert "ai_review" in caught.value.fields
    assert case_set.status == "generated" and case_set.generated_count == 30
    assert db.query(CaseItem).filter(CaseItem.case_set_id == "set").count() == 30


def test_confirm_known_strategy_blocks_missing_branches_but_positive_only_is_allowed(quality_draft):
    """有生成配比时缺策略需修复，单正向请求不强套默认六策略。"""
    db = quality_draft
    task = _waiting_task(db)
    task.config = {"case_source": {"text": "登录及异常"}, "max_cases": 30}
    db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor())
    assert "checks" in error.value.fields and "边界" in error.value.message
    task.config = {"case_source": {"text": "登录"}, "strategy_weights": {"positive": 100}, "max_cases": 1}
    db.commit()
    assert routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor()).status == "confirmed"


def test_manual_draft_can_confirm_without_ai_or_default_strategy(quality_draft):
    """AI 评审可选，无配比的手工反向集不会被默认六策略阻断。"""
    db = quality_draft
    db.get(CaseItem, "case").strategy = "反向"
    db.commit()
    assert routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor()).status == "confirmed"


def test_ai_review_queue_reuses_task_text_and_revision(cases_db):
    """默认评审不能丢掉 task.case_source.text，长来源截断和当前修订一起入队。"""
    _add_case(cases_db)
    task = _waiting_task(cases_db)
    source = "FR-101 登录 " + "需求正文" * 6000
    task.config = {"case_source": {"text": source}, "strategy_weights": {"positive": 100}}
    cases_db.get(CaseSet, "set").revision = 3
    cases_db.commit()
    queued = routes.ai_review_case_set("set", CaseAiReviewIn(), cases_db, _actor())
    payload = cases_db.get(CaseAiJob, queued["job_id"]).payload
    assert payload["source_text"] == source[:20000] and payload["source_truncated"] is True
    assert payload["revision"] == 3 and payload["strategy_weights"]["positive"] == 100



def _waiting_task(db, *, expired=False):
    """为用例集关联待确认任务，期限可由测试切换。"""
    task = Task(id="task", kind="testcase", created_by="owner", status="awaiting_case_confirm")
    db.add(task)
    case_set = db.get(CaseSet, "set")
    case_set.task_id = task.id
    case_set.expires_at = utcnow() + timedelta(hours=-1 if expired else 1)
    db.commit()
    return task


def test_generate_enqueues_without_calling_the_model(cases_db, monkeypatch):
    """页面生成只入队。模型调用发生在 Worker，不在这条请求里。"""
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: pytest.fail("不能调用模型"))
    result = routes.ai_generate_cases(
        CaseAiGenerateIn(source_text="登录需求", max_count=10), cases_db, _actor(),
    )
    assert result["status"] == "queued"
    job = cases_db.get(CaseAiJob, result["job_id"])
    assert job.kind == "generate"
    assert job.user_id == "owner"
    assert job.payload["max_count"] == 10
    assert "登录需求" in job.payload["source_text"]


def test_generate_rejects_foreign_file_before_model_call(cases_db, monkeypatch):
    """知道私有附件 ID 不能代替来源授权，拒绝时不读取磁盘也不调用模型。"""
    cases_db.add(StoredFile(
        id="private", filename="private.txt", uploaded_by="other", size_bytes=1,
        sha256="0" * 64, storage_path="/must-not-read/private.bin",
    ))
    cases_db.commit()
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: pytest.fail("不能调用模型"))
    with pytest.raises(AppError) as error:
        routes.ai_generate_cases(CaseAiGenerateIn(source_doc_id="private"), cases_db, _actor())
    assert error.value.code == ErrorCode.UNAUTHORIZED


def test_excel_source_uses_original_filename_with_bin_storage(cases_db, tmp_path):
    """模拟上传器的 UUID.bin 存储，抽取的素材必须是单元格正文。"""
    workbook = Workbook()
    workbook.active.append(["登录需求", "错误密码应拒绝登录"])
    buffer = BytesIO()
    workbook.save(buffer)
    path = tmp_path / "upload.bin"
    path.write_bytes(buffer.getvalue())
    cases_db.add(StoredFile(
        id="excel", filename="需求.xlsx", kind="xlsx", uploaded_by="owner",
        size_bytes=path.stat().st_size, sha256="0" * 64, storage_path=str(path),
    ))
    cases_db.commit()
    assert routes._read_stored_file_text(cases_db, "excel", "owner") == "登录需求 错误密码应拒绝登录"


def test_docx_source_is_read_for_queue_and_task_review(cases_db, tmp_path):
    """上传 UUID 格式的 Word 正文同时进入生成队列和关联任务评审来源。"""
    data = BytesIO()
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{namespace}"><w:body><w:p><w:r><w:t>FR-101 错误密码返回 403 P0</w:t></w:r></w:p></w:body></w:document>')
    source = tmp_path / "upload-uuid.bin"
    source.write_bytes(data.getvalue())
    cases_db.add(StoredFile(
        id="word", filename="需求.docx", kind="docx", uploaded_by="owner",
        size_bytes=source.stat().st_size, sha256="0" * 64, storage_path=str(source),
    ))
    cases_db.commit()
    queued = routes.ai_generate_cases(CaseAiGenerateIn(source_doc_id="word", max_count=1), cases_db, _actor())
    payload = cases_db.get(CaseAiJob, queued["job_id"]).payload
    assert payload["source_text"] == "FR-101 错误密码返回 403 P0"
    assert payload["source_truncated"] is False
    task = _waiting_task(cases_db)
    task.config = {"case_source": {"file_id": "word"}}
    cases_db.commit()
    assert routes._generation_source(cases_db, cases_db.get(CaseSet, "set"), "owner") == (payload["source_text"], False)


@pytest.mark.parametrize("suffix,content", [
    ("docx", b"corrupt-docx"), ("xlsx", b"corrupt-xlsx"),
    ("pdf", b"corrupt-pdf"), ("txt", b"\xffbinary"), ("doc", b"old-office"),
])
def test_invalid_document_is_rejected_before_queue_or_provider(cases_db, tmp_path, monkeypatch, suffix, content):
    """文档解析失败不能入队或调用模型，公开文案不泄漏原始文件内容。"""
    source = tmp_path / "upload-uuid"
    source.write_bytes(content)
    cases_db.add(StoredFile(
        id="invalid", filename=f"需求.{suffix}", kind=suffix, uploaded_by="owner",
        size_bytes=len(content), sha256="0" * 64, storage_path=str(source),
    ))
    cases_db.commit()
    monkeypatch.setattr(routes, "call_agent_model", lambda *_a, **_k: pytest.fail("无效文档不得调用模型"))
    with pytest.raises(AppError) as caught:
        routes.ai_generate_cases(CaseAiGenerateIn(source_doc_id="invalid"), cases_db, _actor())
    assert caught.value.code == ErrorCode.VALIDATION
    assert "corrupt-" not in caught.value.message and "binary" not in caught.value.message
    assert cases_db.query(CaseAiJob).count() == 0


def test_generate_applies_requested_weights_and_drops_model_identity(cases_db, monkeypatch):
    """全正向配置贯穿提示词和后处理，供应商不能指定待保存行的身份。"""
    output = [{"name": str(index), "strategy": "正向", "id": "forged"} for index in range(20)]
    output.append({"name": "多余反向", "strategy": "反向"})
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text=json.dumps(output)))
    result = routes.execute_generate_cases(
        CaseAiGenerateIn(source_text="需求", max_count=20, strategy_weights={"positive": 100}),
        cases_db, _actor(),
    )
    assert len(result["items"]) == 20
    assert all("id" not in item and item["strategy"] == "正向" for item in result["items"])


@pytest.mark.parametrize("max_count,batches", [(10, 1), (45, 3), (80, 6)])
def test_generate_uses_shared_output_budget(cases_db, monkeypatch, max_count, batches):
    """页面候选生成与 Worker 共用分批计划：每批 ≤15 条，预算按批计算不触顶。

    旧口径 45/80 条单批 16384，只够约 34 条，正文必然被截断或超时。
    """
    calls = []

    def fake_model(*_args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text='[{"name":"登录","strategy":"正向","priority":"HX"}]')

    monkeypatch.setattr(routes, "call_agent_model", fake_model)
    routes.execute_generate_cases(CaseAiGenerateIn(source_text="登录需求", max_count=max_count), cases_db, _actor())
    assert len(calls) == batches
    assert all(call["max_tokens"] < 16384 for call in calls)


def test_generate_keeps_successful_batches_and_flags_partial(cases_db, monkeypatch):
    """一批超时只损失该批：候选照常返回，并带 partial_generation 提示。"""
    calls = []

    def fake_model(*_args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise AppError(ErrorCode.TIMEOUT, "上游调用超时")
        return SimpleNamespace(text=json.dumps(
            [{"name": f"用例{len(calls)}", "strategy": "正向", "priority": "HX"}]
        ))

    monkeypatch.setattr(routes, "call_agent_model", fake_model)
    result = routes.execute_generate_cases(
        CaseAiGenerateIn(source_text="登录需求", max_count=30, strategy_weights={"positive": 100}),
        cases_db, _actor(),
    )
    assert [item["name"] for item in result["items"]] == ["用例2"]
    partial = [check for check in result["checks"] if check["code"] == "partial_generation"]
    assert partial and partial[0]["level"] == "warning" and "TIMEOUT" in partial[0]["message"]


def test_generate_reports_timeout_when_every_batch_times_out(cases_db, monkeypatch):
    """全部批次超时报 TIMEOUT，而不是笼统的 UPSTREAM。"""
    def timeout(*_args, **_kwargs):
        raise AppError(ErrorCode.TIMEOUT, "上游调用超时")

    monkeypatch.setattr(routes, "call_agent_model", timeout)
    with pytest.raises(AppError) as error:
        routes.execute_generate_cases(CaseAiGenerateIn(source_text="登录需求", max_count=20), cases_db, _actor())
    assert error.value.code == ErrorCode.TIMEOUT


def test_generate_rejects_when_selected_strategy_has_no_cases(cases_db, monkeypatch):
    """模型只返回未选或未知策略时，不能把空候选伪装成成功。"""
    output = [{"name": "反向", "strategy": "反向"}, {"name": "未知", "strategy": "其他"}]
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text=json.dumps(output)))
    with pytest.raises(AppError) as error:
        routes.execute_generate_cases(
            CaseAiGenerateIn(source_text="需求", strategy_weights={"positive": 100}),
            cases_db, _actor(),
        )
    assert error.value.code == ErrorCode.UPSTREAM


def test_candidates_create_one_complete_draft(cases_db):
    """采纳候选后同一事务写入草稿、用例和审计，身份字段由服务端生成。"""
    result = routes.create_case_set_from_candidates(CaseSetFromCandidatesIn(
        name=" 登录用例 ", cases=[
            {"id": "model-forged", "name": "登录成功", "strategy": "正向", "priority": "HX",
             "module": "登录", "feature_point": "正确凭据", "steps": "输入有效凭据", "expected": "进入首页"},
            {"name": "登录失败", "strategy": "反向", "priority": "YC",
             "submodule": "密码", "test_type": "异常处理", "expected": "拒绝登录"},
        ],
    ), _request(), cases_db, _actor())
    created = cases_db.get(CaseSet, result.id)
    assert created.name == "登录用例" and created.status == "generated"
    assert created.revision == 1 and created.generated_count == 2 and created.checks == []
    assert [case["name"] for case in result.cases] == ["登录成功", "登录失败"]
    assert result.cases[0]["id"] != "model-forged"
    assert result.cases[0]["feature_point"] == "正确凭据"
    assert result.cases[1]["test_type"] == "异常处理"
    assert cases_db.query(AuditLog).filter_by(target_id=result.id).count() == 1


def test_candidates_http_create_preserves_extension_in_export(cases_db):
    """真实 HTTP 成功响应可序列化，候选扩展列随草稿进入详情和 Excel。"""
    from app.main import app

    app.dependency_overrides[get_db] = lambda: cases_db
    app.dependency_overrides[get_current_user] = _actor
    try:
        client = TestClient(app)
        response = client.post("/api/case-sets/from-candidates", json={
            "name": "需求用例", "cases": [
                {"name": "登录成功", "strategy": "正向", "priority": "HX",
                 "expected": "进入首页", "requirement_id": "REQ-1", "mapped": True},
            ],
        })
        assert response.status_code == 201, response.text
        created = response.json()
        assert created["revision"] == 1 and created["generated_count"] == 1
        assert created["cases"][0]["requirement_id"] == "REQ-1"
        assert created["cases"][0]["mapped"] is False
        assert [column["key"] for column in created["column_schema"]] == ["requirement_id"]

        detail = client.get(f"/api/case-sets/{created['id']}")
        assert detail.status_code == 200
        assert detail.json()["cases"][0]["requirement_id"] == "REQ-1"
        exported = client.get(f"/api/case-sets/{created['id']}/export?fmt=xlsx")
        assert exported.status_code == 200
        workbook = load_workbook(BytesIO(exported.content), read_only=True, data_only=True)
        try:
            rows = list(workbook.active.values)
        finally:
            workbook.close()
        assert rows[0][-1] == "requirement_id"
        assert rows[1][-1] == "REQ-1"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def test_candidates_write_failure_rolls_back_entire_draft(cases_db, monkeypatch):
    """用例行写入失败时不留下空集或半写入审计。"""
    write = routes._upsert_case

    def fail_after_first(*args, **kwargs):
        write(*args, **kwargs)
        raise RuntimeError("模拟写入中断")

    monkeypatch.setattr(routes, "_upsert_case", fail_after_first)
    with pytest.raises(RuntimeError):
        routes.create_case_set_from_candidates(CaseSetFromCandidatesIn(
            name="失败候选集", cases=[{"name": "候选", "strategy": "正向", "priority": "HX"}],
        ), _request(), cases_db, _actor())
    assert cases_db.query(CaseSet).count() == 1
    assert cases_db.query(CaseItem).count() == 0
    assert cases_db.query(AuditLog).count() == 0


def test_save_keeps_source_quality_warnings(cases_db):
    """保存重算自检时要带回任务里的需求原文，臆造节点和必填缺口不能在保存后消失。"""
    cases_db.add(Task(
        id="task-quality", kind="testcase", status="awaiting_case_confirm", created_by="owner",
        config={"case_source": {"text": "字段包含：目的地、开始日期、费用承担部门。审批只有财务初审。"}},
    ))
    case_set = cases_db.get(CaseSet, "set")
    case_set.task_id = "task-quality"
    case_set.status = "generated"
    cases_db.commit()
    saved = routes.save_cases("set", CasesPayload(expected_revision=0, cases=[
        {"name": "超支后进入财务初审", "strategy": "正向", "priority": "HX",
         "steps": "1. 填写超支原因\n2. 查看审批流", "expected": "审批流显示「财务初审（超支复核）」节点"},
        {"name": "密码错误被拒绝", "strategy": "反向", "priority": "YC",
         "steps": "1. 输入错误密码\n2. 点击登录", "expected": "提示密码错误"},
    ]), cases_db, _actor())
    by_code = {check["code"]: check for check in saved["checks"]}
    assert by_code["invented_constraint"]["level"] == "warning"
    assert "超支复核" in by_code["invented_constraint"]["message"]
    assert by_code["requirement_branch_gap"]["level"] == "warning"
    assert "目的地" in by_code["requirement_branch_gap"]["message"]


def test_save_reorders_ids_recomputes_checks_and_ignores_workflow_fields(cases_db):
    """保存响应跟随提交顺序，真实状态不受客户端平铺的保留字段覆盖。"""
    _add_case(cases_db, "first", sort_order=0)
    _add_case(cases_db, "second", sort_order=1, strategy="反向")
    result = routes.save_cases("set", CasesPayload(expected_revision=0, cases=[
        {"id": "second", "name": "反向", "strategy": "反向", "priority": "YC", "expected": "拒绝"},
        {"id": "first", "name": "正向", "strategy": "正向", "priority": "HX", "expected": "成功", "mapped": True},
        {"name": "新增", "strategy": "边界", "priority": "BJ", "expected": "边界有效"},
    ]), cases_db, _actor())
    assert [item["id"] for item in result["items"][:2]] == ["second", "first"]
    assert result["items"][2]["id"] not in {"first", "second"}
    assert result["items"][1]["mapped"] is False
    assert result["checks"] == []
    assert cases_db.get(CaseSet, "set").generated_count == 3
    assert result["revision"] == 1


def test_save_empty_clears_last_row_and_recomputes_checks(cases_db):
    """最后一条用例删除后允许提交空快照，计数和检查项跟随真实剩余行。"""
    _add_case(cases_db)
    result = routes.save_cases("set", CasesPayload(expected_revision=0, cases=[]), cases_db, _actor())
    assert result["items"] == [] and result["total"] == 0
    assert cases_db.get(CaseSet, "set").generated_count == 0
    assert len(result["checks"]) == 2


def test_stale_snapshot_cannot_delete_another_save(cases_db):
    """两人读取同一修订号后，旧快照不能删除先保存的新用例。"""
    _add_case(cases_db, "first")
    original = routes.get_case_set("set", cases_db, _actor())
    assert original.revision == 0
    newer = routes.save_cases("set", CasesPayload(expected_revision=original.revision, cases=[
        {"id": "first", "name": "first", "strategy": "正向", "priority": "HX", "expected": "成功"},
        {"name": "new", "strategy": "边界", "priority": "BJ", "expected": "有效"},
    ]), cases_db, _actor())
    with pytest.raises(AppError) as error:
        routes.save_cases("set", CasesPayload(expected_revision=original.revision, cases=[
            {"id": "first", "name": "旧页面", "strategy": "正向", "priority": "HX", "expected": "成功"},
        ]), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert newer["revision"] == cases_db.get(CaseSet, "set").revision == 1
    assert cases_db.query(CaseItem).count() == 2
    assert cases_db.get(CaseItem, "first").name == "first"


def test_empty_draft_cannot_be_confirmed(cases_db):
    """空用例集可暂存草稿，但审核入库至少需要一条用例。"""
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0),
                                _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.get(CaseSet, "set").status == "generated"


def test_save_columns_and_rows_conflict_without_partial_metadata(cases_db):
    """旧修订号的列和用例行必须一起拒绝，不出现半次保存。"""
    newer = routes.save_cases("set", CasesPayload(expected_revision=0, cases=[], column_schema=[
        {"key": "owner", "name": "负责人", "type": "string"},
    ]), cases_db, _actor())
    assert newer["revision"] == 1
    with pytest.raises(AppError) as error:
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[], column_schema=[
            {"key": "team", "name": "团队", "type": "string"},
        ]), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert cases_db.get(CaseSet, "set").column_schema[0]["key"] == "owner"


def test_independent_column_update_invalidates_stale_cases(cases_db):
    """旧元信息接口修改列后也应让旧行快照保存收到冲突。"""
    updated = routes.update_case_set("set", CaseSetUpdate(expected_revision=0, column_schema=[
        {"key": "owner", "name": "负责人", "type": "string"},
    ]), _request(), cases_db, _actor())
    assert updated.revision == 1
    with pytest.raises(AppError) as error:
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[]), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY


def test_stale_independent_column_update_does_not_overwrite(cases_db):
    """旧页面独立提交列定义时同样必须校验修订号。"""
    cases_db.add(CaseFolder(id="folder", name="原目录"))
    cases_db.get(CaseSet, "set").folder_id = "folder"
    cases_db.commit()
    routes.save_cases("set", CasesPayload(expected_revision=0, cases=[], column_schema=[
        {"key": "owner", "name": "负责人", "type": "string"},
    ]), cases_db, _actor())
    with pytest.raises(AppError) as error:
        routes.update_case_set("set", CaseSetUpdate(expected_revision=0, folder_id=None, column_schema=[
            {"key": "team", "name": "团队", "type": "string"},
        ]), _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert cases_db.get(CaseSet, "set").column_schema[0]["key"] == "owner"
    assert cases_db.get(CaseSet, "set").folder_id == "folder"


def test_independent_column_update_rejects_null_without_db_error(cases_db):
    """显式 null 应返回业务校验错误，不能写入非空列或推进修订号。"""
    with pytest.raises(AppError) as error:
        routes.update_case_set("set", CaseSetUpdate(expected_revision=0, column_schema=None),
                               _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.get(CaseSet, "set").column_schema == []
    assert cases_db.get(CaseSet, "set").revision == 0


def test_update_case_set_rejects_explicit_null_name(cases_db):
    """名称显式传 null 必须返回 VALIDATION，不写非空列、不推进修订号也不写审计。"""
    case_set = cases_db.get(CaseSet, "set")
    case_set.revision = 2
    cases_db.commit()
    with pytest.raises(AppError) as error:
        routes.update_case_set("set", CaseSetUpdate(name=None), _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    refreshed = cases_db.get(CaseSet, "set")
    assert refreshed.name == "需求用例"
    assert refreshed.revision == 2
    assert cases_db.query(AuditLog).count() == 0


def test_update_case_set_null_name_http_returns_validation(cases_db):
    """HTTP 层把显式 null 名称归一为 400 VALIDATION，而不是 NOT NULL 冲突 500。"""
    from app.main import app

    app.dependency_overrides[get_db] = lambda: cases_db
    app.dependency_overrides[get_current_user] = _actor
    try:
        client = TestClient(app)
        response = client.put("/api/case-sets/set", json={"name": None})
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "VALIDATION"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
    assert cases_db.get(CaseSet, "set").name == "需求用例"


@pytest.mark.parametrize("field", ["name", "metric", "column_schema"])
def test_update_dataset_rejects_explicit_null_required_fields(cases_db, field):
    """数据集必填字段显式 null 在路由层返回 VALIDATION，原值不变且不写审计。"""
    cases_db.add(Dataset(
        id="ds-null", name="原数据集", metric="contain",
        column_schema=[{"key": "owner", "name": "负责人", "type": "string"}],
        version=1, row_count=0, pending_complete_count=0,
    ))
    cases_db.commit()
    with pytest.raises(AppError) as error:
        dataset_routes.update_dataset(
            "ds-null", DatasetUpdate(**{field: None}), _request(), cases_db, _actor()
        )
    assert error.value.code == ErrorCode.VALIDATION
    refreshed = cases_db.get(Dataset, "ds-null")
    assert refreshed.name == "原数据集"
    assert refreshed.metric == "contain"
    assert refreshed.column_schema == [{"key": "owner", "name": "负责人", "type": "string"}]
    assert cases_db.query(AuditLog).filter_by(action="dataset_update").count() == 0


def test_update_dataset_allows_clearing_schema_and_folder(cases_db):
    """column_schema=[] 清空扩展列、folder_id=null 清空目录，合法路径不回归。"""
    cases_db.add(DatasetFolder(id="ds-folder", name="数据集目录"))
    cases_db.add(Dataset(
        id="ds-clear", name="原数据集", metric="contain",
        column_schema=[{"key": "owner", "name": "负责人", "type": "string"}],
        folder_id="ds-folder", version=1, row_count=0, pending_complete_count=0,
    ))
    cases_db.commit()
    updated = dataset_routes.update_dataset(
        "ds-clear", DatasetUpdate(column_schema=[], folder_id=None), _request(), cases_db, _actor()
    )
    assert updated.column_schema == []
    assert updated.folder_id is None
    changed = dataset_routes.update_dataset(
        "ds-clear", DatasetUpdate(name="新名称", metric="exact"), _request(), cases_db, _actor()
    )
    assert changed.name == "新名称"
    assert changed.metric == "exact"


@pytest.mark.parametrize("status", ["confirmed", "cancelled"])
def test_terminal_set_rejects_save_and_ai_fill(cases_db, monkeypatch, status):
    """终态同时约束持久编辑和模型补全，不能继续消耗供应商调用。"""
    _add_case(cases_db)
    cases_db.get(CaseSet, "set").status = status
    cases_db.commit()
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: pytest.fail("终态不能补全"))
    with pytest.raises(AppError):
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[]), cases_db, _actor())
    with pytest.raises(AppError):
        routes.ai_fill_cases("set", CaseAiFillIn(case_ids=["case"]), cases_db, _actor())
    assert cases_db.query(CaseItem).count() == 1


def test_confirm_requires_waiver_when_source_p0_is_missing(cases_db, monkeypatch):
    """生成来源里的 P0 没有对应用例时，必须写下豁免原因才能确认。"""
    monkeypatch.setattr(routes, "create_version", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "materialize_case_set", lambda *args, **kwargs: None)
    task = _waiting_task(cases_db)
    task.config = {"case_source": {"text": "| FR-101 | 提交 | P0 |\n| FR-204 | 撤回 | P0 |"},
                   "strategy_weights": {"positive": 100}}
    case_set = cases_db.get(CaseSet, "set")
    case_set.generated_count = 1
    cases_db.add(CaseItem(
        id="c1", case_set_id="set", name="提交成功", strategy="正向", priority="HX",
        feature_point="FR-101 提交", steps="1. 填写完整工单\n2. 点击提交", expected="已提交",
    ))
    cases_db.commit()
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0),
                                _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert "FR-204" in error.value.message
    assert error.value.fields["missing_p0"] == "FR-204"
    assert cases_db.get(CaseSet, "set").status == "generated"
    confirmed = routes.confirm_case_set(
        "set",
        CaseConfirmIn(ok=True, expected_revision=0, p0_waiver_reason="本轮不做撤回"),
        _request(), cases_db, _actor(),
    )
    assert confirmed.status == "confirmed"
    assert confirmed.p0_waiver_reason == "本轮不做撤回"
    assert task.status == "succeeded"


def test_confirm_expired_set_cannot_succeed_before_expiry_scan(cases_db):
    """扫描尚未执行也不能确认过期结果，任务和用例集不会出现相反终态。"""
    task = _waiting_task(cases_db, expired=True)
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.get(CaseSet, "set").status == "generated"
    assert task.status == "awaiting_case_confirm"


def test_confirm_rejects_revision_not_reviewed_by_user(cases_db):
    """审核页读取后新增用例时，不可直接确认用户未看过的最新版本。"""
    task = _waiting_task(cases_db)
    routes.save_cases("set", CasesPayload(expected_revision=0, cases=[
        {"name": "新用例", "strategy": "正向", "priority": "HX", "expected": "成功"},
    ]), cases_db, _actor())
    with pytest.raises(AppError) as error:
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0),
                                _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert task.status == "awaiting_case_confirm"
    assert cases_db.get(CaseSet, "set").status == "generated"


def test_confirm_uses_case_set_then_task_locks_and_refreshes_stale_state(cases_db):
    """记录真实 ORM 的加锁语句，并证明旧 identity map 不会覆盖已取消的任务。"""
    task = _waiting_task(cases_db)
    _ = task.status
    cases_db.execute(update(Task).where(Task.id == task.id).values(status="cancelled"),
                     execution_options={"synchronize_session": False})
    locked = []

    def record_lock(execute_state):
        """SQLite 不模拟 PostgreSQL 行锁，仅检查生产查询锁序及刷新行为。"""
        statement = execute_state.statement
        if execute_state.is_select and statement._for_update_arg is not None:
            locked.append(statement.column_descriptions[0]["entity"])

    event.listen(cases_db, "do_orm_execute", record_lock)
    with pytest.raises(AppError):
        routes.confirm_case_set("set", CaseConfirmIn(ok=True, expected_revision=0), _request(), cases_db, _actor())
    assert locked == [CaseSet, Task]
    assert task.status == "cancelled"
    assert cases_db.get(CaseSet, "set").status == "generated"


def test_cancel_transitions_case_set_and_task_together(cases_db):
    """废弃用例与关联任务在同一事务产生一致终态。"""
    task = _waiting_task(cases_db)
    result = routes.cancel_case_set("set", CaseCancelIn(expected_revision=0), _request(), cases_db, _actor())
    assert result.status == task.status == "cancelled"
    assert task.finished_at is not None


def test_stale_cancel_cannot_discard_unreviewed_revision(cases_db):
    """同事保存新版后，旧页面的废弃请求不得废弃新版草稿。"""
    task = _waiting_task(cases_db)
    routes.save_cases("set", CasesPayload(expected_revision=0, cases=[
        {"name": "新用例", "strategy": "正向", "priority": "HX", "expected": "成功"},
    ]), cases_db, _actor())
    with pytest.raises(AppError) as error:
        routes.cancel_case_set("set", CaseCancelIn(expected_revision=0), _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert task.status == "awaiting_case_confirm"
    assert cases_db.get(CaseSet, "set").status == "generated"


def test_task_cancel_transitions_draft_with_case_set_first_lock(cases_db):
    """任务中心取消待审核任务时同步废弃草稿，锁序与确认流程相同。"""
    task = _waiting_task(cases_db)
    locked = []

    def record_lock(execute_state):
        """SQLite 不执行行锁，用 SQLAlchemy 查询标记记录生产锁序。"""
        statement = execute_state.statement
        if execute_state.is_select and statement._for_update_arg is not None:
            locked.append(statement.column_descriptions[0]["entity"])

    event.listen(cases_db, "do_orm_execute", record_lock)
    result = task_routes.cancel_task(task.id, _request(), cases_db, _actor())
    assert result["status"] == "cancelled"
    assert cases_db.get(CaseSet, "set").status == "cancelled"
    assert locked[:2] == [CaseSet, Task]


@pytest.mark.parametrize("action", ["cancel", "confirm_reject", "delete", "task_cancel"])
def test_ending_draft_closes_pending_review_and_safe_notification(cases_db, action):
    """各终态入口关闭待审请求，保留旧结论并让原提醒不再跳到失效操作。"""
    if action == "task_cancel":
        _waiting_task(cases_db)
    case_set = cases_db.get(CaseSet, "set")
    case_set.review_state = "reviewing"
    case_set.review_assignee_id = "other"
    cases_db.add_all([
        CaseReviewRequest(id="pending", case_set_id="set", status="pending", assignee_id="other", note="原说明"),
        CaseReviewRequest(id="old", case_set_id="set", status="changes_requested", decision_note="旧修改意见"),
        Notification(user_id="other", type="review_requested", title="待评审", body="旧提醒",
                     link="/cases?set_id=set", dedupe_key="review:pending:requested"),
    ])
    cases_db.commit()
    if action == "cancel":
        routes.cancel_case_set("set", CaseCancelIn(expected_revision=0), _request(), cases_db, _actor())
    elif action == "confirm_reject":
        routes.confirm_case_set("set", CaseConfirmIn(ok=False, expected_revision=0), _request(), cases_db, _actor())
    elif action == "delete":
        routes.delete_case_set("set", _request(), cases_db, _actor())
    else:
        task_routes.cancel_task("task", _request(), cases_db, _actor())
        task_routes.cancel_task("task", _request(), cases_db, _actor())
    cases_db.expire_all()
    ended = cases_db.get(CaseSet, "set")
    assert ended.status == "cancelled" and ended.review_state == "draft"
    assert ended.review_assignee_id is None
    closed = cases_db.get(CaseReviewRequest, "pending")
    assert closed.status == "cancelled" and closed.note == "原说明" and closed.decision_note and closed.decided_at
    assert cases_db.get(CaseReviewRequest, "old").decision_note == "旧修改意见"
    notices = cases_db.query(Notification).all()
    assert len(notices) == 1 and notices[0].type == "review_closed" and not notices[0].link


def test_running_legacy_stress_cancel_is_plain_cancellation(cases_db):
    """压测引擎已下线：遗留的运行中压测任务按普通取消处理，不再登记外部停发标记。"""
    cases_db.add(Task(id="stress", kind="stress", created_by="owner", status="running", result={}))
    cases_db.commit()
    result = task_routes.cancel_task("stress", _request(), cases_db, _actor())
    assert result["status"] == "cancelled"
    assert "stress_stop_pending" not in (cases_db.get(Task, "stress").result or {})


def test_agent_task_cancel_also_discards_generated_draft(cases_db, monkeypatch):
    """Agent 工具入口与任务中心使用同一个取消状态联动。"""
    from app import db as db_module

    _waiting_task(cases_db)
    monkeypatch.setattr(db_module, "SessionLocal", lambda: cases_db)
    result = cancel_task_safe({"task_id": "task"}, SimpleNamespace(session_id="session", user_id="owner"))
    assert result["status"] == "cancelled"
    assert cases_db.get(CaseSet, "set").status == "cancelled"


def test_map_rejects_published_dataset_without_legacy_write(cases_db):
    """评测映射已经停用，任何目标数据集都不能再写入。"""
    _add_case(cases_db)
    cases_db.add(Dataset(id="dataset", name="已发布", active_version_id="version"))
    cases_db.commit()
    with pytest.raises(AppError) as error:
        routes.map_cases("set", CaseMapIn(target="dataset", target_id="dataset", case_ids=["case"]),
                         _request(), cases_db, _actor())
    assert "已停用" in error.value.message
    assert cases_db.query(DatasetRow).count() == 0
    assert cases_db.get(CaseItem, "case").mapped is False


def test_map_rejects_generated_draft_without_legacy_write(cases_db):
    """未审核草稿不可通过旧映射接口进入评测数据集。"""
    _add_case(cases_db)
    cases_db.add(Dataset(id="dataset", name="旧数据集"))
    cases_db.commit()
    body = CaseMapIn(target="dataset", target_id="dataset", case_ids=["case", "case"])
    with pytest.raises(AppError) as error:
        routes.map_cases("set", body, _request(), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.query(DatasetRow).count() == 0
    assert cases_db.get(CaseItem, "case").mapped is False


def test_ai_fill_rejects_foreign_ids_and_filters_metadata(cases_db, monkeypatch):
    """模型不能改写已有名称、非请求字段或流程状态，只能补当前行缺失内容。"""
    _add_case(cases_db, expected="")
    output = [
        {"id": "foreign", "expected": "越权"},
        {"id": "case", "name": "改写原名", "expected": "补全", "mapped": True, "case_set_id": "foreign"},
    ]
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text=json.dumps(output)))
    result = routes.ai_fill_cases("set", CaseAiFillIn(case_ids=["case"]), cases_db, _actor())
    assert result == {"items": [{"id": "case", "expected": "补全"}]}
    assert cases_db.get(CaseItem, "case").expected == ""


def test_ai_fill_rechecks_state_after_model_returns(cases_db, monkeypatch):
    """生成候选期间发生废弃，返回前再次拒绝，行锁不会覆盖整个供应商调用。"""
    _add_case(cases_db, expected="")

    def model_returns_after_cancel(*args, **kwargs):
        """模拟外部终态已提交，不调用真实供应商。"""
        cases_db.get(CaseSet, "set").status = "cancelled"
        cases_db.commit()
        return SimpleNamespace(text='[{"id":"case","expected":"不能继续编辑"}]')

    monkeypatch.setattr(routes, "call_agent_model", model_returns_after_cancel)
    with pytest.raises(AppError) as error:
        routes.ai_fill_cases("set", CaseAiFillIn(case_ids=["case"]), cases_db, _actor())
    assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.get(CaseItem, "case").expected == ""


def test_append_import_recomputes_checks_from_entire_set(cases_db):
    """追加反向用例后检查项同时包含已有核心正向，不能仅检查本次导入批次。"""
    _add_case(cases_db)
    workbook = Workbook()
    workbook.active.append(["策略", "优先级", "模块", "用例名称", "预期结果"])
    workbook.active.append(["反向", "YC", "登录", "错误密码", "拒绝登录"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    result = asyncio.run(routes.import_case_set(
        "set", _request(), UploadFile(file=buffer, filename="补充.xlsx"), "append", cases_db, _actor(),
        expected_revision=0,
    ))
    assert result["generated_count"] == 2
    assert result["checks"] == []
    assert result["revision"] == 1
    with pytest.raises(AppError) as error:
        routes.save_cases("set", CasesPayload(expected_revision=0, cases=[]), cases_db, _actor())
    assert error.value.code == ErrorCode.CONCURRENCY
    assert cases_db.query(CaseItem).count() == 2


def test_create_and_import_excel_commits_one_complete_set(cases_db):
    """新集导入只产生含用例的一个集，并将创建和导入审计同事务入库。"""
    workbook = Workbook()
    workbook.active.append(["用例名称", "预期结果"])
    workbook.active.append(["登录成功", "进入首页"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    result = asyncio.run(routes.create_case_set_from_excel(
        _request(), UploadFile(file=buffer, filename="需求.xlsx"), "新导入集", None, cases_db, _actor(),
    ))

    created = cases_db.get(CaseSet, result["case_set_id"])
    assert created.name == "新导入集" and created.revision == 1
    assert result["imported_count"] == result["generated_count"] == 1
    assert [row.name for row in cases_db.query(CaseItem).filter_by(case_set_id=created.id)] == ["登录成功"]
    assert {log.action for log in cases_db.query(AuditLog).filter_by(target_id=created.id)} == {
        "case_set_create", "case_set_import",
    }


def test_invalid_excel_does_not_create_empty_case_set(cases_db):
    """无效 Excel 不会提前创建空集；重复尝试也不会增加草稿。"""
    for _ in range(2):
        with pytest.raises(AppError) as error:
            asyncio.run(routes.create_case_set_from_excel(
                _request(), UploadFile(file=BytesIO(b"invalid"), filename="坏文件.xlsx"),
                "不应出现", None, cases_db, _actor(),
            ))
        assert error.value.code == ErrorCode.VALIDATION
    assert cases_db.query(CaseSet).count() == 1
    assert cases_db.query(AuditLog).count() == 0


def test_new_set_import_rolls_back_after_write_failure(cases_db, monkeypatch):
    """即使写入行时失败，新建集和相关审计也一起回滚。"""
    workbook = Workbook()
    workbook.active.append(["用例名称", "预期结果"])
    workbook.active.append(["登录成功", "进入首页"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    write = routes._write_imported_cases

    def fail_after_rows(*args, **kwargs):
        write(*args, **kwargs)
        raise RuntimeError("数据库提交前失败")

    monkeypatch.setattr(routes, "_write_imported_cases", fail_after_rows)
    with pytest.raises(RuntimeError):
        asyncio.run(routes.create_case_set_from_excel(
            _request(), UploadFile(file=buffer, filename="需求.xlsx"),
            "不应出现", None, cases_db, _actor(),
        ))
    assert cases_db.query(CaseSet).count() == 1
    assert cases_db.query(CaseItem).count() == 0
    assert cases_db.query(AuditLog).count() == 0


def test_stale_replace_import_preserves_newer_cases(cases_db):
    """旧页面的整集替换导入不能清除另一个页面新保存的用例。"""
    routes.save_cases("set", CasesPayload(expected_revision=0, cases=[
        {"name": "新保存", "strategy": "正向", "priority": "HX", "expected": "成功"},
    ]), cases_db, _actor())
    workbook = Workbook()
    workbook.active.append(["用例名称", "预期结果"])
    workbook.active.append(["旧导入", "旧结果"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    with pytest.raises(AppError) as error:
        asyncio.run(routes.import_case_set(
            "set", _request(), UploadFile(file=buffer, filename="旧页面.xlsx"),
            "replace", cases_db, _actor(), expected_revision=0,
        ))
    assert error.value.code == ErrorCode.CONCURRENCY
    assert [case.name for case in cases_db.query(CaseItem).all()] == ["新保存"]


@pytest.mark.parametrize("mode", ["append", "replace"])
@pytest.mark.parametrize("identity", ["new", "existing", "foreign"])
def test_import_repeated_ids_update_one_local_row(cases_db, mode, identity):
    """批内重复编号沿用同编号更新语义，跨集编号只重建一个本集副本。"""
    if identity == "existing":
        _add_case(cases_db, "repeated")
    elif identity == "foreign":
        cases_db.add(CaseSet(id="other-set", name="其他集合", created_by="other"))
        _add_case(cases_db, "repeated", case_set_id="other-set", name="其他集合原文")
    workbook = Workbook()
    workbook.active.append(["用例编号", "用例名称", "预期结果"])
    workbook.active.append(["repeated", "第一次", "首次预期"])
    workbook.active.append(["repeated", "最后一次", "最终预期"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    result = asyncio.run(routes.import_case_set(
        "set", _request(), UploadFile(file=buffer, filename="重复编号.xlsx"), mode, cases_db, _actor(),
        expected_revision=0,
    ))
    rows = cases_db.query(CaseItem).filter(CaseItem.case_set_id == "set").all()
    assert result["generated_count"] == len(rows) == 1
    assert rows[0].name == "最后一次" and rows[0].expected == "最终预期"
    if identity == "foreign":
        assert rows[0].id != "repeated"
        assert cases_db.get(CaseItem, "repeated").name == "其他集合原文"


# ─── 第三批：去重与需求覆盖自检 ───


def test_generate_dedupes_duplicate_names_before_quota(cases_db, monkeypatch):
    """同名重复用例先去重再裁剪，不能挤掉真正不同的用例。"""
    output = [
        {"name": "登录成功", "strategy": "正向", "priority": "HX"},
        {"name": "登录成功", "strategy": "正向", "priority": "HX"},
        {"name": "密码错误", "strategy": "反向", "priority": "YC"},
    ]
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text=json.dumps(output)))
    result = routes.execute_generate_cases(
        CaseAiGenerateIn(source_text="登录需求", max_count=10,
                         strategy_weights={"positive": 50, "negative": 50}),
        cases_db, _actor(),
    )
    assert [item["name"] for item in result["items"]] == ["登录成功", "密码错误"]
    assert result["dropped"]["dropped_duplicate"] == 1


def test_coverage_check_returns_uncovered_points(cases_db, monkeypatch):
    """覆盖自检独立请求：返回未被覆盖的需求点与说明。"""
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(
        text='```json\n{"uncovered":[{"requirement":"退款 3 个工作日到账","reason":"没有对账用例"}],"notes":"覆盖较完整"}\n```'
    ))
    result = routes.check_case_coverage(
        CaseCoverageIn(
            source_text="退款需在 3 个工作日内到账",
            cases=[{"name": "退款申请", "strategy": "正向", "module": "退款", "feature_point": "发起退款"}],
        ),
        cases_db, _actor(),
    )
    assert result["uncovered"] == [{"requirement": "退款 3 个工作日到账", "reason": "没有对账用例"}]
    assert result["notes"] == "覆盖较完整"
    assert result["case_count"] == 1
    assert result["source_truncated"] is False


def test_coverage_check_requires_source_and_parseable_output(cases_db, monkeypatch):
    """缺来源在请求校验阶段就被拒；模型输出不可解析报 UPSTREAM 而不是伪成功。"""
    with pytest.raises(ValueError):
        CaseCoverageIn(cases=[{"name": "登录"}])

    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text="无法解析"))
    with pytest.raises(AppError) as broken:
        routes.check_case_coverage(
            CaseCoverageIn(source_text="需求", cases=[{"name": "登录"}]), cases_db, _actor(),
        )
    assert broken.value.code == ErrorCode.UPSTREAM


def test_generate_flags_pending_items_and_reports_missing_name(cases_db, monkeypatch):
    """缺字段的候选要带 pending_complete，缺名称的条目要进丢弃统计。"""
    output = [
        {"name": "完整用例", "strategy": "正向", "priority": "HX", "steps": "1. 输入验证码", "expected": "登录成功"},
        {"strategy": "正向", "priority": "HX", "steps": "1. 输入验证码", "expected": "登录成功"},
        {"name": "缺预期", "strategy": "正向", "priority": "HX", "steps": "1. 点击登录"},
    ]
    monkeypatch.setattr(routes, "call_agent_model", lambda *a, **k: SimpleNamespace(text=json.dumps(output)))
    result = routes.execute_generate_cases(
        # 15 条只发一批：丢弃统计按批累计，单批才能精确对应这份模型输出。
        CaseAiGenerateIn(source_text="登录需求", max_count=15, strategy_weights={"positive": 100}),
        cases_db, _actor(),
    )
    assert [item["pending_complete"] for item in result["items"]] == [False, True]
    assert result["dropped"]["dropped_missing_name"] == 1


def test_compare_returns_both_sides_when_one_model_fails(cases_db, monkeypatch):
    """一侧失败仍返回另一侧候选和本轮胜者，响应里不能带出密钥。"""
    rich = {
        "name": "验证码登录成功",
        "strategy": "正向",
        "priority": "HX",
        "module": "登录",
        "submodule": "验证码",
        "feature_point": "验证码登录",
        "precondition": "已获取验证码",
        "steps": "1. 输入验证码\n2. 点击登录",
        "expected": "登录成功并跳转首页",
        "test_type": "核心业务",
    }
    profiles = [
        SimpleNamespace(id="left", name="甲", model="m-a", protocol="openai_chat", base_url="http://a",
                        usages=["agent"], anthropic_version=None, encrypted_key="secret"),
        SimpleNamespace(id="right", name="乙", model="m-b", protocol="openai_chat", base_url="http://b",
                        usages=["agent"], anthropic_version=None, encrypted_key="secret"),
    ]
    monkeypatch.setattr(routes, "_load_compare_profiles", lambda *_a, **_k: profiles)

    def fake(profile, *_args, **_kwargs):
        if profile.id == "right":
            raise AppError(ErrorCode.UPSTREAM, "上游失败")
        return SimpleNamespace(
            text=json.dumps([rich]),
            usage={"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
        )

    monkeypatch.setattr(routes, "call_profile_model", fake)
    result = routes.execute_compare_cases(
        CaseAiCompareIn(
            source_text="登录需要验证码",
            profile_ids=["left", "right"],
            max_count=4,
            strategy_weights={"positive": 100},
        ),
        cases_db,
        _actor(),
    )
    assert result["runs"][0]["ok"] is True
    assert result["runs"][0]["usage"]["total_tokens"] == 7
    assert result["runs"][0]["items"][0]["name"] == "验证码登录成功"
    assert result["runs"][1]["ok"] is False
    assert result["runs"][1]["error"]["code"] == "UPSTREAM"
    assert "secret" not in json.dumps(result)
    assert result["comparison"]["winner"] == "a"


def test_historical_confirmed_task_detail_follows_case_set_without_rewriting_rows(cases_db):
    """确认入库后的旧任务仍保存生成当时的等待句；详情按用例集状态投影，不回写。"""
    task = _waiting_task(cases_db)
    task.status = "succeeded"
    task.progress = {"percent": 100, "done": 80, "total": 80, "message": "用例已生成，等待确认入库"}
    task.result = {"case_set_id": "set"}
    cases_db.get(CaseSet, "set").status = "confirmed"
    cases_db.add(TaskEvent(
        task_id=task.id, event="awaiting_case_confirm",
        message="已生成 80 条用例，等待确认入库（72h 内有效）", payload={"case_set_id": "set"},
    ))
    cases_db.commit()
    detail = task_routes.get_task(task.id, cases_db, _actor())
    assert detail["progress"]["message"] == "用例已确认入库"
    assert detail["progress"]["done"] == 80
    assert detail["events"][0]["message"] == "已生成 80 条用例，并已确认入库"
    cases_db.expire_all()
    assert cases_db.get(Task, task.id).progress["message"] == "用例已生成，等待确认入库"
    assert "等待确认入库" in cases_db.query(TaskEvent).one().message


def test_generated_draft_detail_keeps_waiting_for_confirmation(cases_db):
    """生成完成但未入库时，详情继续显示等待确认，不能一律改成已入库。"""
    task = _waiting_task(cases_db)
    task.progress = {"percent": 100, "done": 80, "total": 80, "message": "用例已生成，等待确认入库"}
    task.result = {"case_set_id": "set"}
    cases_db.add(TaskEvent(
        task_id=task.id, event="awaiting_case_confirm",
        message="已生成 80 条用例，等待确认入库（72h 内有效）", payload={},
    ))
    cases_db.commit()
    detail = task_routes.get_task(task.id, cases_db, _actor())
    assert cases_db.get(CaseSet, "set").status == "generated"
    assert detail["progress"]["message"] == "用例已生成，等待确认入库"
    assert detail["events"][0]["message"] == "已生成 80 条用例，等待确认入库（72h 内有效）"


def test_cancelled_detail_replaces_waiting_copy_and_keeps_timeout_message(cases_db):
    """废弃后不再显示等待入库；超时取消已经写明原因时不覆盖。"""
    task = _waiting_task(cases_db)
    task.status = "cancelled"
    task.progress = {"percent": 100, "done": 80, "total": 80, "message": "用例确认超时，任务已自动取消"}
    task.result = {"case_set_id": "set"}
    cases_db.get(CaseSet, "set").status = "cancelled"
    cases_db.add(TaskEvent(
        task_id=task.id, event="awaiting_case_confirm",
        message="已生成 80 条用例，等待确认入库（72h 内有效）", payload={},
    ))
    cases_db.commit()
    detail = task_routes.get_task(task.id, cases_db, _actor())
    assert detail["progress"]["message"] == "用例确认超时，任务已自动取消"
    assert detail["events"][0]["message"] == "已生成 80 条用例；草稿已废弃，不再等待入库"


def test_confirm_persists_current_progress_message(quality_draft):
    """新的确认会把进度和时间线写成已入库，供之后直接读取。"""
    db = quality_draft
    task = _waiting_task(db)
    task.progress = {"percent": 100, "done": 1, "total": 1, "message": "用例已生成，等待确认入库"}
    task.result = {"case_set_id": "set"}
    db.commit()
    confirmed = routes.confirm_case_set(
        "set", CaseConfirmIn(ok=True, expected_revision=0), _request(), db, _actor(),
    )
    assert confirmed.status == "confirmed"
    assert task.status == "succeeded"
    assert task.progress["message"] == "用例已确认入库"
    assert db.query(TaskEvent).filter(TaskEvent.message == "用例已确认入库").count() == 1


def test_cancel_persists_discarded_progress_message(cases_db):
    """废弃草稿后，进度不再停留在等待确认入库。"""
    task = _waiting_task(cases_db)
    task.progress = {"percent": 100, "done": 2, "total": 2, "message": "用例已生成，等待确认入库"}
    cases_db.commit()
    result = routes.cancel_case_set("set", CaseCancelIn(expected_revision=0), _request(), cases_db, _actor())
    assert result.status == "cancelled"
    assert task.progress["message"] == "用例已废弃"


def test_non_testcase_task_is_not_relabelled_as_confirmed(cases_db):
    """没有用例集终态的任务，即使进度句碰巧相同，也不能显示成已入库。"""
    cases_db.add(Task(
        id="bench", kind="benchmark", status="succeeded", created_by="owner",
        progress={"message": "用例已生成，等待确认入库"}, result={"case_set_id": "set"},
    ))
    cases_db.get(CaseSet, "set").status = "confirmed"
    cases_db.commit()
    detail = task_routes.get_task("bench", cases_db, _actor())
    assert detail["progress"]["message"] == "用例已生成，等待确认入库"


def test_paginated_directory_uses_unique_order_for_same_created_time(cases_db):
    """同一时刻创建的集合跨页不会乱序或重叠。"""
    db = cases_db
    created = utcnow()
    db.add_all([CaseSet(id=value, name="排序目标", created_by="owner", created_at=created)
                for value in ("order-a", "order-c", "order-b")])
    db.commit()
    filters = {"status": None, "created_by": None, "review_state": None}
    first = routes.list_case_sets(db, _actor(), page=1, page_size=2, q="排序目标", **filters)
    second = routes.list_case_sets(db, _actor(), page=2, page_size=2, q="排序目标", **filters)
    assert [row.id for row in first["items"]] == ["order-c", "order-b"]
    assert [row.id for row in second["items"]] == ["order-a"]
    assert first["total"] == second["total"] == 3


def test_directory_pages_and_search_include_501st_set(cases_db):
    """分页和服务端名称搜索均能发现未分页上限之外的集合。"""
    db = cases_db
    created = utcnow()
    db.add_all([CaseSet(id=f"old-{index:03}", name=f"历史集合{index:03}", created_by="owner", created_at=created)
                for index in range(501)])
    db.commit()
    filters = {"status": None, "created_by": None, "review_state": None}
    last = routes.list_case_sets(db, _actor(), page=11, page_size=50, q="历史集合", **filters)
    assert last["total"] == 501
    assert [row.id for row in last["items"]] == ["old-000"]
    found = routes.list_case_sets(db, _actor(), page=1, page_size=50, q="历史集合000", **filters)
    assert [row.id for row in found["items"]] == ["old-000"]
    assert routes.get_case_set("old-000", db, _actor()).id == "old-000"


@pytest.mark.parametrize("action", ["request", "approve", "changes", "withdraw", "comment", "version"])
def test_expired_draft_rejects_review_writes_before_cleanup(cases_db, monkeypatch, action):
    """确认截止时刻即拒绝人工写入，尚未扫描的请求保持原状，历史仍可查看。"""
    db = cases_db
    _add_case(db)
    draft = db.get(CaseSet, "set")
    deadline = utcnow() + timedelta(minutes=1)
    draft.expires_at = deadline
    draft.generated_count = 1
    db.commit()
    owner = db.get(User, "owner")
    reviewer = db.get(User, "other")
    body = CaseReviewRequestIn(expected_revision=0, assignee_id=reviewer.id)
    if action in ("approve", "changes", "withdraw"):
        result = case_reviews.create_review_request("set", body, _request(), db, owner)
        request_id = result.active_request.id
    before = db.query(Notification).count()
    audits = db.query(AuditLog).count()
    monkeypatch.setattr(case_reviews, "utcnow", lambda: deadline)
    with pytest.raises(AppError) as raised:
        if action == "request":
            case_reviews.create_review_request("set", body, _request(), db, owner)
        elif action in ("approve", "changes"):
            decision = CaseReviewDecisionIn(
                decision="approved" if action == "approve" else "changes_requested",
                note="意见", expected_revision=0,
            )
            case_reviews.decide_review_request("set", request_id, decision, _request(), db, reviewer)
        elif action == "withdraw":
            cancel = CaseReviewWithdrawIn(reason="结束", expected_revision=0)
            case_reviews.withdraw_review_request("set", request_id, cancel, _request(), db, owner)
        elif action == "comment":
            case_reviews.add_review_comment("set", CaseReviewCommentIn(body="评论"), _request(), db, reviewer)
        else:
            case_reviews.create_case_version("set", CaseVersionCreateIn(), _request(), db, owner)
    assert raised.value.code == ErrorCode.VALIDATION
    assert "超时" in raised.value.message
    assert not db.dirty and not db.new
    db.rollback()
    assert db.query(Notification).count() == before
    assert db.query(AuditLog).count() == audits
    assert not db.query(CaseSetVersion).count() and not db.query(CaseReviewComment).count()
    workspace = case_reviews.get_review_workspace("set", db, owner)
    if action in ("approve", "changes", "withdraw"):
        assert workspace.active_request.id == request_id
        assert db.get(CaseReviewRequest, request_id).status == "pending"
    else:
        assert workspace.active_request is None


def test_confirmed_set_keeps_historical_comments_after_old_deadline(cases_db):
    """确认后的评论沿用现有规则，草稿期限不影响已入库版本。"""
    draft = cases_db.get(CaseSet, "set")
    draft.status = "confirmed"
    draft.expires_at = utcnow() - timedelta(minutes=1)
    cases_db.commit()
    case_reviews.add_review_comment(
        "set", CaseReviewCommentIn(body="历史反馈"), _request(), cases_db, _actor(),
    )
    assert cases_db.query(CaseReviewComment).count() == 1


def test_version_lists_skip_snapshots_but_detail_still_loads_them(cases_db):
    """工作台与版本目录均只读摘要，各自保留 50/100 条上限，详情仍可返回原快照。"""
    db = cases_db
    for version in range(1, 103):
        db.add(CaseSetVersion(
            case_set_id="set", version=version, created_by="owner", case_count=1,
            reason="手动存版", snapshot={"cases": [{"name": f"用例{version}"}]},
        ))
    db.commit()
    db.expunge_all()
    queries = []

    def capture(_conn, _cursor, sql, *_args):
        """同时捕获主查询与可能触发的二次懒加载。"""
        if "case_set_versions" in sql.lower():
            queries.append(sql.lower())

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        versions = case_reviews.list_case_versions("set", db, _actor())
        workspace = case_reviews.get_review_workspace("set", db, _actor())
        assert [item.version for item in versions] == list(range(102, 2, -1))
        assert workspace.versions == versions[:50]
        assert versions[0].reason == "手动存版" and versions[0].case_count == 1
        assert len(queries) == 2 and all("snapshot" not in sql for sql in queries)
        detail = case_reviews.get_case_version("set", 102, db, _actor())
        assert "snapshot" in queries[-1] and detail.snapshot == {"cases": [{"name": "用例102"}]}
    finally:
        event.remove(engine, "before_cursor_execute", capture)
