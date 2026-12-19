"""内置技能脚本同步与 XMind 转用例端到端回归（不访问网络）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from app.errors import AppError, ErrorCode
from app.harness.skills.scripts import (
    list_skill_scripts,
    materialize_skill_scripts,
    read_skill_script,
)


def _xmind_content() -> list[dict]:
    """构造最小的 XMind 2020+ 多层级脑图，覆盖备注与优先级。"""
    return [{
        "title": "Sheet1",
        "rootTopic": {
            "title": "登录功能",
            "children": {
                "attached": [{
                    "title": "账号密码登录",
                    "children": {
                        "attached": [{
                            "title": "手机号校验",
                            "children": {
                                "attached": [{
                                    "title": "正确手机号登录成功",
                                    "notes": {"plain": {"content": (
                                        "前置：已注册账号\n"
                                        "步骤：\n1. 输入正确手机号和密码\n2. 点击登录\n"
                                        "预期：\n1. 进入首页\n优先级：HX"
                                    )}},
                                }],
                            },
                        }],
                    },
                }],
            },
        },
    }]


def test_builtin_script_lists_and_path_scope() -> None:
    assert list_skill_scripts("skill-6w14lym8") == (
        "scripts/parse_xmind.py", "scripts/run.py", "scripts/xmind_to_excel.py",
    )
    assert list_skill_scripts("skill-9gcyehoj") == (
        "scripts/check_compliance.py", "scripts/reorder_and_fill.py",
    )
    assert list_skill_scripts("skill-lv7tfcwu") == ()
    assert list_skill_scripts("skill-7vb8ftm4") == ()
    text = read_skill_script("skill-6w14lym8", "scripts/run.py")
    assert "def main()" in text
    compliance = read_skill_script("skill-9gcyehoj", "scripts/check_compliance.py")
    assert "VALID_PRIORITIES" in compliance
    for path in (
        "../run.py", "scripts/../run.py", "/etc/passwd", "scripts\\..\\run.py",
        "references/gap-report-template.md", "scripts/missing.py", "",
    ):
        with pytest.raises(AppError) as error:
            read_skill_script("skill-6w14lym8", path)
        assert error.value.code in {ErrorCode.VALIDATION, ErrorCode.NOT_FOUND}


def test_materialize_scripts_into_workspace_and_overwrite_stale_copy(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with pytest.raises(AppError) as missing:
        materialize_skill_scripts("skill-6w14lym8", str(tmp_path / "missing"))
    assert missing.value.code == ErrorCode.VALIDATION

    paths = materialize_skill_scripts("skill-6w14lym8", str(workspace))
    assert paths == (
        ".aieval/skills/skill-6w14lym8/scripts/parse_xmind.py",
        ".aieval/skills/skill-6w14lym8/scripts/run.py",
        ".aieval/skills/skill-6w14lym8/scripts/xmind_to_excel.py",
    )
    for relative in paths:
        assert (workspace / relative).is_file()
    run_py = workspace / ".aieval/skills/skill-6w14lym8/scripts/run.py"
    original = run_py.read_text(encoding="utf-8")
    run_py.write_text("# stale copy\n", encoding="utf-8")
    materialize_skill_scripts("skill-6w14lym8", str(workspace))
    assert run_py.read_text(encoding="utf-8") == original
    assert materialize_skill_scripts("skill-lv7tfcwu", str(workspace)) == ()


@pytest.mark.skipif(os.name == "nt", reason="Windows 创建符号链接需要额外权限")
def test_materialize_rejects_symlink_escape_in_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (workspace / ".aieval").symlink_to(outside)
    with pytest.raises(AppError) as error:
        materialize_skill_scripts("skill-6w14lym8", str(workspace))
    assert error.value.code == ErrorCode.VALIDATION
    assert not (outside / "skills").exists()


def test_xmind_conversion_end_to_end_with_real_script(tmp_path: Path) -> None:
    """通过真实 subprocess 执行同步后的 run.py，验证 XMind 解析与 Excel 输出。"""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    paths = materialize_skill_scripts("skill-6w14lym8", str(workspace))
    run_py = workspace / paths[1]
    source = workspace / "登录功能.xmind"
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json.dumps(_xmind_content(), ensure_ascii=False))
    output = workspace / "登录功能-测试用例.xlsx"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, str(run_py), "-i", str(source), "-o", str(output), "--no-images"],
        cwd=workspace, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60, check=False, env=env,
    )
    assert result.returncode == 0, result.stderr[-1000:]
    assert output.is_file()
    workbook = load_workbook(output)
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    assert headers[:8] == [
        "模块", "子模块", "测试点描述", "用例描述", "前提条件", "操作步骤", "预期结果", "优先级",
    ]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2, max_row=2)]
    assert rows[0][3] == "正确手机号登录成功"
    assert "已注册账号" in (rows[0][4] or "")
    assert "点击登录" in (rows[0][5] or "")
    assert "进入首页" in (rows[0][6] or "")
    assert rows[0][7] == "HX"


def test_xmind_conversion_rejects_excessive_expanded_archive(tmp_path: Path) -> None:
    """高度可压缩的伪 XMind 应在解析前被展开大小上限拒绝。"""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    paths = materialize_skill_scripts("skill-6w14lym8", str(workspace))
    run_py = workspace / paths[1]
    source = workspace / "oversized.xmind"
    output = workspace / "oversized.xlsx"
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
        chunk = b" " * (1024 * 1024)
        for member in ("content.json", "resources/a.png", "resources/b.png"):
            with archive.open(member, "w") as stream:
                for _ in range(22):
                    stream.write(chunk)

    result = subprocess.run(
        [sys.executable, str(run_py), "-i", str(source), "-o", str(output), "--no-images"],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )

    assert result.returncode != 0
    assert "64MiB" in result.stderr
    assert not output.exists()


def test_compliance_check_and_reorder_end_to_end_with_real_scripts(tmp_path: Path) -> None:
    """真实运行合规校验与重排修复脚本，验证平台「用例分类」同义列兼容。"""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    paths = materialize_skill_scripts("skill-9gcyehoj", str(workspace))
    checker = workspace / paths[0]
    reorder = workspace / paths[1]
    source = workspace / "【web】【造化】主页-登录.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([
        "模块", "子模块", "测试点描述", "用例描述",
        "前提条件", "操作步骤", "预期结果", "用例分类",
    ])
    sheet.append([
        "主页", "登录", "手机号校验", "正确手机号登录成功",
        "已注册账号", "1. 输入手机号\n2. 点击登录", "1. 进入首页", "HX",
    ])
    workbook.save(source)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    report = workspace / "合规校验报告.md"
    checked = subprocess.run(
        [sys.executable, str(checker), "--input", str(source), "--mode", "single",
         "--output", str(report)],
        cwd=workspace, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60, check=False, env=env,
    )
    assert checked.returncode == 0, checked.stderr[-1000:]
    report_text = report.read_text(encoding="utf-8")
    assert "完全合规" in report_text
    assert "| 优先级 | ✅ | 用例分类 |" in report_text

    fixed = workspace / "修复副本.xlsx"
    reordered = subprocess.run(
        [sys.executable, str(reorder), "-i", str(source), "-o", str(fixed)],
        cwd=workspace, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60, check=False, env=env,
    )
    assert reordered.returncode == 0, reordered.stderr[-1000:]
    fixed_sheet = load_workbook(fixed).active
    assert [cell.value for cell in fixed_sheet[1]] == [
        "模块", "子模块", "功能点", "测试点", "前提条件", "测试步骤", "预期结果", "优先级",
    ]
    assert [cell.value for cell in fixed_sheet[2]] == [
        "主页", "登录", "手机号校验", "正确手机号登录成功",
        "已注册账号", "1. 输入手机号\n2. 点击登录", "1. 进入首页", "HX",
    ]
