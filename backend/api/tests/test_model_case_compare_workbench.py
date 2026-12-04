"""双模型工作台：原文证据、完整保守对照、真实用量及隔离 ORM 契约。"""

import json
import time
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from shared.case_compare_workbench import (
    alignment_rows,
    prepare_source,
    quality_findings,
    source_digest,
    validate_evidence,
    workbench_comparison,
)
from shared.case_preview import PreviewError, _run_one_batch, run_compare
from sqlalchemy import JSON, MetaData
from sqlalchemy.dialects.postgresql import JSONB

from app.errors import AppError, ErrorCode
from app.models import CaseAiJob, CaseItem, CaseSet, ProtocolProfile, StoredFile, User
from app.routers import cases as routes
from app.schemas import CaseAiCompareIn, CaseCompareSourceIn, CaseConfirmIn, CaseSetFromCandidatesIn
from app.services.generation_records import public_job_request
from tests import test_cases_audit as case_fixtures

cases_db = case_fixtures.cases_db


def _case(**overrides):
    """完整样本的扩展值、大小写和空白都作为业务内容保留。"""
    return {"module": "订单", "submodule": "审批", "feature_point": "REQ-001 审批权限",
            "name": "成员审批订单", "precondition": "成员是订单属主", "strategy": "正向",
            "steps": "1. 打开待审批订单\n2. 点击审批", "expected": "订单变为已审批",
            "priority": "HX", "test_type": "权限", **overrides}


def _profiles(db):
    """复用真实用户库，仅补 SQLite 适配的协议档表，不读取环境连接。"""
    metadata = MetaData()
    User.__table__.to_metadata(metadata)
    table = ProtocolProfile.__table__.to_metadata(metadata)
    for column in table.columns:
        if isinstance(column.type, JSONB):
            column.type = JSON()
    table.create(db.get_bind(), checkfirst=True)
    db.add_all([
        ProtocolProfile(id="a", name="平台样例", protocol="openai_chat", model="model-a",
                        base_url="https://unit.invalid", usages=["agent"]),
        ProtocolProfile(id="b", name="个人样例", protocol="openai_chat", model="model-b",
                        base_url="https://unit.invalid", usages=["agent"], visibility="personal", owner_id="owner"),
    ])
    db.commit()


def test_source_unicode_offsets_and_original_evidence_not_rewritten():
    """emoji 占一个码点，空行/CRLF/表格及列表原值均可按区间回查。"""
    source = "# 需求😀\r\n  | FR-101 | 成员必须是订单属主 |\r\n\n- 输入金额不得为负数\n正文不假装新规则\n"
    prepared = prepare_source(source)
    assert prepared["source_text"] == source
    assert prepared["source_sha256"] == source_digest(source)
    assert len(prepared["requirements"]) == 2
    for row in prepared["requirements"]:
        assert source[row["start"]:row["end"]] == row["evidence"]
    assert prepared["requirements"][0]["start"] == source.index("|")
    validate_evidence(source, prepared["requirements"])


def test_source_candidate_and_long_line_limits_are_explicit():
    """超限不截掉单条证据再伪装完整候选，原文和截断旗标独立。"""
    source = "\n".join(f"- 必须核对第 {index} 条规则" for index in range(81))
    prepared = prepare_source(source, True)
    assert len(prepared["requirements"]) == 80
    assert prepared["requirements_truncated"] is True
    assert prepared["source_truncated"] is True
    long = prepare_source("必须" + "原文" * 1100)
    assert long["requirements"] == [] and long["requirements_truncated"] is True


@pytest.mark.parametrize("change", [
    {"id": ""}, {"id": "bad id"}, {"title": " "}, {"evidence": "改写规则"},
    {"start": True}, {"start": 0.0}, {"start": -1}, {"end": 1000},
    {"end": 0}, {"evidence": "原" * 2001}, {"title": "摘" * 301},
])
def test_invalid_evidence_never_becomes_generation_rule(change):
    """严格区间和原值校验先于模型调用，摘要不得替换证据。"""
    source = "必须核对审批权限"
    row = {**prepare_source(source)["requirements"][0], **change}
    with pytest.raises(ValueError):
        validate_evidence(source, [row])


def test_evidence_limits_duplicates_and_non_lists():
    """即便每条原文真实，重复编号/过量引用也不能扩大本轮范围。"""
    source = "必须" + "核对" * 498
    row = prepare_source(source)["requirements"][0]
    for rows in ([row, row], [dict(row, id=f"REQ-{i}") for i in range(81)], False,
                 [dict(row, id=f"REQ-{i}") for i in range(21)]):
        with pytest.raises(ValueError):
            validate_evidence(source, rows)


