"""技能参考文件只读运行时：路径约束、分页、注册范围与权限档。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.agent.skill_tools import register_skill_reference_tool
from app.errors import AppError, ErrorCode
from app.harness.execution.context import ToolExecutionContext
from app.harness.execution.registry import ToolRegistry
from app.harness.security.permission_tier import decide
from app.harness.skills.references import list_skill_references, read_skill_reference
from app.harness.skills.storage import ensure_skill_files


def _context() -> ToolExecutionContext:
    return ToolExecutionContext(session_id="session-1", user_id="actor-1")


def test_builtin_prd_review_skill_exposes_only_reference_markdown() -> None:
    references = list_skill_references("skill-7vb8ftm4")
    assert references == ("references/gap-report-template.md",)
    text = read_skill_reference("skill-7vb8ftm4", references[0])
    assert "PRD 与交互稿差异报告" in text
    assert "## 五、差异表" in text
    assert "\r" not in text
    assert list_skill_references("skill-testcase") == ()
    assert list_skill_references("skill-lv7tfcwu") == ()


@pytest.mark.parametrize("path", [
    "SKILL.md",
    "../SKILL.md",
    "references/../SKILL.md",
    "references/../../secrets.md",
    "/etc/passwd",
    "references\\..\\SKILL.md",
    "references/",
    "references/.hidden.md",
    "scripts/run.py",
    "references/missing.md",
    "",
    "references//x.md",
])
def test_reference_read_rejects_out_of_scope_or_missing_paths(path: str) -> None:
    with pytest.raises(AppError) as error:
        read_skill_reference("skill-7vb8ftm4", path)
    assert error.value.code in {ErrorCode.VALIDATION, ErrorCode.NOT_FOUND}


def test_reference_sync_preserves_runtime_custom_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_SKILLS_ROOT", str(tmp_path / "skills"))
    ensure_skill_files()
    assert list_skill_references("skill-7vb8ftm4") == ("references/gap-report-template.md",)
    runtime_ref = tmp_path / "skills" / "skill-7vb8ftm4" / "references" / "gap-report-template.md"
    runtime_ref.write_text("# 管理员定制参考\n", encoding="utf-8")
    ensure_skill_files()
    assert runtime_ref.read_text(encoding="utf-8") == "# 管理员定制参考\n"


def test_reference_guard_rejects_suspicious_runtime_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_SKILLS_ROOT", str(tmp_path / "skills"))
    ensure_skill_files()
    target = tmp_path / "skills" / "skill-7vb8ftm4" / "references" / "gap-report-template.md"
    target.write_text("# 报告\napi_key: not-real\n", encoding="utf-8")
    with pytest.raises(AppError) as error:
        read_skill_reference("skill-7vb8ftm4", "references/gap-report-template.md")
    assert error.value.code == ErrorCode.VALIDATION


@pytest.mark.skipif(os.name == "nt", reason="Windows 创建符号链接需要额外权限")
def test_reference_listing_rejects_symlink_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_SKILLS_ROOT", str(tmp_path / "skills"))
    ensure_skill_files()
    outside = tmp_path / "outside.md"
    outside.write_text("outside", encoding="utf-8")
    link = tmp_path / "skills" / "skill-7vb8ftm4" / "references" / "escape.md"
    link.symlink_to(outside)
    with pytest.raises(AppError) as error:
        list_skill_references("skill-7vb8ftm4")
    assert error.value.code == ErrorCode.VALIDATION


def test_skill_read_tool_lists_and_paginates_only_bound_skill() -> None:
    registry = ToolRegistry()
    register_skill_reference_tool(registry, "skill-7vb8ftm4")
    tool = registry.get("skill.read")
    context = _context()
    listed = tool.handler({}, None, context)
    assert listed["skill_id"] == "skill-7vb8ftm4"
    assert listed["available"] == ["references/gap-report-template.md"]
    assert listed["items"] == []

    full = read_skill_reference("skill-7vb8ftm4", "references/gap-report-template.md")
    first = tool.handler({
        "path": "references/gap-report-template.md", "max_chars": 100,
    }, None, context)
    item = first["items"][0]
    assert item["text"] == full[:100]
    assert item["offset"] == 0
    assert item["next_offset"] == 100
    assert item["total_chars"] == len(full)

    collected = item["text"]
    offset = item["next_offset"]
    pages = 1
    while offset is not None:
        page = tool.handler({
            "path": "references/gap-report-template.md",
            "offset": offset,
            "max_chars": 4000,
        }, None, context)["items"][0]
        assert page["offset"] == offset
        collected += page["text"]
        offset = page["next_offset"]
        pages += 1
    assert collected == full
    assert pages >= 2
    with pytest.raises(AppError):
        tool.handler({"path": "references/missing.md"}, None, context)


def test_skill_read_tool_requires_authorized_context() -> None:
    registry = ToolRegistry()
    register_skill_reference_tool(registry, "skill-7vb8ftm4")
    tool = registry.get("skill.read")
    with pytest.raises(AppError) as error:
        tool.handler({}, None, ToolExecutionContext())
    assert error.value.code == ErrorCode.UNAUTHORIZED


def test_skill_read_tool_registration_skips_skills_without_references() -> None:
    registry = ToolRegistry()
    register_skill_reference_tool(registry, "skill-lv7tfcwu")
    assert registry.find("skill.read") is None


@pytest.mark.parametrize("tier", ["tier1", "tier2", "tier3"])
def test_skill_read_is_read_only_without_extra_approval(tier: str) -> None:
    assert decide("skill.read", {}, tier) == "auto"
