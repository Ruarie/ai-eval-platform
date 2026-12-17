"""用例分批必须在返回乱序、输出截断和异常候选下保持可审核。"""

import json
import time
from threading import Event
from types import SimpleNamespace

import pytest
from shared import case_preview as preview
from shared import casegen

WEIGHTS = {"positive": 100}


def _item(name, **fields):
    """构造一条含真实业务字段的合成用例。"""
    return {"name": name, "strategy": "正向", "priority": "HX", "feature_point": "支付",
            "steps": "1. 选择订单\n2. 发起支付", "expected": "订单状态变更为已支付", **fields}


def _batch(n):
    """批次编号与标题独立，标题不应出现在故障消息中。"""
    return {"target": 1, "title": f"内部标题{n}", "text": f"需求小节{n}"}


def _reply(text, reason="stop", tokens=6):
    """每次调用独立带用量。"""
    return SimpleNamespace(text=text, finish_reason=reason, usage={
        "prompt_tokens": 3, "completion_tokens": tokens - 3, "total_tokens": tokens,
    })


def test_reverse_completion_keeps_progress_order_and_final_source_order():
    """第二批先完成能立即报进度，后续整理不能让网速决定保留哪个分支。"""
    second_reported = Event()
    observed = []

    def invoke(_system, prompt, **_kwargs):
        """只等回调送达，不依赖固定延迟。"""
        if "需求小节1" in prompt:
            assert second_reported.wait(timeout=5)
            return _reply(json.dumps([_item("第一节"), _item("第一节补充")]))
        return _reply(json.dumps([_item("第二节")]))

    def notify(outcome, item):
        """记录完成顺序和进度时已收回的真实候选数。"""
        observed.append((item.plan_index, len(outcome.cases)))
        second_reported.set()

    result = preview.run_generation_batches(
        "合成", 2, WEIGHTS, invoke, deadline_at=time.monotonic() + 90, parallelism=2,
        batches=[_batch(1), _batch(2)], on_batch=notify,
    )
    assert observed == [(1, 1), (0, 3)]
    assert [r.plan_index for r in result.results] == [0, 1]
    assert [case["name"] for case in result.cases] == ["第一节", "第一节补充", "第二节"]
    assert result.usage()["total_tokens"] == 12


@pytest.mark.parametrize("retry", ["", "不是用例", "[", "[]", '[{"name":"不符合","strategy":"反向"}]'])
def test_unusable_retry_keeps_first_complete_item_without_double_charging(retry):
    """第二轮空结果、错格式或者只有停用策略时保留首轮完整项。"""
    first = "[" + json.dumps(_item("已完成", id="模型编号", mapped=True)) + ',{"name":"未完'
    replies = iter([_reply(first, "length"), _reply(retry, tokens=8)])
    result = preview._run_one_batch(
        _batch(1), WEIGHTS, lambda *_a, **_k: next(replies), time.monotonic() + 90, 60,
    )
    assert result.salvaged and result.truncated and result.code is None
    assert result.attempts == 2 and result.usage_available and result.usage["total_tokens"] == 14
    assert result.cases == [_item("已完成")]


def test_no_salvage_on_control_failure():
    """取消与预算控制不能转换成可用结果。"""
    responses = iter([_reply(json.dumps([_item("先返回")]), "length")])

    def invoke(*_args, **_kwargs):
        """在重试准入时模拟取消。"""
        item = next(responses, None)
        if item is None:
            raise preview.PreviewError("CONCURRENCY", "任务已取消")
        return item

    result = preview._run_one_batch(_batch(1), WEIGHTS, invoke, time.monotonic() + 90, 60)
    assert not result.cases and result.code == "CONCURRENCY"


def test_no_provider_call_if_thread_starts_after_deadline():
    """已提交线程抢到时间片时可能已错过整单截止。"""
    result = preview._run_one_batch(
        _batch(1), WEIGHTS, lambda *_a, **_k: pytest.fail("截止后不能开始计费调用"),
        time.monotonic() - 1, 30,
    )
    assert result.code == "TIMEOUT" and result.attempts == 0