@pytest.mark.parametrize("overrides", [
    {"precondition": "成员不是订单属主"}, {"steps": "1. 打开订单\n2. 点击撤回"},
    {"strategy": "反向"}, {"module": "付款"}, {"submodule": "跨部门审批"},
    {"priority": "BJ"}, {"test_type": "金额边界"}, {"审批角色": "管理员"},
    {"extras": {"输入": 0}}, {"name": "成员审批订单", "实际输入": "A  B"},
])
def test_same_point_different_branch_not_force_aligned(overrides):
    """相同名称和编号不能覆盖前提、动作、策略或真实扩展承载的分支差异。"""
    rows = alignment_rows([_case()], [_case(**overrides)])
    assert [(row["a_index"], row["b_index"]) for row in rows] == [(0, None), (None, 0)]


def test_expected_difference_is_hint_not_semantic_conflict():
    """仅预期文案不同时可以并列核对，但不输出冲突、漏测或胜者断言。"""
    comparison = workbench_comparison([_case()], [_case(expected="订单仍待审批")], [])
    row = comparison["alignment_rows"][0]
    assert row["kind"] == "possible" and row["expected_diff"] is True
    assert not {"winner", "coverage", "conflicts"} & comparison.keys()


def test_alignment_keeps_every_case_once_and_true_extensions():
    """整组稳定一对一，重复候选也完整展示；嵌套业务扩展不当成身份元数据。"""
    left = [_case(), _case(), _case(extras={"金额": 0, "成功": False}), _case(name="未匹配分支")]
    right = [_case(id="server-id"), _case(), _case(extras={"金额": "0", "成功": False})]
    rows = alignment_rows(left, right)
    assert sorted(row["a_index"] for row in rows if row["a_index"] is not None) == list(range(len(left)))
    assert sorted(row["b_index"] for row in rows if row["b_index"] is not None) == list(range(len(right)))
    assert rows[0]["kind"] == rows[1]["kind"] == "exact"
    assert next(row for row in rows if row["a_index"] == 2)["b_index"] is None


def test_findings_with_actual_value_and_requirement_links_are_only_hints():
    """缺字段、笼统预期附具体原值；无候选不产生双方漏测结论。"""
    source = "FR-101 订单必须经过属主审批\nFR-102 必须核对金额"
    rules = prepare_source(source)["requirements"]
    comparison = workbench_comparison([_case(feature_point="FR-101 订单审批")], [], rules)
    assert comparison["requirement_links"][0]["a_candidates"][0]["case_index"] == 0
    assert "编号" in comparison["requirement_links"][0]["a_candidates"][0]["reason"]
    assert comparison["requirement_links"][1]["a_candidates"] == []
    findings = quality_findings([_case(submodule="", expected="成功", steps="提交")], "a")
    assert {row["code"] for row in findings} == {"missing_field", "vague_expected", "step_structure"}
    assert next(row for row in findings if row["code"] == "vague_expected")["evidence"] == "成功"


