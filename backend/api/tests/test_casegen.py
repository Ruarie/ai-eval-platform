"""用例生成 Skill 纯函数单测（M2 W8 / PRD 5.4.1）。

正本位于 shared 包（纯函数零依赖），按文件路径加载，CI 覆盖 worker
与 api 共用的生成口径；覆盖 prompt 组装、容错解析、配比校正与自检红字规则。
"""

import importlib.util
import json
from pathlib import Path

import pytest

# 共用用例生成纯函数路径：backend/shared/casegen.py
_CASEGEN_PATH = Path(__file__).resolve().parents[2] / "shared" / "casegen.py"
_spec = importlib.util.spec_from_file_location("shared_casegen", _CASEGEN_PATH)
casegen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(casegen)


def test_build_prompts_contains_ratio_and_source():
    # prompt 必须包含六策略配比说明与来源文档
    system, user = casegen.build_prompts("登录模块需求", 45)
    assert "正向" in system and "反向" in system and "边界" in system
    assert "等价类" in system and "状态迁移" in system and "场景" in system
    assert "只输出一个 JSON 数组" in system
    assert "45" in user and "登录模块需求" in user
    for key, weight in casegen.STRATEGY_WEIGHTS.items():
        assert f"{casegen.STRATEGY_NAMES[key]} {weight}%" in user


def test_build_prompts_guides_risk_traceability_and_observable_cases():
    """两条生成路径共用风险驱动原则，参考 designing-functional-tests（MIT）。"""
    # https://github.com/jaktestowac/awesome-copilot-for-testers/blob/main/skills/designing-functional-tests/SKILL.md
    system, _ = casegen.build_prompts("支付需求", 10)
    assert "高风险流程覆盖正向、反向、边界、权限及中断恢复" in system
    assert "每条用例只验证一个明确行为" in system
    assert "feature_point 要能追溯到需求" in system
    assert "steps 至少写成两行" in system
    assert "steps（可执行操作步骤）" in system
    assert "expected 至少 6 个字" in system
    assert "需求未给出确定预期时不要编造" in system


def test_generation_uses_five_business_classifications_without_changing_strategy_contract():
    """分类与六策略分离，八字段仍复用原 JSON 键，不把退役 ZD 加进新生成提示。"""
    system, _ = casegen.build_prompts("订单状态需求", 10)
    assert casegen.CASE_CLASSIFICATION_VALUES == ("HX", "FHX", "BJ", "BL", "YC")
    assert "priority（用例分类" in system
    assert "分类不是测试策略" in system
    for key, label in [("module", "模块"), ("submodule", "子模块"), ("feature_point", "测试点描述"),
                       ("name", "用例描述"), ("precondition", "前提条件"), ("steps", "可执行操作步骤"), ("expected", "预期结果")]:
        assert f"{key}（{label}" in system
    for value in ["HX", "FHX", "BJ", "BL", "YC"]:
        assert f"{value}（" in system
    assert "ZD（" not in system
    assert "高风险流程覆盖正向、反向、边界、权限及中断恢复" in system
    assert casegen.parse_cases('[{"name":"保留旧中断用例","strategy":"state","priority":"ZD"}]')[0]["priority"] == "ZD"


def test_parse_cases_tolerates_fences_and_prose():
    # 允许代码围栏与首尾解释文字
    raw = '好的，以下是用例：\n```json\n[{"name": "登录成功", "strategy": "正向"}]\n```\n以上共 1 条。'
    cases = casegen.parse_cases(raw)
    assert len(cases) == 1 and cases[0]["name"] == "登录成功"


def test_parse_cases_rejects_invalid_payload():
    import pytest

    with pytest.raises(ValueError):
        casegen.parse_cases("完全不是 JSON 的输出")
    with pytest.raises(ValueError):
        casegen.parse_cases('{"name": "对象而非数组"}')
    with pytest.raises(ValueError):
        casegen.parse_cases("[{\"strategy\": \"正向\"}]")  # 无 name 的条目被过滤后为空


def test_rebalance_keeps_valid_branches_when_total_is_within_limit():
    """单策略超过软配额不删有效分支，总数内保留全部结果并交给自检提示失衡。"""
    cases = [{"name": f"用例{i}", "strategy": "正向"} for i in range(40)]
    cases += [{"name": f"反用例{i}", "strategy": "反向"} for i in range(5)]
    result = casegen.rebalance_by_strategy(cases, 45)
    positives = [c for c in result if c["strategy"] == "正向"]
    negatives = [c for c in result if c["strategy"] == "反向"]
    assert len(positives) == 40
    assert len(negatives) == 5
    assert len(result) <= 45


def test_rebalance_uses_requested_weights_and_excludes_zero_weight():
    """全正向请求不能再被默认正向四成配额截断，零配额策略不得混入。"""
    cases = [{"name": f"正向{i}", "strategy": "正向"} for i in range(20)]
    cases += [{"name": "反向", "strategy": "反向"}]
    result = casegen.rebalance_by_strategy(cases, 20, {"positive": 100})
    assert len(result) == 20
    assert all(case["strategy"] == "正向" for case in result)


def test_rebalance_excludes_unknown_strategy():
    """模型给出未定义策略时不能绕过用户选择进入候选。"""
    cases = [
        {"name": "未知策略", "strategy": "任意新策略"},
        {"name": "未选策略", "strategy": "反向"},
        {"name": "已选策略", "strategy": "正向"},
    ]
    assert casegen.rebalance_by_strategy(cases, 3, {"positive": 100}) == [cases[2]]


def test_parse_cases_removes_model_controlled_metadata():
    """供应商输出不能伪造持久身份和映射状态，正常业务扩展列仍保留。"""
    import json

    result = casegen.parse_cases(json.dumps([{
        "name": "正常登录", "strategy": "正向", "owner": "测试组",
        "id": "victim", "case_set_id": "foreign", "mapped": True,
        "pending_complete": False, "sort_order": 999, "extras": {"id": "nested"},
    }]))
    assert result == [{"name": "正常登录", "strategy": "正向", "owner": "测试组"}]


def test_selfcheck_flags_missing_core_positive_and_negative():
    # 无正向用例 + 无反向用例：两条红字
    cases = [{"name": "边界值", "strategy": "边界"}]
    checks = casegen.selfcheck(cases)
    codes = {check["code"] for check in checks}
    assert codes == {"no_core_positive", "missing_constraint_negative"}
    assert all(check["level"] == "error" for check in checks)