def test_bad_configuration_is_not_reported_as_timeout_or_source_text():
    """内部标题和上游文案不进入生成提示。"""
    def fail(*_args, **_kwargs):
        """模拟配置不可用。"""
        raise preview.PreviewError("VALIDATION", "内部模型诊断")

    outcome = preview.run_generation_batches(
        "合成", 2, WEIGHTS, fail, deadline_at=time.monotonic() + 80, parallelism=1,
        batches=[_batch(1), _batch(2)],
    )
    notice = preview.partial_notice(outcome)
    assert "时限" not in notice and "内部" not in notice
    assert "VALIDATION" in notice and "未执行" in notice
    assert [b["status"] for b in preview.generation_batch_summary(outcome)] == ["failed", "not_run"]


def test_distinct_sibling_prompts_without_inventing_new_requirements():
    """短需求拆成多个批次时不能把完全相同的输入重复付费发给模型。"""
    prompts = []

    def invoke(system, prompt, **_kwargs):
        """各批仍使用同一个选择和同一份来源。"""
        prompts.append((system, prompt))
        return _reply(json.dumps([_item(str(len(prompts)))]))

    preview.generate_candidates("合成商城退款", 45, WEIGHTS, invoke, parallelism=1)
    assert len(prompts) == len(set(prompts)) == 3
    assert all("合成商城退款" in user and "正向 100%" in user for _, user in prompts)


def test_salvage_invalid_values_without_promoting_model_state():
    """非法 JSONB、结构占位与非有限值不得污染同批其他行或整个草稿。"""
    hostile = [
        _item({"value": "坏名称"}), _item("非法字符", expected="不能入库\x00"),
        _item("非有限", score=float("inf")), _item("空代理", extras_text="\ud800"),
        _item("过长枚举", priority="x" * 17), _item("非法预期", expected={"code": "错误"}),
    ]
    good = _item("保留这一条", id="模型编号", mapped=True, steps=["提交", "检查订单"])
    payload = json.dumps([*hostile, good])
    for rows in (casegen.parse_cases(payload), casegen.salvage_cases(payload[:-1] + ',{"name":')):
        assert [row["name"] for row in rows] == ["保留这一条"]
        assert "id" not in rows[0] and "mapped" not in rows[0]
        assert rows[0]["steps"] == "1. 提交\n2. 检查订单"


@pytest.mark.parametrize("total", range(1, 81))
def test_plan_strategy_counts_meet_required_coverage_for_every_supported_size(total):
    """将整单拆到最小粒度，仍满足对应规模的策略种类和风险下限。"""
    plan = [{"target": 1}] * total
    targets = casegen.batch_strategy_targets(plan, casegen.STRATEGY_WEIGHTS)
    assert len(targets) == total and all(sum(part.values()) == 1 for part in targets)
    selected = [next(iter(part)) for part in targets]
    selected_cases = [_item(f"合成用例{i}", strategy=casegen.STRATEGY_NAMES[key])
                      for i, key in enumerate(selected)]
    errors = [check for check in casegen.selfcheck(selected_cases, target_count=total)
              if check["level"] == "error"]
    assert not errors


def test_strategy_plan_respects_disabled_and_small_weight_strategies():
    """高权重策略不能挤掉已启用且本次有空间安排的低权重策略。"""
    plan = [{"target": 2}, {"target": 3}]
    weights = {"positive": 1, "negative": 98, "scenario": 1}
    result = casegen.batch_strategy_targets(plan, weights)
    assert [sum(batch.values()) for batch in result] == [2, 3]
    counts = {key: sum(batch.get(key, 0) for batch in result) for key in weights}
    assert counts == {"positive": 1, "negative": 3, "scenario": 1}
    assert not any(batch.keys() - weights.keys() for batch in result)


