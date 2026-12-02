"""Agent 用户附件的权限校验、预览元数据和模型上下文投影。"""

from __future__ import annotations

import base64
import mimetypes
import os
import stat
from pathlib import Path
from typing import Any
from uuid import uuid4

from shared.document_text import MAX_DOCUMENT_BYTES, DocumentTextError, extract_document_text
from sqlalchemy.orm import Session

from ..errors import AppError, ErrorCode
from ..models import Message, StoredFile
from .log import agent_trace

# 附件解析只在 Agent 短回合内执行，必须设置硬上限，避免大文件阻塞 API 进程。
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_TEXT_CHARS_PER_FILE = 12_000
MAX_CONTEXT_CHARS = 32_000
MAX_IMAGE_BYTES = 4 * 1024 * 1024
TEXT_SUFFIXES = {".md", ".txt", ".html", ".json", ".yaml", ".yml", ".csv", ".jsonl"}
# 懒加载附件：所有可读文本 staging 进会话工作区，由模型用 read 工具按需读取。
# 统一路径后，CSV/JSON/YAML 不再和 TXT/Markdown 走两套截断策略。
TEXT_LAZY_SUFFIXES = TEXT_SUFFIXES
DOCUMENT_LAZY_SUFFIXES = {".docx", ".pdf", ".xlsx", ".xlsm"}


def _file_id(item: object) -> str:
    """从历史字符串或当前对象引用中读取文件 ID。"""
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict) and isinstance(item.get("file_id"), str):
        return item["file_id"].strip()
    return ""


def _attachment_ids(attachments: object) -> list[str]:
    """校验消息附件引用格式，并按原始顺序去重。"""
    if attachments is None:
        return []
    if not isinstance(attachments, list):
        raise AppError(ErrorCode.VALIDATION, "attachments 格式不正确")
    result: list[str] = []
    for item in attachments:
        file_id = _file_id(item)
        if not file_id:
            raise AppError(ErrorCode.VALIDATION, "attachments 格式不正确")
        if file_id not in result:
            result.append(file_id)
    return result


def load_message_files(
    db: Session,
    attachments: object,
    *,
    owner_id: str | None = None,
) -> list[StoredFile]:
    """读取消息附件对应的文件实体，可按消息作者限制上传者。"""
    file_ids = _attachment_ids(attachments)
    if not file_ids:
        return []
    query = db.query(StoredFile).filter(StoredFile.id.in_(file_ids))
    if owner_id:
        query = query.filter(StoredFile.uploaded_by == owner_id)
    rows = query.all()
    by_id = {row.id: row for row in rows}
    return [by_id[file_id] for file_id in file_ids if file_id in by_id]


def normalize_attachment_refs(
    db: Session,
    attachments: object,
    *,
    owner_id: str,
) -> list[dict[str, Any]]:
    """校验当前用户上传的附件，并保存可供历史回放的安全元数据。"""
    file_ids = _attachment_ids(attachments)
    if not file_ids:
        return []
    rows = load_message_files(db, file_ids, owner_id=owner_id)
    if len(rows) != len(file_ids):
        raise AppError(ErrorCode.VALIDATION, "附件不存在或不属于当前用户")
    by_id = {row.id: row for row in rows}
    return [
        {
            "file_id": file_id,
            "filename": by_id[file_id].filename,
            "size": int(by_id[file_id].size_bytes),
            "content_type": by_id[file_id].content_type,
            "content_url": f"/api/files/{file_id}/content",
        }
        for file_id in file_ids
    ]


def normalize_history_attachments(
    db: Session,
    attachments: object,
    *,
    files_by_id: dict[str, StoredFile] | None = None,
) -> list[object]:
    """为历史消息补齐安全元数据；旧文件已被清理时保留原始引用。

    ``files_by_id`` 由调用方批量预取时传入，避免逐条消息查一次文件表（N+1）。
    """
    file_ids = _attachment_ids(attachments)
    if not file_ids:
        return []
    if files_by_id is None:
        files_by_id = {row.id: row for row in load_message_files(db, file_ids)}
    by_id = files_by_id
    result: list[object] = []
    for file_id in file_ids:
        stored = by_id.get(file_id)
        if stored is None:
            result.append(file_id)
            continue
        result.append(
            {
                "file_id": file_id,
                "filename": stored.filename,
                "size": int(stored.size_bytes),
                "content_type": stored.content_type,
                "content_url": f"/api/files/{file_id}/content",
            }
        )
    return result


