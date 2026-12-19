"""Harness 技能体系：技能目录与启用门禁（M10 阶段 4，SK-4/SK-5）。

``SKILL_CATALOG`` 只登记仍可执行的用例生成技能；停用技能不再暴露索引或正文。
``list_hints`` 返回轻量 SkillHint 供 legacy 路由注入；完整工作流见 ``workflows.py``。
"""

from __future__ import annotations

from collections.abc import Mapping

from app.errors import AppError, ErrorCode
from app.harness.contracts import SkillHint
from app.harness.skills.storage import list_skill_metadata, read_skill_metadata

# 技能目录（单一事实源；skill_id → (名称, 一句话描述, kind)）
SKILL_CATALOG: dict[str, tuple[str, str, str]] = {
    "skill-testcase": ("用例生成", "核实需求来源与测试分支，生成可执行、可审核的用例草稿", "testcase"),
    "skill-7vb8ftm4": (
        "PRD 与交互稿差异审查",
        "对照 PRD 与交互稿建立应有/实有清单，双向识别缺失、不一致与 PRD 未覆盖项，输出带依据和建议的结构化差异报告",
        "review",
    ),
    "skill-lv7tfcwu": (
        "变更回归测试方案",
        "从提交、diff、文件行号或模块出发，结合可读源码梳理改动影响链，输出回归测试方案、测试点与待确认项",
        "test_plan",
    ),
    "skill-6w14lym8": (
        "XMind 转测试用例",
        "解析 XMind 8/2020+ 脑图并输出标准 8 列测试用例 Excel，支持层级推断、备注、图片与可配置表头",
        "case_convert",
    ),
    "skill-9gcyehoj": (
        "测试用例合规性检查",
        "校验测试用例 Excel 的命名、八列表头顺序与分类取值，输出 Markdown/Excel 报告，并可生成列顺序修复与空值补齐副本",
        "case_compliance",
    ),
}


def skill_to_kind(skill_id: str) -> str:
    """skill_id → kind 映射；未映射抛 AppError(VALIDATION)。"""
    entry = SKILL_CATALOG.get(skill_id)
    if entry is None:
        raise AppError(ErrorCode.VALIDATION, f"未知技能：{skill_id}")
    return entry[2]


def assert_skill_enabled(skill_id: str) -> None:
    """拒绝未登记技能，并复验运行文件的启用状态；缺失或非法时不降级。"""
    if skill_id not in SKILL_CATALOG:
        raise AppError(ErrorCode.VALIDATION, f"未知技能：{skill_id}")
    read_skill_metadata(skill_id)


def get_hint(skill_id: str) -> SkillHint:
    """取单个 SkillHint；未注册抛 AppError(VALIDATION)。"""
    entry = SKILL_CATALOG.get(skill_id)
    if entry is None:
        raise AppError(ErrorCode.VALIDATION, f"未知技能：{skill_id}")
    return SkillHint(skill_id=skill_id, name=entry[0], summary=entry[1])


def list_hints() -> list[SkillHint]:
    """返回全部 SkillHint（M7 晚波契约），供 M4 路由注入与
    前端 ``skillLabels.ts`` 对齐（SK-5）。"""
    # 仅读取每个 SKILL.md 的固定头部，禁止在技能目录阶段加载工作流正文。
    metadata_by_id = {metadata.skill_id: metadata for metadata in list_skill_metadata()}
    hints: list[SkillHint] = []
    for skill_id, entry in SKILL_CATALOG.items():
        metadata = metadata_by_id.get(skill_id)
        if metadata is not None and not metadata.enabled:
            continue
        hints.append(
            SkillHint(
                skill_id=skill_id,
                name=metadata.name if metadata else entry[0],
                summary=metadata.summary if metadata else entry[1],
            )
        )
    return hints


def plan_skill_id(state: Mapping[str, object] | None) -> str | None:
    """从 GraphState.plan 取本轮 skill_id 索引；空串视为未选中。

    只返回索引，不返回工作流正文（Progressive Disclosure / SK-1）。
    """
    if not isinstance(state, Mapping):
        return None
    plan = state.get("plan")
    if not isinstance(plan, Mapping):
        return None
    raw = plan.get("skill_id")
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text or None