def test_p0_check_is_independent_of_prompt_excerpts_and_preview_cap():
    """标题预览上限不能成为 P0 免检通道，较长或伪造编号也不能蒙混过关。"""
    source = "\n".join(f"| FR-{i+100} | 说明 | P1 |" for i in range(83))
    source += "\n| FR-401 | " + "字段说明" * 40 + " | P0 |\n- NFR-1011 不可重复 P0"
    source += "\n| FR-402 | P1 |\n| FR-403 | P10 |\n| FR-401 | P0 |"
    source += "\n| FR-701 | P1 | SR-532 必须 P0 |"
    impostors = [_item("FR-4010 不同编号"), _item("NFR-10119 位数不同"), _item("XFR-401")]
    assert casegen.missing_p0_ids(source, impostors) == ["FR-401", "NFR-1011", "SR-532"]
    assert not casegen.missing_p0_ids(source, [_item("fr-401"), _item("NFR-1011"), _item("SR-532")])
    prompt_rules = casegen.requirement_rules(source)
    assert len(prompt_rules) <= 80 and any("FR-401" in s and "P0" in s for s in prompt_rules)


def test_oversupply_favors_true_p0_over_invented_hx_and_keeps_original_order():
    """按上限整理时先保原文 P0 和真实编号，不能由模型编出的核心编号挤掉。"""
    source = "FR-102 退款 P1\nFR-103 已支付 P0\nFR-104 已退款 P0"
    rows = [_item("未说明规则 FR-900"), _item("FR-102 退款操作"), _item("FR-103 已付款", priority="FHX"),
            _item("FR-104 成功退款", priority="FHX")]
    cases, checks, stats = casegen.prepare_generated_cases(rows, 2, WEIGHTS, source)
    assert cases == rows[2:]
    assert stats["dropped_over_quota"] == 2 and not any(c["code"] == "missing_p0" for c in checks)
    cases, _, _ = casegen.prepare_generated_cases(rows, 3, WEIGHTS, source)
    assert cases == rows[1:]


@pytest.mark.parametrize("difference", [
    {"module": "其他模块"}, {"submodule": "零售"}, {"feature_point": "验收新规则"},
    {"test_type": "体验"}, {"strategy": "边界"}, {"priority": "YC"},
    {"precondition": "财务用户已登录"}, {"区域限制": {"地区": ["华北"]}},
    {"steps": "1. 切换为采购员\n2. 发起支付"}, {"expected": "订单状态变更为已发货"},
    {"steps": "1. 选择金额小于额度的订单\n2. 发起支付"},
])
def test_same_title_cannot_erase_different_business_branch(difference):
    """模型经常复用标题。中文角色、前提、输出、扩展和策略差异都保留。"""
    base = _item("普通用户提交完整订单后支付成功")
    rows = [base, {**base, **difference}]
    assert casegen.reduce_wording_duplicates(rows) == (rows, 0)


def test_inclusive_limits_guide_generation_and_flag_missing_real_inputs():
    """编号、阈值原文和预期都写了上限下限，不代表实际测过。"""
    source = "FR-103 P0 退款金额必填，范围为1到500元（含两端），超出范围提示金额超限。"
    _, user = casegen.build_prompts(source, 12)
    assert "下限 1元" in user and "上限 500元" in user and "低于下限" in user and "高于上限" in user
    row = _item("上限申请退款", steps="1. 打开退款页\n2. 输入500元并提交", feature_point=source,
                expected="1元至500元退款成功")
    other = _item("其他编号", steps="1. 输入1元\n2. 输入501元", feature_point="FR-899 下单")
    warnings = casegen.quality_warnings([row, other], source)
    warning = next(w for w in warnings if w["code"] == "requirement_branch_gap")
    assert warning["level"] == "warning"
    assert all(label in warning["message"] for label in ("FR-103", "下限 1元", "低于下限", "高于上限"))
    assert "上限 500元" not in warning["message"]
    cases = [row, *[{**row, "steps": f"1. 输入{amount}元\n2. 提交"} for amount in ("1", "0.99", "500.01")]]
    assert not any(w["code"] == "requirement_branch_gap" for w in casegen.quality_warnings(cases, source))