def test_selfcheck_flags_positive_without_core():
    # 有正向但无 P0/核心：仍红字 no_core_positive
    cases = [
        {"name": "普通正向", "strategy": "正向", "priority": "P2"},
        {"name": "反向用例", "strategy": "反向"},
    ]
    codes = {check["code"] for check in casegen.selfcheck(cases)}
    assert codes == {"no_core_positive"}


def test_selfcheck_passes_with_core_positive_and_negative():
    # HX 正向 + 反向齐全：无红字
    cases = [
        {"name": "核心登录", "strategy": "正向", "priority": "HX"},
        {"name": "密码错误", "strategy": "反向"},
    ]
    assert casegen.selfcheck(cases) == []


def test_scale_contract_constants():
    # 规模口径：中等目标 45、硬上限 80（PRD 5.4.1）
    assert casegen.TARGET_COUNT == 45
    assert casegen.MAX_COUNT == 80


def test_clip_source_reports_truncation():
    """来源截断必须可被上层感知，否则长 PRD 后半段会静默不参与生成。"""
    short, short_truncated = casegen.clip_source("需求")
    assert short == "需求" and short_truncated is False

    long_text = "需" * (casegen.SOURCE_MAX_CHARS + 500)
    clipped, truncated = casegen.clip_source(long_text)
    assert truncated is True
    assert len(clipped) == casegen.SOURCE_MAX_CHARS


def test_parse_cases_normalizes_strategy_and_priority_aliases():
    """模型常写英文键或 P0/P1 档位；不归一会被配比裁剪当成未知策略丢弃。"""
    items = casegen.parse_cases(
        '[{"name":"登录成功","strategy":"positive","priority":"P0"},'
        '{"name":"密码错误","strategy":"negative","priority":"p2"}]'
    )
    assert [item["strategy"] for item in items] == ["正向", "反向"]
    assert [item["priority"] for item in items] == ["HX", "BJ"]


def test_selfcheck_only_checks_strategies_with_positive_weight():
    """用户显式只生成正向时，不能再按默认配比要求反向用例。"""
    cases = [{"name": "登录成功", "strategy": "正向", "priority": "HX"}]
    assert casegen.selfcheck(cases, weights={"positive": 100}) == []
    # 默认配比下仍然要求反向用例，保持既有红字语义。
    codes = {check["code"] for check in casegen.selfcheck(cases)}
    assert codes == {"missing_constraint_negative"}


def test_rebalance_reports_dropped_unknown_and_over_quota():
    """裁剪统计用于向用户解释「模型给了 N 条、实际保留 M 条」。"""
    items = [
        {"name": "正向1", "strategy": "正向"},
        {"name": "正向2", "strategy": "正向"},
        {"name": "正向3", "strategy": "正向"},
        {"name": "反向1", "strategy": "反向"},
    ]
    kept, dropped = casegen.rebalance_with_stats(items, 2, weights={"positive": 100})
    assert [item["name"] for item in kept] == ["正向1", "正向2"]
    assert dropped == {"dropped_unknown_strategy": 1, "dropped_over_quota": 1}


def test_dedupe_cases_keeps_first_and_counts_duplicates():
    """全部业务字段相同只保留首条；名称内部空白仍可能标识不同输入。"""
    items = [
        {"name": "登录 成功", "strategy": "正向"},
        {"name": "登录成功", "strategy": "正向"},
        {"name": "登录成功", "strategy": "正向"},
        {"name": "登录成功", "strategy": "反向"},
        {"name": "密码错误", "strategy": "反向"},
    ]
    kept, dropped = casegen.dedupe_cases(items)
    assert [item["name"] for item in kept] == ["登录 成功", "登录成功", "登录成功", "密码错误"]
    assert dropped == 1


def test_extract_json_array_is_shared_tolerance_point():
    """用例生成与数据集补全共用容错解析，围栏与前后解释文字都要能处理。"""
    raw = '说明文字\n```json\n[{"name":"a"}]\n```\n结尾'
    assert casegen.extract_json_array(raw) == [{"name": "a"}]
    for broken in ("", "没有数组", '{"a":1}'):
        try:
            casegen.extract_json_array(broken)
        except ValueError:
            continue
        raise AssertionError("非法输出必须抛 ValueError")


def test_build_coverage_prompt_lists_case_summary():
    """覆盖复审只需要清单与需求，不在提示词里放全量用例正文。"""
    system, user = casegen.build_coverage_prompt(
        "需求：退款需在 3 个工作日内到账",
        [{"name": "退款到账", "module": "退款", "feature_point": "3 个工作日", "steps": "很长的步骤"}],
    )
    assert "uncovered" in system and "不要臆造" in system
    assert "退款需在 3 个工作日内到账" in user
    assert "1. [退款] 退款到账（功能点：3 个工作日）" in user
    assert "很长的步骤" not in user


def test_parse_coverage_caps_items_and_tolerates_strings():
    """覆盖结果允许纯字符串条目，字段长度与条数都要截断。"""
    import json

    raw = "```json\n" + json.dumps({
        "uncovered": ["退款超时处理"] + [
            {"requirement": f"点{index}", "reason": "x" * 400} for index in range(30)
        ],
        "notes": "n" * 400,
    }, ensure_ascii=False) + "\n```"
    result = casegen.parse_coverage(raw)
    assert result["uncovered"][0] == {"requirement": "退款超时处理", "reason": ""}
    assert len(result["uncovered"]) == casegen.COVERAGE_MAX_ITEMS
    assert all(len(item["reason"]) <= casegen.COVERAGE_MAX_FIELD_CHARS for item in result["uncovered"])
    assert len(result["notes"]) == casegen.COVERAGE_MAX_FIELD_CHARS


def test_generation_budget_scales_with_case_count():
    """输出预算随条数线性增长并封顶：40 条给 8192 会截断正文（实测 100% 失败）。"""
    assert casegen.generation_token_budget(10) == 8192
    assert casegen.generation_token_budget(20) > 8192
    assert casegen.generation_token_budget(40) == 16384
    assert casegen.generation_token_budget(80) == 16384
    assert casegen.generation_token_budget(80) <= casegen.OUTPUT_TOKEN_CEILING


def test_parse_cases_reports_entries_dropped_for_missing_name():
    """缺名称的条目必须计数：旧实现静默丢弃，用户看到条数变少却无任何提示。"""
    raw = (
        '[{"name":"有效","strategy":"正向"},'
        '{"strategy":"正向","steps":"1. 步骤","expected":"结果"},'
        '"不是对象"]'
    )
    items, stats = casegen.parse_cases_with_stats(raw)
    assert [item["name"] for item in items] == ["有效"]
    assert stats == {"dropped_missing_name": 1, "dropped_non_object": 1}
    assert casegen.parse_cases(raw) == items