def prefetch_history_files(db: Session, attachment_lists: list[object]) -> dict[str, StoredFile]:
    """一次查询取回多条消息引用的全部附件文件，供 ``normalize_history_attachments`` 复用。"""
    file_ids = sorted({file_id for item in attachment_lists for file_id in _attachment_ids(item)})
    if not file_ids:
        return {}
    return {row.id: row for row in db.query(StoredFile).filter(StoredFile.id.in_(file_ids)).all()}


def _workspace_attachment_path(file_id: str, filename: str) -> str:
    """会话工作区内附件文件名（file_id 前缀防重名，原始名便于模型识别）。"""
    name = Path(filename).name
    if not file_id or any(char in file_id for char in ("/", "\\")) or name in {"", ".", ".."}:
        raise ValueError("附件文件标识不合法")
    return f"{file_id}-{name}"


def stage_attachments(workspace_dir: str, files: list[StoredFile]) -> dict[str, str]:
    """在同源沙箱发布文本及 Office/PDF 派生正文，返回实际可读的相对路径。

    - ``workspace_dir`` = 会话实际沙箱根（未绑定 = legacy 自动目录；绑定 =
      工作区 scope——由调用方/``model_content_for_message`` 解析，保证附件
      相对路径 ``attachments/{file_id}-{name}`` 位于 read/bash 同一根下）；
    - 复制到新 inode，Office/PDF 只发布解析后的 .txt，不修改上传原件；
    - 临时文件经同目录原子发布，避免并发 staging 覆盖已有的工作区文件；
    - 以目录句柄和 O_NOFOLLOW 拒绝 attachments 符号链接，禁止写到沙箱外；
    - 目标已存在时幂等保留，不覆盖模型可能已改写的文件。
    """
    if not files:
        return {}
    paths: dict[str, str] = {}
    root_fd = attach_fd = None
    try:
        os.makedirs(workspace_dir, exist_ok=True)
        root_fd = os.open(workspace_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.mkdir("attachments", mode=0o700, dir_fd=root_fd)
        except FileExistsError:
            pass
        attach_fd = os.open("attachments", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
        for stored in files:
            suffix = Path(stored.filename).suffix.lower()
            if suffix not in TEXT_LAZY_SUFFIXES | DOCUMENT_LAZY_SUFFIXES:
                continue
            source = Path(stored.storage_path)
            temporary = f".{uuid4().hex}.staging"
            try:
                target = _workspace_attachment_path(stored.id, stored.filename)
                if suffix in DOCUMENT_LAZY_SUFFIXES:
                    target += ".txt"
                try:
                    existing = os.stat(target, dir_fd=attach_fd, follow_symlinks=False)
                except FileNotFoundError:
                    existing = None
                if existing is not None:
                    if stat.S_ISREG(existing.st_mode):
                        paths[stored.id] = f"attachments/{target}"
                    continue
                raw = _read_document_bytes(source)
                text = extract_document_text(
                    raw, filename=stored.filename, kind=getattr(stored, "kind", None),
                )
                content = text.encode("utf-8") if suffix in DOCUMENT_LAZY_SUFFIXES else raw
                descriptor = os.open(
                    temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600, dir_fd=attach_fd,
                )
                with os.fdopen(descriptor, "wb") as target_handle:
                    target_handle.write(content)
                try:
                    # 同目录链接只发布已完成的新副本，目标竞争存在时绝不覆盖。
                    os.link(
                        temporary, target, src_dir_fd=attach_fd, dst_dir_fd=attach_fd,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    if not stat.S_ISREG(os.stat(target, dir_fd=attach_fd, follow_symlinks=False).st_mode):
                        continue
                paths[stored.id] = f"attachments/{target}"
            except (OSError, ValueError) as exc:
                agent_trace(f"附件正文发布失败 type={type(exc).__name__} suffix={suffix}")
            finally:
                try:
                    os.unlink(temporary, dir_fd=attach_fd)
                except OSError as exc:
                    if not isinstance(exc, FileNotFoundError):
                        agent_trace(f"附件临时正文清理失败 type={type(exc).__name__}")
    except OSError as exc:
        agent_trace(f"附件目录不可写 type={type(exc).__name__}")
    finally:
        if attach_fd is not None:
            os.close(attach_fd)
        if root_fd is not None:
            os.close(root_fd)
    return paths


def _read_document_bytes(path: Path) -> bytes:
    """解析前限制输入字节，超限交给共享解析器生成安全错误。"""
    with path.open("rb") as handle:
        return handle.read(MAX_DOCUMENT_BYTES + 1)


def _read_limited(path: Path) -> bytes:
    """读取有限字节数，避免把上传文件完整复制到 Agent 进程内存。"""
    with path.open("rb") as handle:
        return handle.read(MAX_TEXT_BYTES + 1)


def _truncate(text: str, limit: int = MAX_TEXT_CHARS_PER_FILE) -> str:
    """清理并截断单个附件正文，给模型保留明确的截断标记。"""
    value = text.replace("\x00", "").strip()
    if len(value) <= limit:
        return value
    return value[:limit] + "\n…[附件正文已截断]"


def _extract_docx(path: Path) -> str:
    """保留历史内部入口，实际解析与后台来源共用安全实现。"""
    return extract_document_text(_read_document_bytes(path), filename="attachment.docx")


def _extract_xlsx(path: Path) -> str:
    """通过原始格式解析字节流，UUID 存储名不会影响 XLSX 类型识别。"""
    return extract_document_text(_read_document_bytes(path), filename="attachment.xlsx")


def _extract_pdf(path: Path) -> str:
    """仅解析文字层，不把扫描件或损坏 PDF 伪装成可读需求。"""
    return extract_document_text(_read_document_bytes(path), filename="attachment.pdf")


def _extract_document(stored: StoredFile) -> str:
    """按原始文件名共用解析器，错误只返回受控提示。"""
    path = Path(stored.storage_path)
    if not path.is_file():
        return "（文件内容暂不可读取，请通过前端预览或下载查看。）"
    suffix = Path(stored.filename).suffix.lower()
    try:
        if suffix in TEXT_SUFFIXES | DOCUMENT_LAZY_SUFFIXES:
            return extract_document_text(
                _read_document_bytes(path), filename=stored.filename,
                kind=getattr(stored, "kind", None),
            )
    except DocumentTextError as exc:
        agent_trace(f"附件正文解析失败 type={type(exc).__name__} suffix={suffix}")
        return f"（{exc}。请重新上传可读文档或改用文本。）"
    except Exception as exc:
        # 降级文案对用户友好，但服务端必须留痕才能定位具体格式的解析缺陷。
        agent_trace(f"附件正文解析失败 type={type(exc).__name__} suffix={suffix}")
        return "（该附件正文解析失败，请通过前端预览或下载查看。）"
    if suffix in {".doc", ".xls"}:
        return "（旧版 Office 格式暂不支持服务端正文提取，请通过前端打开或下载查看。）"
    if suffix in {".wav", ".mp3"}:
        return "（音频附件已上传；如需转写，请使用音频处理能力。）"
    return "（该附件为二进制文件，模型仅收到文件名和类型信息。）"


def _content_type(stored: StoredFile) -> str:
    """读取可信的内容类型，缺失时按扩展名推断。"""
    return stored.content_type or mimetypes.guess_type(stored.filename)[0] or "application/octet-stream"


def _image_part(stored: StoredFile) -> dict[str, Any] | None:
    """将小型图片转换成内部图片内容块，交由适配器转换为两类协议格式。"""
    path = Path(stored.storage_path)
    if not path.is_file() or int(stored.size_bytes) > MAX_IMAGE_BYTES:
        return None
    try:
        content = _read_limited(path)
        if len(content) > MAX_IMAGE_BYTES:
            return None
        encoded = base64.b64encode(content).decode("ascii")
    except OSError:
        return None
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{_content_type(stored)};base64,{encoded}"},
    }


def build_model_content(
    prompt: str,
    files: list[StoredFile],
    *,
    workspace_dir: str | None = None,
) -> str | list[dict[str, Any]]:
    """把用户正文、可解析文档和图片合成一次模型请求内容。

    文本和 Office/PDF 正文在 ``workspace_dir`` 可用时改为「路径清单」：模型用 read
    工具按需读取（懒加载省 token）；未提供工作区（历史/离线上下文）时回退
    有限内联并标注截断。图片仍以内部图片块附加，文档解析不进行 OCR。
    """
    text = prompt.strip() or "请阅读并处理以下附件。"
    if not files:
        return text

    staged = stage_attachments(workspace_dir, files) if workspace_dir else {}
    sections: list[str] = []
    image_parts: list[dict[str, Any]] = []
    for stored in files:
        label = f"{stored.filename} · {_content_type(stored)} · {int(stored.size_bytes)} bytes"
        suffix = Path(stored.filename).suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif"} or _content_type(stored).startswith("image/"):
            image_part = _image_part(stored)
            if image_part:
                image_parts.append(image_part)
                sections.append(f"- {label}（图片已附加，请结合图片内容回答）")
            else:
                sections.append(f"- {label}（图片过大或读取失败，本轮未传给模型）")
            continue
        if stored.id in staged:
            rel = staged[stored.id]
            description = "已提取的文档文字正文" if suffix in DOCUMENT_LAZY_SUFFIXES else "文本附件"
            sections.append(
                f"### {label}\n"
                f"（{description}已放入会话工作区，相对路径 {rel}。"
                f"请用 read 工具读取该文件内容后再回答；长内容请用 offset/limit 分段读取。）"
            )
            continue
        body = _truncate(_extract_document(stored))
        sections.append(f"### {label}\n{body or '（未提取到可读正文。）'}")

    attachment_text = "【用户附件】\n" + "\n\n".join(sections)
    if len(attachment_text) > MAX_CONTEXT_CHARS:
        attachment_text = attachment_text[:MAX_CONTEXT_CHARS] + "\n…[附件上下文已截断]"
    combined = f"{text}\n\n{attachment_text}"
    if not image_parts:
        return combined
    return [{"type": "text", "text": combined}, *image_parts]


def _resolve_content_workspace(db: Session, session_id: str) -> str | None:
    """附件装配用沙箱根（与 _run_turn 注入同源解析；失败返回 None → 内联注入）。

    - 未绑定 → legacy 自动目录（原行为）；
    - 绑定 → 经带行态校验的 ``resolve_session_sandbox_db`` 解析到工作区 scope；
    - 行态失效/目录不可得 → None（build_model_content 回退内联正文，不 staging
      到与 read 根错位的 legacy 目录——BLK-1/BLK-2 修复）。
    """
    from ..models import Session as AgentSession
    from ..workspace_service import resolve_session_sandbox_db

    session_row = (
        db.query(AgentSession)
        .filter(AgentSession.id == session_id)
        .first()
    )
    if session_row is None:
        return None
    try:
        return resolve_session_sandbox_db(
            db,
            session_row.id,
            session_row.workspace_id,
            session_row.scope_path,
        )
    except AppError:
        return None


def model_content_for_message(
    db: Session,
    row: Message,
    *,
    sandbox_dir: str | None = None,
) -> str | list[dict[str, Any]]:
    """读取一条 user 消息的附件，并生成只供模型使用的上下文内容。

    同时把文本或文档派生正文 staging 进会话沙箱根（幂等），使 read 工具可读。
    ``sandbox_dir`` 由回合装配方传入（与工具注入根同源）；为 None 时（历史/
    离线装配）自行按会话绑定解析，解析失败回退内联注入。
    """
    files = load_message_files(db, row.attachments or [], owner_id=row.author_id)
    workspace_dir: str | None = None
    if files:
        workspace_dir = sandbox_dir or _resolve_content_workspace(db, row.session_id)
    return build_model_content(row.content, files, workspace_dir=workspace_dir)