def test_range_hints_respect_focus_weights_and_explicit_scope():
    """不从版本、日期、参考文案或其他批次臆造边界，不让仅正向请求生成越界分支。"""
    source = "FR-102 日期为2026-12-17，版本3.1~4.0\nFR-103 时长为1至7天（含首尾）"
    _, focus = casegen.build_prompts(source, 2, focus=["FR-102 日期"])
    assert "下限 1天" not in focus
    _, positive = casegen.build_prompts(source, 2, weights=WEIGHTS)
    assert "下限 1天" in positive and "高于上限" not in positive
    assert not casegen.quality_warnings([], "FR-102 日期为2026-12-17，版本3.1~4.0")
    source = "FR-102 P0 测试周期为3-5天，具体是否包含两端待定。"
    assert not casegen.quality_warnings([], source)


def test_same_rule_distinct_initial_status_does_not_trigger_duplicate_warning():
    """同一限制分别测试两个不可退款状态时不能误报为同义改写。"""
    cases = [_item(f"{state}订单申请退款被拒绝且不生成退款记录", feature_point="FR-102 状态限制",
                   steps=f"1. 打开{state}订单\n2. 提交退款", expected="提示状态不允许退款")
             for state in ("未支付", "已退款")]
    assert not any(w["code"] == "near_duplicate" for w in casegen.quality_warnings(cases))


def test_optional_exception_needs_a_distinct_action_not_a_copied_rule():
    """原文的免填分支不能靠复制整段需求或其他编号抵扣。"""
    source = "FR-301 选择“企业”时税号必填，选择“个人”税号可不填。"
    _, user = casegen.build_prompts(source, 6)
    assert "单独验证「个人」" in user
    cases = [_item("企业缺少税号被拒绝", feature_point=source,
                   steps="1. 选企业\n2. 税号留空并提交", expected="提示税号必填，拒绝提交"),
             _item("个人申请", feature_point="FR-199", steps="1. 选个人\n2. 税号留空并提交")]
    warnings = casegen.quality_warnings(cases, source)
    assert any("个人" in check["message"] and check["code"] == "requirement_branch_gap" for check in warnings)
    cases[1]["feature_point"] = "FR-301 免填"
    assert not any(check["code"] == "requirement_branch_gap" for check in casegen.quality_warnings(cases, source))


def test_positive_rejection_is_flagged_without_reclassifying():
    """配额不是改写策略的理由，超限拒绝不能通过改标签变成成功路径。"""
    cases = [_item("超过上限时提交", expected="提示金额超限且不保存"),
             _item("正常提交", expected="提交成功，未显示失败提示"),
             _item("必填金额留空", expected="不能提交，订单状态不变，不生成退款记录")]
    checks = casegen.quality_warnings(cases)
    issue = next(check for check in checks if check["code"] == "strategy_mismatch")
    assert issue["level"] == "warning" and "第1条" in issue["message"] and "第2条" not in issue["message"]
    assert "第3条" in issue["message"]
    assert cases[0]["strategy"] == "正向"


def test_dense_focus_can_borrow_spare_capacity_without_adding_model_calls():
    """同节中明确并列条件、必填和闭区间较多的子批次可调入相邻余量。"""
    source = (
        "FR-101 P0 仅允许本人发起申请，非本人申请被拒绝。\n"
        "FR-102 P0 仅已支付状态可提交，未支付或已退款订单禁止提交。\n"
        "FR-103 P0 金额必填，范围为1到500元（含两端）。\n"
        "FR-104 P1 展示历史记录。\nFR-105 P1 按时间排序。\nFR-106 P1 查询明细。"
    )
    plan = casegen.plan_generation_batches(source, 18)
    assert [batch["target"] for batch in plan] == [10, 8]
    assert [line for batch in plan for line in batch["focus"]] == casegen.requirement_rules(source)
    assert all(1 <= batch["target"] <= 15 for batch in plan)
    assert [batch["target"] for batch in casegen.plan_generation_batches(source, 30)] == [15, 15]


def test_alternate_states_need_independent_evidence_and_incomplete_cases_remain_pending():
    """仅把并列条件抄在测试点里，不能声明两个状态都测试过。"""
    source = "FR-102 P0 未支付或已退款订单禁止提交。"
    row = _item("未支付订单提交", steps="1. 打开未支付订单\n2. 提交", feature_point=source, expected="")
    cases, checks, _ = casegen.prepare_generated_cases([row], 1, source_text=source)
    assert cases and casegen.mark_pending_complete(cases[0])["pending_complete"]
    assert any(c["code"] == "incomplete_candidates" and c["level"] == "warning" for c in checks)
    assert any("已退款" in c["message"] and c["code"] == "requirement_branch_gap" for c in checks)
    complete = _item("订单已退款", feature_point=source, steps="1. 打开已退款订单\n2. 提交")
    assert not any(c["code"] == "requirement_branch_gap" for c in casegen.quality_warnings([row, complete], source))