def test_dedupe_cases_keeps_different_names_even_when_body_matches():
    """不同名称可能携带独立输入边界，步骤相同也只能提示人工检查，不能自动删除。"""
    base = {"strategy": "正向", "module": "登录", "feature_point": "验证码有效期",
            "steps": "1. 输入手机号\n2. 输入验证码\n3. 点击登录", "expected": "登录成功并跳转首页"}
    items = [
        {**base, "name": "验证码有效期校验"},
        {**base, "name": "验证码有效期校验 第2种写法"},
        {**base, "name": "验证码过期提示", "expected": "提示验证码已过期"},
    ]
    kept, dropped = casegen.dedupe_cases(items)
    assert dropped == 0
    assert len(kept) == 3


def test_requirement_rules_extracts_numbered_and_constraint_lines():
    """编号列表与硬约束要进规则块；普通说明行不进，避免提示词被噪声撑满。"""
    source = "需求：上传附件。\n1. 字段 file 必填。\n2. 已退款订单不可再次申请。\n补充说明不单列。"
    rules = casegen.requirement_rules(source)
    joined = " | ".join(rules)
    assert "字段 file 必填" in joined
    assert "已退款订单不可再次申请" in joined
    assert "补充说明不单列" not in joined


def test_requirement_rules_keeps_numbered_requirement_rows():
    """PRD 表格里的 FR 编号条目要保留编号与优先级，这是功能域完整的抓手。"""
    source = (
        "| 编号 | 需求 | 优先级 |\n"
        "| --- | --- | --- |\n"
        "| FR-601 | 生成面试报告 | P0 |\n"
        "| FR-801 | 账号与权限管理 | P0 |\n"
    )
    rules = casegen.requirement_rules(source)
    joined = " | ".join(rules)
    assert "FR-601" in joined and "生成面试报告" in joined
    assert "FR-801" in joined


def test_build_prompts_requires_numbered_coverage():
    """提示词要明确 P0 一条对一条、六类策略齐备、边界与反向合计下限。"""
    source = "| FR-101 | 创建岗位 | P0 |\n| FR-601 | 生成报告 | P0 |"
    system, user = casegen.build_prompts(source, 12)
    assert "P0" in system and "一条用例对应一条" in system
    assert "边界与反向合计不低于 40%" in system
    assert "FR-101" in user and "FR-601" in user


def test_format_steps_numbers_semicolon_actions():
    """一行里用分号拼的两个操作要拆成编号步骤，已编号的多行保持原样。"""
    assert casegen.format_steps("打开上传页；选择超过 20MB 的文件") == (
        "1. 打开上传页\n2. 选择超过 20MB 的文件"
    )
    numbered = "1. 输入手机号\n2. 点击获取验证码"
    assert casegen.format_steps(numbered) == numbered
    assert casegen.format_steps("只点一次登录") == "只点一次登录"


def test_dedupe_cases_keeps_similar_names_without_branch_evidence():
    """功能点和名称相近但缺正文时不能确认是同一分支，保留给人工审核。"""
    items = [
        {"name": "重复退款申请被拦截", "strategy": "反向", "feature_point": "重复退款拦截"},
        {"name": "重复退款再次申请被拦截", "strategy": "反向", "feature_point": "重复退款拦截"},
        {"name": "缺少 file 字段时拒绝上传", "strategy": "反向", "feature_point": "必填字段校验"},
    ]
    kept, dropped = casegen.dedupe_cases(items)
    assert dropped == 0
    assert len(kept) == 3


def test_dedupe_cases_keeps_pending_cases_without_content_signature():
    """预期结果留空的待澄清用例不能被内容指纹误合并。"""
    items = [
        {"strategy": "正向", "name": "待澄清A", "steps": "1. 点击搜索", "expected": ""},
        {"strategy": "正向", "name": "待澄清B", "steps": "1. 点击搜索", "expected": ""},
    ]
    assert casegen.dedupe_cases(items)[1] == 0


@pytest.mark.parametrize("change", [
    {"strategy": "反向"}, {"precondition": "以普通成员访问他人的工单"},
    {"steps": "1. 打开已撤回工单\n2. 再次点击撤回"},
    {"expected": "返回 403 且工单状态不变"}, {"module": "管理端"},
    {"submodule": "重复撤回"}, {"输入": "错误手机号"},
])
def test_dedupe_keeps_same_name_requirement_with_different_branch(change):
    """同名同 FR 的角色、状态、输入或策略变化都不能被精确/近似去重吞掉。"""
    base = {"name": "FR-301 工单状态校验", "feature_point": "FR-301 工单状态权限",
            "strategy": "正向", "module": "工单", "priority": "HX",
            "precondition": "以工单创建人登录", "steps": "1. 打开待审核工单\n2. 点击撤回",
            "expected": "返回 200 且状态变为已撤回"}
    kept, dropped = casegen.dedupe_cases([base, {**base, **change}])
    assert len(kept) == 2 and dropped == 0


@pytest.mark.parametrize("field,left,right", [
    ("steps", '1. 输入用户名 "Admin"\n2. 登录', '1. 输入用户名 "admin"\n2. 登录'),
    ("steps", '1. 输入 "a b"\n2. 搜索', '1. 输入 "ab"\n2. 搜索'),
    ("expected", '返回标识 "OK"', '返回标识 "ok"'),
    ("precondition", '用户名为 "A B"', '用户名为 "AB"'),
    ("name", 'FR-301 用户名 Admin', 'FR-301 用户名 admin'),
])
def test_dedupe_preserves_case_sensitive_and_whitespace_input_boundaries(field, left, right):
    """正文和名称中的大小写、空白输入不能被指纹标准化吞掉。"""
    base = {"name": "FR-301 输入校验", "strategy": "反向", "feature_point": "FR-301 用户名",
            "steps": "1. 输入用户名\n2. 登录", "expected": "返回 400 且登录被拒绝"}
    kept, dropped = casegen.dedupe_cases([{**base, field: left}, {**base, field: right}])
    assert len(kept) == 2 and dropped == 0


