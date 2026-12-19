"""技能文件存储：统一 ``skills/<skill_id>/SKILL.md`` 规格与按需读取。

技能目录只读取固定大小的 YAML 风格头部以生成 Hint；具备用例生成能力的
主运行按回合读取完整工作流快照。运行环境可通过 ``AGENT_SKILLS_ROOT`` 把可编辑副本放到
``/data/skills``，避免修改镜像内的代码文件后在重建时丢失。
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Final

from app.errors import AppError, ErrorCode
from app.harness.prompts.system import assert_no_secret_leak, assert_no_takeover

SKILL_FILENAME: Final[str] = "SKILL.md"
HEADER_READ_LIMIT: Final[int] = 8192
SKILL_REFERENCE_DIR: Final[str] = "references"
SKILL_REFERENCE_SUFFIXES: Final[frozenset[str]] = frozenset({".md", ".txt"})
SKILL_REFERENCE_MAX_BYTES: Final[int] = 64 * 1024
SKILL_REFERENCE_MAX_FILES: Final[int] = 32
SKILL_SCRIPT_DIR: Final[str] = "scripts"
SKILL_SCRIPT_MAX_BYTES: Final[int] = 128 * 1024
SKILL_SCRIPT_MAX_FILES: Final[int] = 8
SKILL_IDS: Final[tuple[str, ...]] = (
    "skill-testcase",
    "skill-7vb8ftm4",
    "skill-lv7tfcwu",
    "skill-6w14lym8",
    "skill-9gcyehoj",
)
SKILL_KINDS: Final[dict[str, str]] = {
    "skill-testcase": "testcase",
    "skill-7vb8ftm4": "review",
    "skill-lv7tfcwu": "test_plan",
    "skill-6w14lym8": "case_convert",
    "skill-9gcyehoj": "case_compliance",
}
# 仅精确匹配未修改的旧内置全文才升级；版本号相同的管理员定制文件绝不覆盖。
_LEGACY_TEMPLATE_DIGESTS: Final[dict[str, frozenset[str]]] = {
    "skill-testcase": frozenset({
        "94ce908bad6253d73a759f60bcef7e6ae99d49261aefd0b12cb81048840667fc",
        # 线上存量完整匹配 f8b9844 首次发布的默认模板，不以版本号猜测定制内容。
        "dbeb34efe8f6b945b1c50227a36d362bc397104731afd4a3eaa3de42febe40ee",
        # 2026-12-07 质量提示写入前的默认 2.0 全文。只改一字的定制副本不在此列。
        "3cd16deec2017800b76db04b14e9130feddb4bc1f7ca929d4dbc46d1e1ec67c5",
    }),
}
_SKILL_ID_RE: Final[re.Pattern[str]] = re.compile(r"^skill-[a-z0-9-]{1,56}$")
_REQUIRED_HEADER_KEYS: Final[frozenset[str]] = frozenset(
    {"id", "name", "kind", "version", "enabled", "summary"}
)
# 本地线程与 Linux 多进程共用写入互斥；读取仍只依赖完整文件的原子替换。
_SKILL_WRITE_LOCK = RLock()


@dataclass(frozen=True, slots=True)
class SkillMetadata:
    """SKILL.md 头部的轻量目录信息，不包含工作流正文。"""

    skill_id: str
    name: str
    kind: str
    version: str
    enabled: bool
    summary: str


@dataclass(frozen=True, slots=True)
class SkillDocument:
    """供管理预览及回合注入的不可变全文与乐观并发修订标识。"""

    metadata: SkillMetadata
    content: str
    revision: str

    @property
    def workflow(self) -> str:
        """从同一个已校验全文快照提取正文，不重读磁盘造成修订漂移。"""
        return self.content.split("\n---\n", 1)[1].strip()


def _template_root() -> Path:
    """返回随应用发布的默认技能模板目录。"""
    return Path(__file__).resolve().with_name("files")


def get_skills_root() -> Path:
    """返回运行时技能目录；容器优先使用数据卷中的持久化副本。"""
    configured = os.getenv("AGENT_SKILLS_ROOT", "").strip()
    return Path(configured).resolve() if configured else _template_root()


def _validate_skill_id(skill_id: str) -> str:
    """校验技能 ID，阻断路径穿越及未登记技能的文件访问。"""
    normalized = str(skill_id or "").strip()
    if not _SKILL_ID_RE.fullmatch(normalized) or normalized not in SKILL_KINDS:
        raise AppError(ErrorCode.NOT_FOUND, "技能文件不存在")
    return normalized


def skill_path(skill_id: str) -> Path:
    """返回一个已校验 ID 的运行时 SKILL.md 路径，不创建文件。"""
    return get_skills_root() / _validate_skill_id(skill_id) / SKILL_FILENAME


@contextmanager
def _skill_mutation_lock(target: Path) -> Iterator[None]:
    """将指纹复查与替换串行化，防止启动升级覆盖已保存的定制内容。

    Linux Compose 的多个 API 进程通过保留的旁路文件锁协同；不能锁住会被
    原子替换的 SKILL.md 本身，也不能删除锁文件造成不同进程持有不同 inode。
    Windows 本地开发仅使用线程锁，不承担 Linux 多进程部署语义。
    """
    with _SKILL_WRITE_LOCK:
        if os.name == "nt":
            yield
            return
        import fcntl

        try:
            descriptor = os.open(target.parent / ".skill-write.lock", os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            raise AppError(ErrorCode.CONCURRENCY, "技能文件写入锁不可用，请稍后重试") from None
        with os.fdopen(descriptor, "r+", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX)
            except OSError:
                raise AppError(ErrorCode.CONCURRENCY, "技能文件写入锁不可用，请稍后重试") from None
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def ensure_skill_files() -> None:
    """仅初始化已登记模板，或升级精确匹配的旧默认副本；保留管理员定制。"""
    target_root = get_skills_root()
    template_root = _template_root()
    for skill_id in SKILL_IDS:
        target = target_root / skill_id / SKILL_FILENAME
        source = template_root / skill_id / SKILL_FILENAME
        if not source.is_file():
            raise RuntimeError(f"内置技能模板缺失：{skill_id}")
        if target.resolve() == source.resolve():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with _skill_mutation_lock(target):
            # 等待其他写入完成后再判断旧模板，不能用等待前的指纹决定覆盖。
            should_write = True
            if target.is_file():
                raw = target.read_bytes()
                legacy_digests = _LEGACY_TEMPLATE_DIGESTS.get(skill_id, frozenset())
                digest = sha256(raw).hexdigest()
                # Windows 文本模式可能把模板写成 CRLF；换行差异不算管理员定制。
                normalized_digest = sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
                if digest not in legacy_digests and normalized_digest not in legacy_digests:
                    should_write = False
            if should_write:
                _write_skill_document(
                    target, _normalize_skill_document(skill_id, source.read_text("utf-8"))
                )
            _sync_skill_references(skill_id, template_root, target_root)
            _sync_skill_scripts(skill_id, template_root, target_root)


def _write_bytes_atomic(target: Path, data: bytes) -> None:
    """与技能文件相同地用临时文件原子替换，避免半写入参考文件。"""
    with NamedTemporaryFile("wb", dir=target.parent, delete=False) as handle:
        handle.write(data)
        temp_path = Path(handle.name)
    try:
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _sync_skill_references(skill_id: str, template_root: Path, target_root: Path) -> None:
    """把内置参考文件补齐到运行时目录；已存在文件一律不覆盖。"""
    source_dir = template_root / skill_id / SKILL_REFERENCE_DIR
    if not source_dir.is_dir():
        return
    target_dir = target_root / skill_id / SKILL_REFERENCE_DIR
    for current, dirnames, filenames in os.walk(source_dir, followlinks=False):
        current_path = Path(current)
        for directory in sorted(dirnames):
            if (current_path / directory).is_symlink():
                raise RuntimeError(f"内置技能参考目录不能包含符号链接：{skill_id}")
        for filename in sorted(filenames):
            source = current_path / filename
            if source.is_symlink():
                raise RuntimeError(f"内置技能参考文件不能是符号链接：{skill_id}")
            if source.suffix.lower() not in SKILL_REFERENCE_SUFFIXES:
                continue
            relative = source.relative_to(source_dir)
            if any(part.startswith(".") or part in {"", ".", ".."} for part in relative.parts):
                raise RuntimeError(f"内置技能参考路径非法：{skill_id}")
            data = source.read_bytes()
            if len(data) > SKILL_REFERENCE_MAX_BYTES:
                raise RuntimeError(f"内置技能参考文件超过大小上限：{skill_id}")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise RuntimeError(f"内置技能参考文件不是有效 UTF-8：{skill_id}") from exc
            assert_no_secret_leak(text)
            assert_no_takeover(text)
            target = target_dir / relative
            if target.exists() or target.is_symlink():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_bytes_atomic(target, data)


def _sync_skill_scripts(skill_id: str, template_root: Path, target_root: Path) -> None:
    """同步内置技能脚本到运行时目录；脚本按发布版本原子覆盖，确保不运行陈旧副本。"""
    source_dir = template_root / skill_id / SKILL_SCRIPT_DIR
    if not source_dir.is_dir():
        return
    target_dir = target_root / skill_id / SKILL_SCRIPT_DIR
    if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
        raise RuntimeError(f"运行时技能脚本目录规格非法：{skill_id}")
    seen = 0
    for current, dirnames, filenames in os.walk(source_dir, followlinks=False):
        current_path = Path(current)
        for directory in sorted(dirnames):
            if (current_path / directory).is_symlink():
                raise RuntimeError(f"内置技能脚本目录不能包含符号链接：{skill_id}")
        for filename in sorted(filenames):
            source = current_path / filename
            if source.is_symlink():
                raise RuntimeError(f"内置技能脚本不能是符号链接：{skill_id}")
            if source.suffix.lower() != ".py":
                continue
            relative = source.relative_to(source_dir)
            if any(part.startswith(".") or part in {"", ".", ".."} for part in relative.parts):
                raise RuntimeError(f"内置技能脚本路径非法：{skill_id}")
            data = source.read_bytes()
            if len(data) > SKILL_SCRIPT_MAX_BYTES:
                raise RuntimeError(f"内置技能脚本超过大小上限：{skill_id}")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise RuntimeError(f"内置技能脚本不是有效 UTF-8：{skill_id}") from exc
            try:
                compile(text, f"{skill_id}/{relative.as_posix()}", "exec")
            except SyntaxError as exc:
                raise RuntimeError(f"内置技能脚本语法无效：{skill_id}") from exc
            seen += 1
            if seen > SKILL_SCRIPT_MAX_FILES:
                raise RuntimeError(f"内置技能脚本数量超过上限：{skill_id}")
            target = target_dir / relative
            if target.is_symlink():
                raise RuntimeError(f"运行时技能脚本目标不能是符号链接：{skill_id}")
            if target.is_file() and target.read_bytes() == data:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.parent.resolve().is_relative_to(target_dir.resolve()):
                raise RuntimeError(f"运行时技能脚本目标越出目录：{skill_id}")
            _write_bytes_atomic(target, data)


def skill_file_exists(skill_id: str) -> bool:
    """检查统一技能文件是否存在；调用方据此决定是否可以继续加载。"""
    return skill_path(skill_id).is_file()


def _parse_header(header: str, *, expected_skill_id: str) -> SkillMetadata:
    """解析固定六码头部；不引入通用 YAML 解释器以减少可执行语义。"""
    assert_no_secret_leak(header)
    # 头部 name/summary 会作为技能 Hint 注入模型；轻量目录读取也必须走接管校验，
    # 不能只依赖完整文档路径的 _split_document。
    assert_no_takeover(header)
    if not header.startswith("---\n"):
        raise AppError(ErrorCode.VALIDATION, "技能文件头部必须以 --- 开始")
    end = header.find("\n---\n", 4)
    if end < 0:
        raise AppError(ErrorCode.VALIDATION, "技能文件头部不完整或超过读取上限")
    values: dict[str, str] = {}
    for raw_line in header[4:end].splitlines():
        if not raw_line or ":" not in raw_line:
            raise AppError(ErrorCode.VALIDATION, "技能文件头部格式无效")
        key, value = raw_line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if key in values or key not in _REQUIRED_HEADER_KEYS or not value:
            raise AppError(ErrorCode.VALIDATION, "技能文件头部字段无效")
        values[key] = value
    if set(values) != _REQUIRED_HEADER_KEYS:
        raise AppError(ErrorCode.VALIDATION, "技能文件头部字段不完整")
    if values["id"] != expected_skill_id:
        raise AppError(ErrorCode.VALIDATION, "技能文件 ID 与目录不一致")
    if values["kind"] != SKILL_KINDS[expected_skill_id]:
        raise AppError(ErrorCode.VALIDATION, "技能文件 kind 与平台任务类型不一致")
    if values["enabled"] not in {"true", "false"}:
        raise AppError(ErrorCode.VALIDATION, "技能文件 enabled 必须为 true 或 false")
    enabled = values["enabled"] == "true"
    if not enabled:
        raise AppError(ErrorCode.VALIDATION, "技能文件启用状态与平台能力状态不一致")
    if len(values["name"]) > 64 or len(values["summary"]) > 240 or len(values["version"]) > 32:
        raise AppError(ErrorCode.VALIDATION, "技能文件头部字段长度超限")
    return SkillMetadata(
        skill_id=expected_skill_id,
        name=values["name"],
        kind=values["kind"],
        version=values["version"],
        enabled=enabled,
        summary=values["summary"],
    )


def _split_document(content: str, *, skill_id: str) -> tuple[SkillMetadata, str]:
    """验证完整文件并分离元数据与工作流正文。"""
    assert_no_secret_leak(content)
    assert_no_takeover(content)
    marker = "\n---\n"
    end = content.find(marker, 4)
    if end < 0:
        raise AppError(ErrorCode.VALIDATION, "技能文件头部不完整")
    metadata = _parse_header(content[: end + len(marker)], expected_skill_id=skill_id)
    workflow = content[end + len(marker) :].strip()
    if not workflow.startswith("## 工作流"):
        raise AppError(ErrorCode.VALIDATION, "技能文件正文必须以“## 工作流”开始")
    if len(workflow) > 20000:
        raise AppError(ErrorCode.VALIDATION, "技能文件正文超过 20000 字符上限")
    return metadata, workflow


def read_skill_metadata(skill_id: str) -> SkillMetadata:
    """先验证文件存在，再仅读取头部生成技能 Hint。"""
    target = skill_path(skill_id)
    if not target.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能文件不存在")
    with target.open("r", encoding="utf-8") as handle:
        header = handle.read(HEADER_READ_LIMIT)
    return _parse_header(header, expected_skill_id=_validate_skill_id(skill_id))


def list_skill_metadata() -> list[SkillMetadata]:
    """列出已登记技能的轻量目录；不会读取任一技能的工作流正文。"""
    return [read_skill_metadata(skill_id) for skill_id in SKILL_IDS]


def read_skill_document(skill_id: str) -> SkillDocument:
    """读取单个完整技能文件，供管理预览或选中技能的按需工作流加载。"""
    target = skill_path(skill_id)
    if not target.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能文件不存在")
    content = target.read_text(encoding="utf-8")
    metadata, _workflow = _split_document(content, skill_id=_validate_skill_id(skill_id))
    return SkillDocument(
        metadata=metadata,
        content=content,
        revision=sha256(content.encode("utf-8")).hexdigest()[:16],
    )


def load_skill_workflow_file(skill_id: str) -> str:
    """选中技能后才读取完整正文，实现工作流的渐进式披露。"""
    document = read_skill_document(skill_id)
    return document.workflow


def _write_skill_document(target: Path, content: str) -> None:
    """以临时文件替换单个技能文件，避免半写入内容被 Agent 读取。"""
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as handle:
        handle.write(content)
        temp_path = Path(handle.name)
    try:
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _normalize_skill_document(skill_id: str, content: str) -> str:
    """规范化并校验完整技能文件，禁止保存或加载疑似凭据。"""
    normalized = content.replace("\r\n", "\n").strip() + "\n"
    _metadata, _workflow = _split_document(normalized, skill_id=_validate_skill_id(skill_id))
    return normalized


def update_skill_document(skill_id: str, content: str, expected_revision: str) -> SkillDocument:
    """以修订指纹保护并原子写入单个 SKILL.md，禁止跨技能覆盖。"""
    target = skill_path(skill_id)
    if not target.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能文件不存在")
    with _skill_mutation_lock(target):
        current = read_skill_document(skill_id)
        if expected_revision != current.revision:
            raise AppError(ErrorCode.CONCURRENCY, "技能文件已被其他修改覆盖，请重新预览后再保存")
        normalized = _normalize_skill_document(skill_id, content)
        _write_skill_document(target, normalized)
        return read_skill_document(skill_id)


def restore_skill_document(skill_id: str, content: str, expected_revision: str) -> SkillDocument:
    """仅当本次写入仍是最新修订时恢复旧文件，供审计失败补偿使用。"""
    target = skill_path(skill_id)
    if not target.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "技能文件不存在")
    with _skill_mutation_lock(target):
        current = read_skill_document(skill_id)
        if current.revision != expected_revision:
            raise AppError(ErrorCode.CONCURRENCY, "技能文件已被其他修改覆盖，无法自动恢复")
        normalized = _normalize_skill_document(skill_id, content)
        _write_skill_document(target, normalized)
        return read_skill_document(skill_id)