def test_compare_uses_common_prompts_snapshot_and_no_connection_projection():
    """隔离替身接收相同原文/规则/预算，返回真实用量标志而非虚构零分。"""
    source = "FR-101 订单必须经过属主审批"
    rules = prepare_source(source)["requirements"]
    profiles = [SimpleNamespace(id=side, name=side, model=side, protocol="openai_chat",
                                base_url="https://private.invalid", encrypted_key="SECRET_SENTINEL") for side in ("a", "b")]
    calls = []

    def call(profile, system, user, **kwargs):
        """纯内存模型，不发网络请求。"""
        calls.append((profile.id, system, user, kwargs))
        return SimpleNamespace(text=json.dumps([_case()], ensure_ascii=False), finish_reason="stop",
                               usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
                               raw={"usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}})

    result = run_compare(profiles, source, 1, {"positive": 100}, call,
                         confirmed_requirements=rules, source_truncated=True)
    assert len(calls) == 2 and calls[0][1:3] == calls[1][1:3]
    assert calls[0][3]["max_tokens"] == calls[1][3]["max_tokens"]
    assert "REQ-001" in calls[0][2]
    assert result["snapshot"]["confirmed_requirements"] == rules
    assert result["snapshot"]["source_truncated"] is True
    assert all(run["usage_available"] for run in result["runs"])
    assert all(run["generation_config"]["batches"][0]["attempts"] == 1 for run in result["runs"])
    assert "private.invalid" not in str(result) and "SECRET_SENTINEL" not in str(result)


@pytest.mark.parametrize("raw,available", [
    ({}, False), ({"usage": {}}, False), ({"usage": {"prompt_tokens": 10}}, False),
    ({"usage": {"prompt_tokens": 0, "completion_tokens": 0}}, True),
    ({"usage": {"input_tokens": 3, "output_tokens": 4}}, True),
    ({"usage": {"prompt_tokens": True, "completion_tokens": 3}}, False),
])
def test_provider_usage_missing_or_invalid_is_not_measured(raw, available):
    """raw 缺用量时适配器规范化补的零不作为实测证据。"""
    def call(*_args, **_kwargs):
        """所有用量仅为测试内存值。"""
        return SimpleNamespace(text=json.dumps([_case()]), finish_reason="stop", raw=raw,
                               usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})

    result = _run_one_batch({"title": "单批", "text": "需求", "target": 1}, {"positive": 100},
                            call, time.monotonic() + 100, 100)
    assert result.usage_available is available


def test_retry_missing_usage_does_not_report_partial_sum_as_total():
    """已调用的重试异常，即使抢救首次结果，也不能宣称掌握整批用量。"""
    calls = []

    def call(*_args, **_kwargs):
        """首次返回可抢救截断结果，重试报受控错误。"""
        calls.append(1)
        if len(calls) == 2:
            raise PreviewError("TIMEOUT", "重试超时")
        return SimpleNamespace(text=json.dumps([_case()]), finish_reason="length",
                               usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30})

    result = _run_one_batch({"title": "单批", "text": "需求", "target": 1}, {"positive": 100},
                            call, time.monotonic() + 100, 100)
    assert result.cases and result.attempts == 2 and result.usage_available is False


def test_prepare_route_clips_without_model_or_entity_write(cases_db, monkeypatch):
    """准备来源只读，长正文显式裁剪且末尾规则不得进入本轮候选。"""
    monkeypatch.setattr(routes, "call_agent_model", lambda *_a, **_k: pytest.fail("准备不调用模型"))
    source = "FR-101 订单必须审批\n" + "文本" * 10000 + "\nFR-102 退款必须校验"
    result = routes.prepare_compare_source(CaseCompareSourceIn(source_text=source), cases_db, case_fixtures._actor())
    assert result["source_text"] == source[:20000] and result["source_truncated"] is True
    assert not any("FR-102" in row["evidence"] for row in result["requirements"])
    assert cases_db.query(CaseAiJob).count() == 0 and cases_db.query(CaseSet).count() == 1


def test_prepare_route_checks_file_ownership_before_read(cases_db):
    """任意来源文件 ID 不扩大权限，准备接口与既有生成共享同一守卫。"""
    cases_db.add(StoredFile(id="foreign", filename="需求.docx", uploaded_by="other", size_bytes=1,
                            sha256="0" * 64, storage_path="/must-not-read/private.bin"))
    cases_db.commit()
    with pytest.raises(AppError) as caught:
        routes.prepare_compare_source(CaseCompareSourceIn(source_doc_id="foreign"), cases_db, case_fixtures._actor())
    assert caught.value.code == ErrorCode.UNAUTHORIZED


def test_queue_detail_retry_preserve_validated_evidence_and_permissions(cases_db):
    """同一快照经入队/详情/重试保留；权限变化时拒绝重试，不产生新作业。"""
    _profiles(cases_db)
    source = "FR-101 订单必须审批"
    prepared = prepare_source(source)
    body = CaseAiCompareIn(source_text=source, profile_ids=["a", "b"], max_count=2,
                           source_sha256=prepared["source_sha256"], confirmed_requirements=prepared["requirements"])
    user = cases_db.get(User, "owner")
    queued = routes.ai_compare_cases(body, cases_db, user)
    job = cases_db.get(CaseAiJob, queued["job_id"])
    assert job.payload["confirmed_requirements"] == prepared["requirements"]
    detail = routes.get_case_ai_job(job.id, cases_db, user)
    assert detail["request"]["source_sha256"] == prepared["source_sha256"]
    assert detail["request"]["confirmed_requirements"] == prepared["requirements"]
    job.status = "failed"
    cases_db.commit()
    retry = routes.retry_case_ai_job(job.id, cases_db, user)
    retried = cases_db.get(CaseAiJob, retry["job_id"])
    assert retried.id != job.id and retried.payload == job.payload
    cases_db.get(ProtocolProfile, "b").owner_id = "other"
    cases_db.commit()
    with pytest.raises(AppError):
        routes.retry_case_ai_job(job.id, cases_db, user)
    assert cases_db.query(CaseAiJob).count() == 2