def test_real_30_case_golden_keeps_403_409_413_415_and_all_strategies():
    """复用真实模型的隔离原始样本：后处理不再把 30 条误删成 13 条。"""
    fixture = json.loads((Path(__file__).parent / "fixtures" / "casegen_branch_golden.json").read_text(encoding="utf-8"))
    cases, duplicate = casegen.dedupe_cases(fixture["cases"])
    cases, stats = casegen.rebalance_with_stats(cases, 30)
    assert len(cases) == 30 and duplicate == 0 and stats["dropped_over_quota"] == 0
    assert {case["strategy"] for case in cases} == set(casegen.STRATEGY_NAMES.values())
    expected = " ".join(case["expected"] for case in cases)
    assert all(str(code) in expected for code in (403, 409, 413, 415))
    assert casegen.missing_p0_ids(fixture["source_text"], cases) == []
    assert casegen.selfcheck(cases, source_text=fixture["source_text"], target_count=30) == []


def test_selfcheck_reports_missing_selected_strategies_and_risk_ratio():
    """只看 FR 编号并不能保证质量，策略缺项及反向/边界比例不足必须如实报错。"""
    cases = [{"name": str(index), "strategy": "正向", "priority": "HX"} for index in range(30)]
    codes = {check["code"] for check in casegen.selfcheck(cases, target_count=30)}
    assert {"missing_constraint_negative", "missing_strategy_boundary", "missing_strategy_equivalence",
            "missing_strategy_state", "missing_strategy_scenario", "insufficient_risk_cases"} <= codes
    assert casegen.selfcheck(cases, weights={"positive": 100}, target_count=30) == []
    assert casegen.selfcheck(cases[:1], target_count=1) == []


def test_review_prompt_keeps_precondition_and_late_assertions_and_selected_weights():
    """前置角色与第 120 字后的状态断言进评审，单正向任务不被默认六策略扣分。"""
    system, prompt = casegen.build_review_prompt("FR-301 权限", [{
        "name": "拒绝他人工单", "feature_point": "FR-301 越权拒绝", "strategy": "反向",
        "precondition": "普通成员不是工单属主", "steps": "1. 打开工单\n" + "操作说明" * 40 + "\n2. 提交审核",
        "expected": "HTTP 403，状态不变，审计记录一条拒绝事件",
    }], weights={"positive": 100})
    assert "普通成员不是工单属主" in prompt and "2. 提交审核" in prompt
    assert "FR-301 越权拒绝" in prompt and "正向 100%" in prompt
    assert "不同分支" in system and "前置条件" in system
    system, _user = casegen.build_prompts("登录", 3, weights={"positive": 100})
    assert "40%" not in system and "六类策略都要出现" not in system


def test_mark_pending_complete_flags_missing_expected_or_steps():
    assert casegen.mark_pending_complete({"name": "a", "steps": "1. x", "expected": "ok"})["pending_complete"] is False
    assert casegen.mark_pending_complete({"name": "a", "steps": "1. x", "expected": "  "})["pending_complete"] is True
    assert casegen.mark_pending_complete({"name": "a", "expected": "ok"})["pending_complete"] is True


@pytest.mark.parametrize("field,value", [
    ("name", "待定"), ("test_type", "待澄清"), ("expected", "待澄清：具体阈值未明确"),
    ("steps", "1. 进入页面\n2. TODO: 补充输入数据"), ("expected", "TBD"),
])
def test_explicit_clarification_is_incomplete(field, value):
    """完整字段中的显式占位同样需要补齐，不能伪装已具备执行条件。"""
    case = {"name": "验证业务", "steps": "1. 输入数据", "expected": "状态为已完成", field: value}
    assert "clarification" in casegen.incomplete_case_fields(case)


def test_pending_business_status_is_not_a_clarification_marker():
    """包含待确认状态的业务分支不是占位，不可误拦正常用例。"""
    assert casegen.incomplete_case_fields({
        "name": "验证待确认状态可以撤回", "steps": "1. 将工单转为待确认状态\n2. 点击撤回",
        "expected": "工单状态从待确认变为草稿", "test_type": "状态迁移",
    }) == []


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_nonfinite_ai_score_cannot_crash_or_become_a_passing_score(value):
    """异常数值安全收敛为不通过的分数，不泄漏 OverflowError 到用户。"""
    review = casegen.parse_review(json.dumps({"verdict": "pass", "score": value}))
    assert review["score"] == 0

def test_split_sections_uses_markdown_headings():
    """按需求小节切分，供分批生成使用；每节要能独立成 prompt。"""
    source = (
        "## 4.1 岗位与能力模型\nFR-101 支持创建岗位\n"
        "## 4.2 材料解析\nFR-201 支持上传 PDF\n"
        "## 4.3 智能出题\nFR-301 生成蓝图\n"
    )
    sections = casegen.split_sections(source)
    assert len(sections) == 3
    assert "4.1" in sections[0]["title"]
    assert "FR-101" in sections[0]["text"]
    assert "FR-301" in sections[2]["text"]


def test_split_sections_falls_back_to_length_blocks():
    """没有标题结构时按长度切块，每块不超过上限，避免单批 prompt 失控。"""
    source = "这是一段没有标题的需求描述。" * 800
    sections = casegen.split_sections(source, max_chars=2000)
    assert len(sections) >= 3
    assert all(len(section["text"]) <= 2200 for section in sections)


def test_split_sections_returns_empty_for_blank_source():
    assert casegen.split_sections("   ") == []

def test_split_sections_stops_at_higher_level_heading():
    """功能小节不能被后续更高级章节吞掉（否则技术方案会被当成需求生成用例）。"""
    source = (
        "### 4.1 岗位与能力模型\nFR-101 创建岗位\n"
        "### 4.2 材料解析\nFR-201 上传 PDF\n"
        "## 5. LangGraph 技术方案\nload_context 节点实现细节\n"
    )
    sections = casegen.split_sections(source)
    titles = [s["title"] for s in sections]
    assert len(sections) == 2
    assert all("技术方案" not in s["text"] for s in sections)
    assert "FR-201" in sections[1]["text"]
    assert titles[1].startswith("4.2")


@pytest.mark.parametrize("level", ["##", "###"])
def test_split_sections_keeps_same_level_nested_subsections(level):
    """与父节同级的 4.x.y 子节不能截断父节，也不能让正文从所有批次消失。"""
    source = (
        f"{level} 4.1 登录\nFR-101 登录\n"
        f"{level} 4.1.1 验证码\nFR-102 验证码\n"
        f"{level} 4.1.2 锁定\nFR-103 锁定\n"
        f"{level} 4.2 支付\nFR-201 支付\n"
    )
    sections = casegen.split_sections(source, max_sections=20)
    login = next(section for section in sections if section["title"].startswith("4.1 "))
    assert "FR-102" in login["text"] and "FR-103" in login["text"]
    pay = next(section for section in sections if section["title"].startswith("4.2"))
    assert "FR-201" in pay["text"]
    assert "FR-102" not in pay["text"]
    assert "FR-101" not in pay["text"]