def test_off_strategy_batches_are_visible_failures_without_losing_good_rows():
    """只返回未选策略时该批没有可用候选，不计完整返回。"""
    outs = iter([
        _reply(json.dumps([_item("剔除", strategy="反向")])),
        _reply(json.dumps([_item("保留"), _item("未选", strategy="场景")])),
    ])
    outcome = preview.run_generation_batches(
        "合成", 2, WEIGHTS, lambda *_a, **_k: next(outs),
        deadline_at=time.monotonic() + 35, parallelism=1, batches=[_batch(1), _batch(2)],
    )
    assert [b["status"] for b in preview.generation_batch_summary(outcome)] == ["failed", "partial"]
    assert outcome.cases == [_item("保留")]
    assert outcome.parse_stats()["dropped_unknown_strategy"] == 2
    assert "1/2 批成功" in preview.partial_notice(outcome)


def test_malformed_text_and_unknown_vendor_labels_do_not_leak():
    """错误类型、厂商原文及不合法协议值都不能透传到任务和草稿。"""
    def malformed(*_a, **_k):
        """模拟上游返回非文本正文。"""
        return _reply({"untrusted": "上游原文"})

    result = preview._run_one_batch(_batch(1), WEIGHTS, malformed, time.monotonic() + 50, 30)
    assert result.code == "UPSTREAM" and not result.cases
    outcome = preview.GenerationOutcome(
        total=1, results=[preview.BatchResult(title="内部", code="VALIDATION", message="内部诊断")],
    )
    assert "内部" not in preview.describe_failure(outcome, 10)[1]
    outcome.results[0].code = "内部错误"
    assert "内部" not in preview.partial_notice(outcome)
    assert "内部" not in preview.describe_failure(outcome, 10)[1]


def test_truncated_attempts_prefer_the_more_complete_valid_set():
    """二次截断只剩一个缺预期的对象，仍应保住首轮多条完整用例。"""
    first = json.dumps([_item("A"), _item("B")])[:-1] + ',{"name":"C'
    second = json.dumps([_item("不完整", expected="")])[:-1] + ',{"name":"D'
    replies = iter([_reply(first, "length"), _reply(second, "length")])
    result = preview._run_one_batch(
        _batch(1), WEIGHTS, lambda *_a, **_k: next(replies), time.monotonic() + 90, 60,
    )
    assert result.cases == [_item("A"), _item("B")]
    assert result.salvaged and result.attempts == 2


@pytest.mark.parametrize("length,duplicate", [(7, False), (8, True), (9, True)])
def test_near_duplicate_keeps_exact_common_substring_threshold(length, duplicate):
    """连续八个字符才触发同测试点提示，复用词袋不能改变原来的边界。"""
    prefix = "合成订单状态变更后"[:length]
    cases = [_item(prefix + suffix) for suffix in ("支付明细根据既定流程记录到账", "仓库库存同步入库并通知采购员")]
    assert bool(casegen._near_duplicate_messages(cases)) is duplicate


def test_no_repeat_rule_does_not_imply_an_absolute_counter_value():
    """禁止重复发生只限制增量，总次数要有额外需求证据。"""
    source = "FR-303 P0 再次操作时提示已受理，不重复发放优惠券。"
    cases = [_item("重复申请", expected="发放优惠券次数为0"),
             _item("再次提交", expected="发放优惠券次数与提交前一致")]
    checks = casegen.quality_warnings(cases, source)
    check = next(w for w in checks if w["code"] == "invented_constraint")
    assert "第1条" in check["message"] and "第2条" not in check["message"]
    assert check["level"] == "warning"
    assert not casegen.quality_warnings(cases, source + "本次发放优惠券次数为0。")