def test_source_drift_or_bad_evidence_rejected_before_queue(cases_db):
    """正文指纹漂移和证据改写分属并发/校验错误，均不入队。"""
    _profiles(cases_db)
    source = "FR-101 订单必须审批"
    prepared = prepare_source(source)
    for values, code in [
        ({"source_sha256": source_digest(source + "变更")}, ErrorCode.CONCURRENCY),
        ({"confirmed_requirements": [dict(prepared["requirements"][0], evidence="不存在的原文")]}, ErrorCode.VALIDATION),
    ]:
        body = CaseAiCompareIn(source_text=source, profile_ids=["a", "b"], **values)
        with pytest.raises(AppError) as caught:
            routes.ai_compare_cases(body, cases_db, cases_db.get(User, "owner"))
        assert caught.value.code == code
    assert cases_db.query(CaseAiJob).count() == 0


def test_history_projection_never_truncates_evidence_into_false_span():
    """固定投影不透传凭据，坏历史区间/SHA/过长证据直接剔除而非改写。"""
    source = "必须检查"
    row = prepare_source(source)["requirements"][0]
    payload = {"source_text": source, "source_sha256": source_digest(source),
               "confirmed_requirements": [dict(row, api_key="SECRET_SENTINEL"),
                                          dict(row, id="BAD", end=100), dict(row, id="LONG", evidence="原" * 2001)],
               "headers": {"Authorization": "SECRET_SENTINEL"}}
    result = public_job_request(payload)
    assert result["confirmed_requirements"] == [row] and "SECRET_SENTINEL" not in str(result)
    assert "source_sha256" not in public_job_request({"source_sha256": "x" * 64})


def test_history_projection_drops_duplicate_ids_and_total_evidence_over_budget():
    """同段原文的重复引用也须计累计预算，坏条目不能占掉合法条目的编号。"""
    source = "必须" + "核对" * 499
    row = {"id": "R", "title": "检查", "evidence": source, "start": 0, "end": len(source)}
    rows = [dict(row, end=1), row, dict(row, title="重复编号")]
    rows.extend(dict(row, id=f"R-{index}") for index in range(20))
    result = public_job_request({"source_text": source, "confirmed_requirements": rows})
    projected = result["confirmed_requirements"]
    assert len(projected) == 20 and projected[0] == row
    assert len({item["id"] for item in projected}) == len(projected)
    assert sum(len(item["evidence"]) for item in projected) == 20_000
    validate_evidence(source, projected)


@pytest.mark.parametrize("rows", [False, [{"id": "R", "title": "规则", "evidence": "必须", "start": True, "end": 2}]])
def test_schema_rejects_boolean_evidence_or_offset(rows):
    """JSON 类型必须真实，布尔值不能通过整数转换取得来源区间。"""
    with pytest.raises(ValidationError):
        CaseAiCompareIn(source_text="必须", profile_ids=["a", "b"], confirmed_requirements=rows)


def test_merged_candidates_save_new_draft_without_inheriting_review(cases_db):
    """业务扩展/不同分支完整保存，作业评分和人工覆盖判断不是新草稿的评审证据。"""
    cases_db.add(CaseAiJob(id="compare", user_id="owner", kind="compare", status="succeeded",
                           result={"comparison": {"scores": [{"score": 100}]}, "checks": [{"kind": "ai_review", "score": 100}]}))
    cases_db.commit()
    body = CaseSetFromCandidatesIn(name="合并草稿", source_job_id="compare", cases=[
        _case(**{"审批角色": "属主", "金额": 0}), _case(precondition="不是属主", strategy="反向", **{"审批角色": "非属主", "启用": False}),
    ])
    saved = routes.create_case_set_from_candidates(body, case_fixtures._request(), cases_db, case_fixtures._actor())
    assert saved.status == "generated" and saved.confirmed_count == 0 and saved.generated_count == 2
    assert len(saved.cases) == 2 and saved.cases[0]["金额"] == 0 and saved.cases[1]["启用"] is False
    assert not any(check.get("kind") == "ai_review" for check in saved.checks)
    rows = cases_db.query(CaseItem).filter(CaseItem.case_set_id == saved.id).all()
    rows[0].expected = ""
    cases_db.commit()
    with pytest.raises(AppError) as caught:
        routes.confirm_case_set(saved.id, CaseConfirmIn(ok=True, expected_revision=1),
                                case_fixtures._request(), cases_db, case_fixtures._actor())
    assert caught.value.code == ErrorCode.VALIDATION and "cases" in caught.value.fields
    assert cases_db.get(CaseSet, saved.id).status == "generated"
