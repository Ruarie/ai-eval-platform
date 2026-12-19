"""内置技能脚本的只读清单与向会话工作区的受控同步。

脚本只在 ``scripts/*.py`` 白名单内，同步到会话工作区 ``.aieval/skills/<id>/scripts/`` 后，
由 Agent 通过既有的 ``bash`` 工具在 Runner 沙箱与权限档审批下执行；API 进程不直接运行脚本。
"""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Final

from app.errors import AppError, ErrorCode
from app.harness.skills.storage import (
    SKILL_SCRIPT_DIR,
    SKILL_SCRIPT_MAX_BYTES,
    SKILL_SCRIPT_MAX_FILES,
    skill_path,
)

WORKSPACE_SKILL_ROOT: Final[str] = ".aieval/skills"


def _scripts_root(skill_id: str) -> Path:
    """返回已登记技能的 scripts 目录；ID 未登记或非法时抛错。"""
    return skill_path(skill_id).parent / SKILL_SCRIPT_DIR


def list_skill_scripts(skill_id: str) -> tuple[str, ...]:
    """列出当前技能可同步的内置 Python 脚本（相对技能根目录）。"""
    root = _scripts_root(skill_id)
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise AppError(ErrorCode.VALIDATION, "技能脚本目录规格非法")
    if not root.exists():
        return ()
    found: list[str] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for directory in sorted(dirnames):
            candidate = current_path / directory
            if directory.startswith(".") or candidate.is_symlink():
                raise AppError(ErrorCode.VALIDATION, "技能脚本目录包含不允许的路径")
        for filename in sorted(filenames):
            candidate = current_path / filename
            if candidate.is_symlink():
                raise AppError(ErrorCode.VALIDATION, "技能脚本目录包含符号链接")
            if filename.startswith(".") or candidate.suffix.lower() != ".py":
                continue
            if not candidate.is_file():
                raise AppError(ErrorCode.VALIDATION, "技能脚本条目规格非法")
            if candidate.stat().st_size > SKILL_SCRIPT_MAX_BYTES:
                raise AppError(ErrorCode.VALIDATION, "技能脚本超过大小上限")
            found.append(f"{SKILL_SCRIPT_DIR}/{candidate.relative_to(root).as_posix()}")
            if len(found) > SKILL_SCRIPT_MAX_FILES:
                raise AppError(ErrorCode.VALIDATION, "技能脚本数量超过上限")
    return tuple(sorted(found))


def read_skill_script(skill_id: str, relative_path: str) -> str:
    """读取并做语法校验的单个内置脚本；只允许清单内的 scripts/*.py。"""
    normalized = str(relative_path or "").strip().replace("\\", "/")
    prefix = f"{SKILL_SCRIPT_DIR}/"
    parts = normalized.split("/")
    if (
        "\x00" in normalized
        or not normalized.startswith(prefix)
        or any(part in {"", ".", ".."} or part.startswith(".") for part in parts)
    ):
        raise AppError(ErrorCode.VALIDATION, "技能脚本路径非法")
    if normalized not in set(list_skill_scripts(skill_id)):
        raise AppError(ErrorCode.NOT_FOUND, "技能脚本不存在")
    root = _scripts_root(skill_id).resolve()
    target = _scripts_root(skill_id).joinpath(*parts[1:])
    if target.is_symlink():
        raise AppError(ErrorCode.VALIDATION, "技能脚本路径非法")
    resolved = target.resolve()
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能脚本不存在")
    data = resolved.read_bytes()
    if len(data) > SKILL_SCRIPT_MAX_BYTES:
        raise AppError(ErrorCode.VALIDATION, "技能脚本超过大小上限")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(ErrorCode.VALIDATION, "技能脚本不是有效 UTF-8 文本") from exc
    try:
        compile(text, f"{skill_id}/{normalized}", "exec")
    except SyntaxError as exc:
        raise AppError(ErrorCode.VALIDATION, "技能脚本语法无效") from exc
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _ensure_safe_dir(path: Path) -> None:
    """逐级确认目录不是符号链接/普通文件后再创建，阻断工作区内的路径逃逸。"""
    if path.is_symlink():
        raise AppError(ErrorCode.VALIDATION, "技能脚本同步目录不安全")
    if path.exists() and not path.is_dir():
        raise AppError(ErrorCode.VALIDATION, "技能脚本同步目录不安全")
    path.mkdir(exist_ok=True)
    if path.is_symlink():
        raise AppError(ErrorCode.VALIDATION, "技能脚本同步目录不安全")


def _write_text_atomic(target: Path, text: str) -> None:
    """原子写入脚本副本，避免并发读取到半写入文件。"""
    with NamedTemporaryFile(
        "w", encoding="utf-8", newline="\n", dir=target.parent, delete=False
    ) as handle:
        handle.write(text)
        temp_path = Path(handle.name)
    try:
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def materialize_skill_scripts(skill_id: str, workspace_dir: str) -> tuple[str, ...]:
    """把当前技能脚本文本同步到会话工作区并返回相对路径；无脚本技能返回空。"""
    scripts = list_skill_scripts(skill_id)
    if not scripts:
        return ()
    base = Path(workspace_dir).resolve()
    if not base.is_dir():
        raise AppError(ErrorCode.VALIDATION, "会话工作区不可用于同步技能脚本")
    current = base
    for part in (*WORKSPACE_SKILL_ROOT.split("/"), skill_id, SKILL_SCRIPT_DIR):
        current = current / part
        _ensure_safe_dir(current)
    materialized: list[str] = []
    for relative in scripts:
        text = read_skill_script(skill_id, relative)
        relative_parts = relative.split("/")[1:]
        parent = current
        for part in relative_parts[:-1]:
            parent = parent / part
            _ensure_safe_dir(parent)
        target = parent / relative_parts[-1]
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise AppError(ErrorCode.VALIDATION, "技能脚本同步目标不安全")
        _write_text_atomic(target, text)
        materialized.append(f"{WORKSPACE_SKILL_ROOT}/{skill_id}/{relative}")
    return tuple(materialized)
