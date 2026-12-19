"""技能参考资料的只读访问（多文件 Skill 运行时的安全切片）。

只暴露 ``references/`` 下的 ``.md`` / ``.txt`` 小型文本，不开放 ``scripts/``、
``SKILL.md`` 或任意路径；读取时复用与技能正文一致的凭据与接管校验。
"""

from __future__ import annotations

import os
from pathlib import Path

from app.errors import AppError, ErrorCode
from app.harness.prompts.system import assert_no_secret_leak, assert_no_takeover
from app.harness.skills.storage import (
    SKILL_REFERENCE_DIR,
    SKILL_REFERENCE_MAX_BYTES,
    SKILL_REFERENCE_MAX_FILES,
    SKILL_REFERENCE_SUFFIXES,
    skill_path,
)


def _references_root(skill_id: str) -> Path:
    """返回已登记技能的 references 目录；ID 未登记或非法时抛错。"""
    return skill_path(skill_id).parent / SKILL_REFERENCE_DIR


def list_skill_references(skill_id: str) -> tuple[str, ...]:
    """列出当前技能可读的参考文件（相对技能根目录），目录缺失返回空。"""
    root = _references_root(skill_id)
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise AppError(ErrorCode.VALIDATION, "技能参考目录规格非法")
    if not root.exists():
        return ()
    found: list[str] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for directory in sorted(dirnames):
            candidate = current_path / directory
            if directory.startswith(".") or candidate.is_symlink():
                raise AppError(ErrorCode.VALIDATION, "技能参考目录包含不允许的路径")
        for filename in sorted(filenames):
            candidate = current_path / filename
            if candidate.is_symlink():
                raise AppError(ErrorCode.VALIDATION, "技能参考目录包含符号链接")
            if filename.startswith(".") or candidate.suffix.lower() not in SKILL_REFERENCE_SUFFIXES:
                continue
            if not candidate.is_file():
                raise AppError(ErrorCode.VALIDATION, "技能参考条目规格非法")
            if candidate.stat().st_size > SKILL_REFERENCE_MAX_BYTES:
                raise AppError(ErrorCode.VALIDATION, "技能参考文件超过大小上限")
            found.append(f"{SKILL_REFERENCE_DIR}/{candidate.relative_to(root).as_posix()}")
            if len(found) > SKILL_REFERENCE_MAX_FILES:
                raise AppError(ErrorCode.VALIDATION, "技能参考文件数量超过上限")
    return tuple(sorted(found))


def read_skill_reference(skill_id: str, relative_path: str) -> str:
    """读取单个参考文件正文；仅允许清单内的 references/*.md|txt。"""
    normalized = str(relative_path or "").strip().replace("\\", "/")
    prefix = f"{SKILL_REFERENCE_DIR}/"
    parts = normalized.split("/")
    if (
        "\x00" in normalized
        or not normalized.startswith(prefix)
        or any(part in {"", ".", ".."} or part.startswith(".") for part in parts)
    ):
        raise AppError(ErrorCode.VALIDATION, "技能参考文件路径非法")
    available = set(list_skill_references(skill_id))
    if normalized not in available:
        raise AppError(ErrorCode.NOT_FOUND, "技能参考文件不存在")
    root = _references_root(skill_id).resolve()
    target = _references_root(skill_id).joinpath(*parts[1:])
    if target.is_symlink():
        raise AppError(ErrorCode.VALIDATION, "技能参考文件路径非法")
    resolved = target.resolve()
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能参考文件不存在")
    data = resolved.read_bytes()
    if len(data) > SKILL_REFERENCE_MAX_BYTES:
        raise AppError(ErrorCode.VALIDATION, "技能参考文件超过大小上限")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(ErrorCode.VALIDATION, "技能参考文件不是有效 UTF-8 文本") from exc
    if "\x00" in text:
        raise AppError(ErrorCode.VALIDATION, "技能参考文件包含非法字符")
    assert_no_secret_leak(text)
    assert_no_takeover(text)
    return text.replace("\r\n", "\n").replace("\r", "\n")