def test_module_label_strips_numbering_and_tags():
    """小节标题要收敛成可直接当 module 的名称。"""
    assert casegen.module_label("### 4.1 岗位与能力模型（FR-100）") == "岗位与能力模型"
    assert casegen.module_label("### 4.3 智能出题（FR-300）— 核心模块") == "智能出题"
    assert casegen.module_label("## 4.8 运营与系统管理") == "运营与系统管理"


def test_build_prompts_pins_module_when_given():
    """分批生成时把本批小节名写进提示词，禁止模型自创模块名。"""
    system, _ = casegen.build_prompts("### 4.1 岗位\nFR-101 创建岗位", 6, module_name="岗位与能力模型")
    assert "module 字段必须原样填" in system
    assert "岗位与能力模型" in system
    # 不传时不追加约束，保持 api 侧单批次行为不变
    plain, _ = casegen.build_prompts("### 4.1 岗位\nFR-101 创建岗位", 6)
    assert "module 字段必须原样填" not in plain

def test_build_review_prompt_includes_cases_and_dimensions():
    """评审提示词要包含四维定义与实际用例内容。"""
    system, user = casegen.build_review_prompt(
        "需求：登录成功后跳转首页",
        [{"module": "登录", "name": "登录成功跳转", "strategy": "正向",
          "steps": "1. 输入账号\n2. 点击登录", "expected": "跳转首页"}],
    )
    assert "覆盖度" in system and "executability" in system and "distribution" in system
    assert "登录成功跳转" in user and "跳转首页" in user


def test_review_prompt_includes_business_branches_and_source_evidence():
    """子模块、分类、类型及扩展业务分支不能在评审投影时消失。"""
    system, user = casegen.build_review_prompt("FR-301 非属主不得审批", [{
        "module": "工单", "submodule": "部门审批", "name": "拒绝跨部门审批", "priority": "YC",
        "strategy": "反向", "test_type": "权限回归", "feature_point": "FR-301 属主权限",
        "precondition": "非属主成员已登录", "steps": "提交审批", "expected": "HTTP 403，状态不变",
        "extras": {"审批角色": "部门负责人", "金额分档": 0, "允许跨部门": False},
        "created_by": "内部身份不应投影", "case_set_id": "内部流程不应投影",
    }], weights={"negative": 100})
    for value in ["部门审批", "用例分类:YC", "权限回归", "审批角色", "部门负责人", '"金额分档":0', '"允许跨部门":false']:
        assert value in user
    assert "内部身份不应投影" not in user and "内部流程不应投影" not in user
    assert "需求编号或原文短句" in system
    assert "待澄清建议" in system and "不得作为已明确需求缺陷扣分" in system
    assert "子模块" in system and "扩展业务字段" in system


def test_review_prompt_bounds_extra_fields_and_marks_truncation():
    """真实扩展字段有总预算，值含引号换行仍以 JSON 数据表达并明确截断。"""
    _system, user = casegen.build_review_prompt("FR-301", [{
        "name": "长扩展", "extras": {"风险备注": '"换行\n' + "边界" * 5000},
    }])
    assert "风险备注" in user and "扩展业务字段超长" in user
    assert len(user) < 6000


def test_parse_review_normalizes_and_clamps():
    """非法 verdict 按分数推断；缺维度补零；问题条数与分数都收敛到上限。"""
    issues = [
        {"case": f"c{i}", "type": "coverage", "detail": "d", "fix": "f"} for i in range(30)
    ]
    review = casegen.parse_review(
        json.dumps({"verdict": "weird", "score": 999, "issues": issues})
    )
    assert review["verdict"] == "pass"
    assert review["score"] == 100
    assert len(review["issues"]) == casegen.REVIEW_MAX_ISSUES
    assert review["dimensions"]["executability"] == {"score": 0, "note": ""}


def test_parse_review_rejects_non_object():
    with pytest.raises(ValueError):
        casegen.parse_review("[1, 2, 3]")


def test_dedupe_keeps_cases_with_different_requirement_ids():
    """措辞接近但编号不同的规则必须都留下。同意和撤回都写「待审批」时不能并成一条。"""
    items = [
        {
            "name": "待审批状态的单据可以被同意", "strategy": "状态迁移",
            "feature_point": "FR-201 待审批状态的单据可以被同意",
            "steps": "1. 打开待审批单据\n2. 点击同意", "expected": "状态变为已通过",
        },
        {
            "name": "待审批状态的单据可以被撤回", "strategy": "状态迁移",
            "feature_point": "FR-204 待审批状态的单据可以被撤回",
            "steps": "1. 打开待审批单据\n2. 点击撤回", "expected": "状态变为已撤回",
        },
    ]
    kept, dropped = casegen.dedupe_cases(items)
    assert dropped == 0
    assert [item["feature_point"][:6] for item in kept] == ["FR-201", "FR-204"]


def test_rebalance_keeps_later_requirement_beyond_strategy_quota():
    """状态迁移默认只有一个名额时，后出现的另一条编号用例不能被配额裁掉。"""
    fillers = [{"name": f"正向{index}", "strategy": "正向", "priority": "HX"} for index in range(12)]
    early = {
        "name": "草稿不可见", "strategy": "状态迁移", "priority": "FHX",
        "feature_point": "FR-105 草稿不进审批",
    }
    later = {
        "name": "待审批可撤回", "strategy": "状态迁移", "priority": "HX",
        "feature_point": "FR-204 待审批可撤回",
    }
    kept, _dropped = casegen.rebalance_with_stats([early, *fillers, later], 24)
    state_names = [item["name"] for item in kept if item["strategy"] == "状态迁移"]
    assert state_names == ["草稿不可见", "待审批可撤回"]


