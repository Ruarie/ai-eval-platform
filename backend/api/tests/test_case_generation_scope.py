"""生成范围基于真实批次与保留候选，不把截断来源或编号提及当成覆盖。"""

import json
from types import SimpleNamespace

from shared.case_preview import PreviewError, generate_candidates
from shared.casegen import batch_requirement_excerpt, clip_source

_WEIGHTS = {"positive": 100}


def test_scope_projects_failed_and_not_started_sections_in_order():
    """配置失败后未提交的批次与已经失败的批次分开，并只给这些批次的原文。"""
    source = "## 4.1 登录\nFR-101 验证码错误提示\n## 4.2 支付\nFR-201 支付等待超时\n## 4.3 报表\nFR-301 暂停导出"
    calls = []

    def reply(_system, prompt, **_kwargs):
        """首批返回真实编号线索；第二批模拟停队错误。"""
        calls.append(prompt)
        if "支付等待超时" in prompt:
            raise PreviewError("VALIDATION", "仅留在内部的模型异常")
        return SimpleNamespace(text=json.dumps([{"name": "FR-101 提示", "strategy": "positive"}]))

    result = generate_candidates(source, 6, _WEIGHTS, reply, parallelism=1)
    scope = result["generation_scope"]
    assert len(calls) == 2
    assert [batch["id"] for batch in scope["batches"]] == ["batch-1", "batch-2", "batch-3"]
    assert [batch["status"] for batch in scope["batches"]] == ["completed", "failed", "not_run"]
    assert scope["batches"][0]["candidate_count"] == 1
    assert "source_text" not in scope["batches"][0]
    assert "FR-201 支付等待超时" in scope["batches"][1]["source_text"]
    assert "FR-301 暂停导出" in scope["batches"][2]["source_text"]
    assert "模型异常" not in str(scope)
    assert [rule["candidate_count"] for rule in scope["requirements"]] == [1, 0, 0]


def test_only_reads_clipped_source_and_marks_partial_batch():
    """长度截断后抢救出候选不冒充完整返回，尾部规则不进入关联索引。"""
    source, truncated = clip_source("FR-101 到期必须拒绝\n".ljust(20000) + "\nFR-102 尾部不得读取")

    def reply(*_args, **_kwargs):
        """模拟仍被截断、但存在完整候选对象的响应。"""
        return SimpleNamespace(text='[{"name":"REQ-001 无关场景","strategy":"positive"}, {', finish_reason="length")

    result = generate_candidates(source, 1, _WEIGHTS, reply)
    scope = result["generation_scope"]
    assert truncated and len(result["items"]) == 1
    assert scope["batches"][0]["status"] == "partial"
    assert [(row["evidence"], row["candidate_count"]) for row in scope["requirements"]] == [("FR-101 到期必须拒绝", 0)]


def test_batch_excerpt_returns_only_focus_with_original_details():
    """焦点是提示词中的缩略行；补生成应拿回原行的业务条件。"""
    source = "前面小节的普通说明\n| FR-012 | 对账  保留空白 |\n| FR-013 | 成功 |"
    assert batch_requirement_excerpt({"text": source, "focus": ["FR-012 对账 保留空白"]}) == "| FR-012 | 对账  保留空白 |"
    assert batch_requirement_excerpt({"text": source, "focus": ["不存在的焦点"]}) == source