def test_selfcheck_flags_missing_p0_requirement_id():
    """只对原文里标了 P0 的编号报缺，P1 没写到用例上不报。"""
    source = "| FR-101 | 提交报销 | P0 |\n| FR-204 | 待审批可撤回 | P0 |\n| FR-105 | 草稿 | P1 |"
    cases = [
        {"name": "提交", "strategy": "正向", "priority": "HX", "feature_point": "FR-101 提交"},
        {"name": "缺附件", "strategy": "反向", "feature_point": "FR-101 附件"},
    ]
    checks = casegen.selfcheck(cases, source_text=source)
    missing = next(item for item in checks if item["code"] == "missing_p0")
    assert "FR-204" in missing["message"]
    assert "FR-105" not in missing["message"]
    assert "FR-101" not in missing["message"]
    covered = cases + [{
        "name": "撤回", "strategy": "状态迁移", "priority": "HX", "feature_point": "FR-204 撤回",
    }]
    assert all(item["code"] != "missing_p0" for item in casegen.selfcheck(covered, source_text=source))


def test_plan_splits_unheaded_source_by_case_count():
    """线上故障形态：1522 字、无 ## 标题、60 条。旧实现整单一批，现按 ≤15 条拆成 4 批。"""
    source = "\n".join(f"{index}. 登录规则 {index}：密码错误 5 次锁定" for index in range(1, 40))
    plan = casegen.plan_generation_batches(source, 60)
    assert [item["target"] for item in plan] == [15, 15, 15, 15]
    assert all(item["module"] == "" for item in plan)
    # 子批次各负责一段条目，且合起来覆盖全部条目、互不重叠。
    focus = [rule for item in plan for rule in item["focus"]]
    assert len(focus) == len(set(focus)) == len(casegen.requirement_rules(source))


def test_plan_keeps_heading_modules_and_respects_hard_cap():
    """有标题的节保留模块约束；计划总目标严格等于 80，不因多节超配。"""
    source = "\n".join(f"## 4.{index} 模块{index}\nFR-{index:03d} 规则{index}" for index in range(1, 13))
    plan = casegen.plan_generation_batches(source, 80)
    assert sum(item["target"] for item in plan) == casegen.MAX_COUNT
    assert all(1 <= item["target"] <= casegen.MAX_CASES_PER_BATCH for item in plan)
    assert plan[0]["module"] == "模块1"
    two = casegen.plan_generation_batches("## 4.1 登录\nFR-1\n## 4.2 支付\nFR-2", 60)
    # 旧口径 2 节时每节封顶 10 条，60 条最多只能生成 20 条。
    assert sum(item["target"] for item in two) == 60


@pytest.mark.parametrize("max_count", [1, 5, 10, 20, 45, 60, 80])
@pytest.mark.parametrize("section_count", [8, 12])
def test_plan_distributes_exact_target_across_sections(section_count, max_count):
    """多节需求按 max_count 均分目标：不超配、不丢节，小节多于条数时合并相邻节。"""
    source = "\n".join(
        f"## 4.{index} 模块{index}\nFR-{index:03d} 规则{index}"
        for index in range(1, section_count + 1)
    )
    plan = casegen.plan_generation_batches(source, max_count)
    assert sum(item["target"] for item in plan) == max_count
    assert all(1 <= item["target"] <= casegen.MAX_CASES_PER_BATCH for item in plan)
    assert len(plan) <= max_count
    # 各节需求原样进入批次正文，顺序不变且不丢失、不重复。
    joined = "\n".join(item["text"] for item in plan)
    positions = [joined.index(f"FR-{index:03d}") for index in range(1, section_count + 1)]
    assert positions == sorted(positions)
    for index in range(1, section_count + 1):
        assert joined.count(f"FR-{index:03d}") == 1

    if section_count <= max_count:
        # 小节数不超过条数时逐节独立，标题仍作为 module 约束。
        for index in range(1, section_count + 1):
            matching = [item for item in plan if f"FR-{index:03d}" in item["text"]]
            assert len(matching) == 1 and matching[0]["module"] == f"模块{index}"
        if max_count >= 6 * section_count:
            # 条数充足时每节仍能分到至少 6 条。
            by_module: dict[str, int] = {}
            for item in plan:
                by_module[item["module"]] = by_module.get(item["module"], 0) + item["target"]
            assert len(by_module) == section_count
            assert all(value >= 6 for value in by_module.values())
    else:
        # 小节数多于目标条数时合并成恰好 max_count 批，每批 1 条。
        assert len(plan) == max_count
        assert [item["target"] for item in plan] == [1] * max_count
        for index in range(1, section_count + 1):
            matching = [item for item in plan if f"FR-{index:03d}" in item["text"]]
            assert len(matching) == 1
            if " + " in matching[0]["title"]:
                # 跨节合并组不能再以单个标题约束 module。
                assert matching[0]["module"] == ""
            else:
                assert matching[0]["module"] == f"模块{index}"


@pytest.mark.parametrize("section_count,max_count,merged_groups", [(8, 5, 3), (12, 10, 2), (12, 1, 1)])
def test_plan_merges_sections_when_fewer_cases_than_sections(section_count, max_count, merged_groups):
    """条数少于小节数时按原顺序合并相邻小节，单节组保留 module。"""
    source = "\n".join(
        f"## 4.{index} 模块{index}\nFR-{index:03d} 规则{index}"
        for index in range(1, section_count + 1)
    )
    plan = casegen.plan_generation_batches(source, max_count)
    assert len(plan) == max_count
    assert [item["target"] for item in plan] == [1] * max_count
    merged = [item for item in plan if " + " in item["title"]]
    assert len(merged) == merged_groups
    assert all(item["module"] == "" for item in merged)
    assert all(item["module"] for item in plan if " + " not in item["title"])
    # 合并后仍完整保留各节原文，顺序与原需求一致。
    joined = "\n".join(item["text"] for item in plan)
    assert [joined.index(f"FR-{index:03d}") for index in range(1, section_count + 1)] == sorted(
        joined.index(f"FR-{index:03d}") for index in range(1, section_count + 1)
    )


def test_plan_three_sections_six_cases_keeps_three_batches():
    """3 节 6 条按节均分为 2/2/2，仍保持每节独立一批。"""
    source = "\n".join(f"## 4.{index} 模块{index}\nFR-{index:03d} 规则{index}" for index in range(1, 4))
    plan = casegen.plan_generation_batches(source, 6)
    assert [item["target"] for item in plan] == [2, 2, 2]
    assert [item["module"] for item in plan] == ["模块1", "模块2", "模块3"]


def test_plan_small_request_is_single_batch():
    assert [item["target"] for item in casegen.plan_generation_batches("登录需求", 2)] == [2]
    assert casegen.plan_generation_batches("   ", 10) == []
    assert casegen.split_count(80, 15) == [14, 14, 13, 13, 13, 13]


def test_salvage_cases_keeps_complete_objects_from_truncated_output():
    """被截断的数组只保留完整对象；缺 name 的对象与半截对象都不进入结果。"""
    text = '```json\n[{"name":"A","strategy":"positive"},{"strategy":"正向"},{"name":"B"},{"name":"半'
    salvaged = casegen.salvage_cases(text)
    assert [item["name"] for item in salvaged] == ["A", "B"]
    assert salvaged[0]["strategy"] == "正向"
    assert casegen.salvage_cases("没有数组") == []


def test_build_prompts_focus_limits_batch_scope():
    """子批次只列本批条目，不再把整份规则清单重复塞给每一批。"""
    source = "FR-001 登录\nFR-002 注册\nFR-003 找回密码"
    _, user = casegen.build_prompts(source, 5, focus=["FR-002 注册"])
    assert "本批只负责以下条目" in user and "FR-002 注册" in user
    assert "- FR-001" not in user


def _branch(name: str, **extra) -> dict:
    """构造一条结构完整的用例，缺省策略不触发自检红字。"""
    case = {
        "name": name,
        "strategy": "正向",
        "priority": "HX",
        "module": "报销",
        "feature_point": extra.pop("feature_point", name),
        "steps": "1. 打开页面\n2. 提交",
        "expected": "提交成功",
    }
    case.update(extra)
    return case


def test_prepare_generated_cases_drops_wording_duplicates_and_warns():
    """同一分支只改日期和按钮名称时去掉后一条，并留下 warning，不升成入库错误。"""
    feature = "开票日期不得晚于报销提交日，也不得早于出差开始日期前 7 天"
    first = _branch(
        "开票日期晚于报销提交日时校验失败",
        strategy="反向", priority="YC", feature_point=feature,
        steps="1. 上传开票日期为2024-06-21的发票\n2. 点击发票校验",
        expected="校验失败，提示「开票日期不得晚于报销提交日」，发票未保存",
    )
    second = _branch(
        "开票日期晚于报销提交日时拒绝提交",
        strategy="反向", priority="YC", feature_point=feature,
        steps="1. 录入发票，开票日期填写2024-03-21\n2. 点击提交报销单",
        expected="提交被拒绝，提示开票日期不得晚于报销提交日",
    )
    kept, checks, dropped = casegen.prepare_generated_cases(
        [first, second, _branch("核心登录成功", expected="登录成功并进入首页")],
        10,
        weights={"positive": 50, "negative": 50},
    )
    assert [item["name"] for item in kept] == [
        "开票日期晚于报销提交日时校验失败", "核心登录成功",
    ]
    assert dropped["dropped_wording_duplicate"] == 1
    assert dropped["dropped_duplicate"] == 0
    wording = next(item for item in checks if item["code"] == "wording_duplicate_reduced")
    assert wording["level"] == "warning"
    assert all(item["level"] != "error" for item in checks)


def test_reduce_wording_duplicates_keeps_real_branch_differences():
    """比较关系、关键数字、互斥动作、英文大小写和内部空格都不是措辞重复。"""
    items = [
        _branch("结束日期晚于开始日期时提交成功", expected="提交成功，状态为已提交"),
        _branch("结束日期早于开始日期时提交被拒绝", strategy="反向", priority="YC",
                expected="提交失败，提示结束日期不得早于开始日期"),
        _branch("出差结束后第 15 个自然日提交报销单成功", expected="提交成功"),
        _branch("出差结束后第 16 个自然日提交被拒绝", strategy="反向", priority="YC",
                expected="提交被拒绝，提示已超过期限"),
        _branch("待审批单据操作记录", strategy="状态迁移",
                steps="1. 打开待审批单据\n2. 点击同意", expected="状态变为已通过"),
        _branch("待审批单据操作记录", strategy="状态迁移",
                steps="1. 打开待审批单据\n2. 点击撤回", expected="状态变为已撤回"),
        _branch("FR-301 用户名边界校验", strategy="反向", priority="YC",
                steps='1. 输入用户名 "Admin"\n2. 登录', expected="返回 400 且登录被拒绝"),
        _branch("FR-301 用户名边界校验", strategy="反向", priority="YC",
                steps='1. 输入用户名 "admin"\n2. 登录', expected="返回 400 且登录被拒绝"),
        _branch("FR-301 输入含内部空格", strategy="反向", priority="YC",
                steps='1. 输入 "a b"\n2. 搜索', expected="返回 400 且搜索被拒绝"),
        _branch("FR-301 输入含内部空格", strategy="反向", priority="YC",
                steps='1. 输入 "ab"\n2. 搜索', expected="返回 400 且搜索被拒绝"),
    ]
    kept, dropped = casegen.reduce_wording_duplicates(items)
    assert dropped == 0
    assert len(kept) == len(items)


def test_quality_warnings_flag_contradiction_gap_and_invented_constraint():
    """天数矛盾、缺必填分支、普通发票税号和臆造节点都只作提示。"""
    source = (
        "员工起草出差申请，字段包含：目的地、开始日期、结束日期、费用承担部门。"
        "发票可为增值税普通发票/增值税专用发票。增值税专用发票必须填写税号。"
        "付款成功后生成凭证号，格式为 PZ-YYYYMMDD-6 位流水。"
    )
    cases = [
        _branch(
            "跨自然年单日边界出差天数计算为 1 天",
            strategy="边界", priority="BJ",
            steps="1. 填写开始日期为 2024-12-31\n2. 填写结束日期为 2025-01-01\n3. 点击提交",
            expected="提交成功，系统显示出差天数为 2 天",
        ),
        _branch(
            "超支后再次进入财务初审",
            steps="1. 填写超支原因\n2. 点击提交\n3. 查看审批流",
            expected="审批流显示「财务初审（超支复核）」节点，状态为审批中",
        ),
        _branch(
            "同日凭证流水用尽后的边界",
            strategy="边界", priority="BJ",
            precondition="当日已生成流水号 000001 至 999999 中的多笔凭证",
            steps="1. 执行付款成功\n2. 查看新凭证号",
            expected="凭证号仍为 6 位流水",
        ),
        _branch("核心登录成功", expected="登录成功并进入首页"),
        _branch("密码错误被拒绝", strategy="反向", priority="YC",
                expected="提示密码错误，登录失败", steps="1. 输入错误密码\n2. 点击登录"),
    ]
    warnings = {item["code"]: item for item in casegen.quality_warnings(cases, source)}
    assert warnings["inconsistent_case"]["level"] == "warning"
    assert "1天" in warnings["inconsistent_case"]["message"].replace(" ", "")
    assert "2天" in warnings["inconsistent_case"]["message"].replace(" ", "")
    assert "超支复核" in warnings["invented_constraint"]["message"]
    assert "流水" in warnings["invented_constraint"]["message"]
    assert "目的地" in warnings["requirement_branch_gap"]["message"]
    assert "增值税普通发票" in warnings["requirement_branch_gap"]["message"]
    covered = cases + [
        _branch("目的地留空时提交被拒绝", strategy="反向", priority="YC",
                steps="1. 目的地留空\n2. 点击提交", expected="提交失败，提示目的地为必填"),
        _branch("普通发票不填写税号时允许保存", strategy="反向", priority="FHX",
                steps="1. 上传增值税普通发票\n2. 税号留空并保存",
                expected="保存成功，普通发票不强制填写税号"),
    ]
    gap_codes = {item["code"] for item in casegen.quality_warnings(covered, source)}
    assert "requirement_branch_gap" not in gap_codes
    # 同一条里写了开始日期，又因别的字段留空被拒绝，不能把目的地缺项一起勾掉。
    coincidental = cases + [_branch(
        "明细合计超过110%且未填写超支原因时提交被拒绝",
        strategy="反向", priority="YC",
        steps="1. 填写开始日期为 2025-03-01\n2. 超支原因留空并点击提交",
        expected="提交失败，提示必须填写超支原因",
    )]
    still_open = " ".join(
        item["message"] for item in casegen.quality_warnings(coincidental, source)
        if item["code"] == "requirement_branch_gap"
    )
    assert "目的地" in still_open


def test_near_duplicate_tax_id_cases_are_flagged_not_deleted():
    """18 位税号的两种写法保留给人工看，但自检要指出来。"""
    feature = "增值税专用发票必须填写税号，税号为 15、17、18 或 20 位数字/大写字母"
    items = [
        _branch("专用发票填写18位数字大写字母税号校验通过", feature_point=feature,
                steps="1. 上传专用发票\n2. 填写18位税号\n3. 点击校验", expected="校验通过，发票保存成功"),
        _branch("增值税专用发票填写 18 位合法税号时校验通过", feature_point=feature,
                steps="1. 填写 18 位税号\n2. 点击提交", expected="税号校验通过，报销单提交成功"),
    ]
    kept, dropped = casegen.reduce_wording_duplicates(items)
    assert dropped == 0 and len(kept) == 2
    warnings = casegen.quality_warnings(items)
    assert warnings[0]["code"] == "near_duplicate"
    assert warnings[0]["level"] == "warning"


def test_build_prompts_states_consistency_and_branch_limits():
    """生成提示要约束矛盾数字、臆造节点和必填/例外分支，而不是只要求凑满条数。"""
    system, user = casegen.build_prompts("字段包含：目的地。增值税专用发票必须填写税号。", 12)
    assert "同一测试分支只保留一条" in system
    assert "必须使用同一套数字" in system
    assert "流水号已全部占用" in system
    assert "留空并预期被拒绝" in system
    assert "自相矛盾" in user
    review, _prompt = casegen.build_review_prompt("增值税专用发票必须填写税号", [{
        "name": "税号通过", "steps": "1. 填写税号", "expected": "校验通过",
    }])
    assert "互相矛盾" in review
    assert "不强制" in review or "某一类对象" in review


def test_real_30_case_golden_is_not_flagged_by_quality_warnings():
    """真实 30 条样本没有这些质量问题，不能被新提示误伤。"""
    fixture = json.loads((Path(__file__).parent / "fixtures" / "casegen_branch_golden.json").read_text(encoding="utf-8"))
    kept, dropped = casegen.reduce_wording_duplicates(fixture["cases"])
    assert dropped == 0 and len(kept) == 30
    assert casegen.quality_warnings(fixture["cases"], fixture["source_text"]) == []


def test_partition_returns_exact_group_count():
    """条目不能整除时也必须返回恰好 parts 组，供批次下标安全访问。"""
    groups = casegen._partition(["a", "b", "c", "d"], 3)
    assert groups == [["a", "b"], ["c"], ["d"]]
    assert len(casegen._partition([str(i) for i in range(7)], 6)) == 6


def test_plan_generation_batches_handles_four_rules_three_parts():
    """单节 4 条规则拆 3 批时不能再抛 IndexError。"""
    source = "FR-101 登录\nFR-102 支付\nFR-103 退款\nFR-104 发票"
    plan = casegen.plan_generation_batches(source, 45, max_per_batch=15)
    assert len(plan) == 3
    assert all(item["focus"] is not None for item in plan)


def test_split_sections_single_parent_does_not_duplicate_nested_child():
    """只有一个编号父节时回退到全部标题，子节正文仍只能出现在一个批次。"""
    source = (
        "## 4.1 登录\nFR-101 登录\n"
        "### 4.1.1 验证码\nFR-102 验证码\n"
        "### 4.1.2 锁定\nFR-103 锁定\n"
    )
    sections = casegen.split_sections(source, max_sections=20)
    joined = "\n".join(item["text"] for item in sections)
    assert joined.count("FR-101") == 1
    assert joined.count("FR-102") == 1
    assert joined.count("FR-103") == 1
    assert len(sections) == 1
    assert sections[0]["title"].startswith("4.1")


def test_split_sections_keeps_preamble_before_first_heading():
    """第一个标题之前的需求表/FR 条目必须进入生成输入。"""
    source = "FR-101 登录必须校验密码\n## 4.1 登录\n正文一\n## 4.2 支付\n正文二"
    sections = casegen.split_sections(source)
    assert any("FR-101" in item["text"] for item in sections)
    assert sections[0]["text"].startswith("FR-101")


def test_normalize_case_clips_fields_to_save_contract():
    """模型输出的长字段要先收敛到 CaseIn 上限，避免整表保存 400。"""
    item = casegen.normalize_case({
        "name": "n" * 250,
        "module": "m" * 120,
        "submodule": "s" * 120,
        "feature_point": "f" * 120,
        "test_type": "t" * 70,
        "strategy": "正向",
    })
    assert len(item["name"]) == 200
    assert len(item["module"]) == 100
    assert len(item["submodule"]) == 100
    assert len(item["feature_point"]) == 100
    assert len(item["test_type"]) == 64
