"""知识库与黄金 QA 工作台路由（API V1.3 §3.9）。

- ``/api/kb``：知识库 CRUD、文档上传/列表/删除、切块预览、检索 Playground；
- ``/api/kb/{id}/gold-qa``：黄金 QA 上传（JSONL/CSV/JSON）与列表。

写操作均落 AuditLog；检索经 ``shared.kb`` 完成（LightRAG 优先，本地关键词兜底）。
"""

import asyncio
import csv
import io
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi import Request as FastApiRequest
from shared.document_text import TEXT_FORMATS, DocumentTextError, extract_document_text
from shared.kb import (
    MAX_GRAPH_LIMIT,
    KbRetrievalError,
    chunk_text,
    compute_metrics,
    delete_documents,
    document_statuses,
    fetch_graph,
    index_document,
    retrieve_with_source,
)
from sqlalchemy import func
from sqlalchemy.orm import Session, defer

from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..external_chat import ask_external_chat
from ..llm_client import call_agent_model, sync_model_slot
from ..models import (
    AuditLog,
    GoldQa,
    GoldQaItem,
    KbDocument,
    KnowledgeBase,
    User,
    uuid_str,
)
from ..permissions import ROLE_OWNER, role_of
from ..profile_access import require_profile_usable
from ..role_guard import require_role_or_audit
from ..schemas import (
    GoldQaDraftOut,
    GoldQaGenerateIn,
    GoldQaGenerateOut,
    GoldQaOut,
    KbChunkOut,
    KbCreate,
    KbDocOut,
    KbGraphOut,
    KbOut,
    KbQueryEvaluationOut,
    KbQueryIn,
    KbQueryItemOut,
    KbQueryOut,
    KbUpdate,
)
from ..upload_guard import read_upload_limited, upload_slot
from ._common import client_ip
from .profiles import _profile_connection

logger = logging.getLogger("ai-eval.api.kb")

router = APIRouter(prefix="/api/kb", tags=["kb"])

MAX_DOC_BYTES = 20 * 1024 * 1024
MAX_GOLD_QA_ROWS = 10_000
GOLD_QA_COLUMNS = {"question", "reference", "expected_doc_ids"}


def _get_kb_or_404(db: Session, kb_id: str, *, lock: bool = False) -> KnowledgeBase:
    """读取知识库或抛出 NOT_FOUND；``lock`` 时同时串行化同库写入。"""
    query = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id)
    if lock:
        # 与并发上传/覆盖共用知识库行锁，避免同名 QA 重复建集或版本覆盖交错。
        query = query.populate_existing().with_for_update()
    kb = query.first()
    if not kb:
        raise AppError(ErrorCode.NOT_FOUND, "知识库不存在")
    return kb


def _get_doc_or_404(
    db: Session, kb_id: str, doc_id: str, *, include_text: bool = True, lock: bool = False
) -> KbDocument:
    """读取属于指定知识库的文档或抛出 NOT_FOUND。

    删除路径不需要正文。``include_text=False`` 时推迟加载 text，避免为删一行把最多 20MB 正文读进内存。
    ``lock=True`` 时行锁文档，与上传索引完成后的状态回写串行化。
    """
    query = db.query(KbDocument).filter(KbDocument.kb_id == kb_id, KbDocument.id == doc_id)
    if not include_text:
        query = query.options(defer(KbDocument.text))
    if lock:
        query = query.populate_existing().with_for_update()
    doc = query.first()
    if not doc:
        raise AppError(ErrorCode.NOT_FOUND, "文档不存在")
    return doc


def _owner_name(db: Session, created_by: str | None) -> str:
    """解析创建人显示名；成员已删除或未记录时返回空串。"""
    if not created_by:
        return ""
    return _owner_map(db, {created_by}).get(created_by, "")


def _owner_map(db: Session, user_ids: set[str]) -> dict[str, str]:
    """批量解析创建人显示名，供列表接口一次取齐。"""
    if not user_ids:
        return {}
    rows = (
        db.query(User.id, User.display_name, User.username)
        .filter(User.id.in_(user_ids))
        .all()
    )
    return {row.id: (row.display_name or row.username or "") for row in rows}


def _format_size(size: int) -> str:
    """把字节数格式化为展示串（对齐前端 mock 的 "2.4 MB" 风格）。"""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def _kb_out(
    db: Session,
    kb: KnowledgeBase,
    *,
    doc_count: int | None = None,
    owner: str | None = None,
    stats_ready: bool = False,
) -> KbOut:
    """构造知识库响应：doc_count 实时统计，external_chat 返回 null。

    ``stats_ready=True`` 表示调用方已批量算好文档数和创建人，此处不再逐库查询。
    """
    if not stats_ready:
        doc_count = None
        if kb.kind == "lightrag":
            doc_count = db.query(KbDocument).filter(KbDocument.kb_id == kb.id).count()
        owner = _owner_name(db, kb.created_by)
    elif owner is None:
        owner = _owner_name(db, kb.created_by)
    return KbOut(
        id=kb.id,
        name=kb.name,
        kind=kb.kind,
        doc_count=doc_count,
        is_core=kb.is_core,
        owner=owner,
        profile_id=kb.profile_id,
        capabilities={"projection": False, "rerank_compare": False},
        created_at=kb.created_at,
    )


def _gold_qa_out(db: Session, qa: GoldQa, owner: str | None = None) -> GoldQaOut:
    """构造黄金 QA 响应。传入 owner 时不再单条查用户。"""
    return GoldQaOut(
        id=qa.id,
        kb_id=qa.kb_id,
        name=qa.name,
        version=qa.version,
        row_count=qa.row_count,
        owner=owner if owner is not None else _owner_name(db, qa.created_by),
        created_at=qa.created_at,
    )


def _set_core_exclusive(db: Session, kb_id: str) -> None:
    """把目标知识库置为核心库，同时清除其它知识库的核心标记。"""
    db.query(KnowledgeBase).filter(KnowledgeBase.is_core.is_(True)).update(
        {KnowledgeBase.is_core: False}
    )


# ─── 知识库 CRUD ────────────────────────────────────────────────────────


@router.get("")
def list_kb(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """按创建时间返回全部知识库。文档数与创建人各查一次，不随库数量线性增长。"""
    rows = db.query(KnowledgeBase).order_by(KnowledgeBase.created_at.asc()).all()
    lightrag_ids = [row.id for row in rows if row.kind == "lightrag"]
    counts: dict[str, int] = {}
    if lightrag_ids:
        counts = dict(
            db.query(KbDocument.kb_id, func.count(KbDocument.id))
            .filter(KbDocument.kb_id.in_(lightrag_ids))
            .group_by(KbDocument.kb_id)
            .all()
        )
    owners = _owner_map(db, {row.created_by for row in rows if row.created_by})
    items = [
        _kb_out(
            db,
            row,
            doc_count=counts.get(row.id, 0) if row.kind == "lightrag" else None,
            owner=owners.get(row.created_by or "", ""),
            stats_ready=True,
        )
        for row in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("", response_model=KbOut, status_code=201)
def create_kb(
    body: KbCreate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:create")),
):
    """创建知识库；kind 仅允许 lightrag / external_chat。"""
    if body.kind not in {"lightrag", "external_chat"}:
        raise AppError(ErrorCode.VALIDATION, "不支持的 knowledge base 类型")
    kb = KnowledgeBase(
        name=body.name.strip(),
        kind=body.kind,
        profile_id=body.profile_id,
        created_by=user.id,
    )
    db.add(kb)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="kb_create",
            target_type="knowledge_base",
            target_id=kb.id,
            detail={"name": kb.name, "kind": kb.kind, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(kb)
    return _kb_out(db, kb)


@router.get("/{kb_id}", response_model=KbOut)
def get_kb(
    kb_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """返回单个知识库。"""
    return _kb_out(db, _get_kb_or_404(db, kb_id))


@router.put("/{kb_id}", response_model=KbOut)
def update_kb(
    kb_id: str,
    body: KbUpdate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:update")),
):
    """更新知识库；is_core=true 时清除其它知识库的核心标记。"""
    kb = _get_kb_or_404(db, kb_id)
    values = body.model_dump(exclude_unset=True)
    if values.get("is_core"):
        _set_core_exclusive(db, kb.id)
    for field, value in values.items():
        if value is not None:
            setattr(kb, field, value)
    db.add(
        AuditLog(
            user_id=user.id,
            action="kb_update",
            target_type="knowledge_base",
            target_id=kb.id,
            detail={
                "name": kb.name,
                "fields": sorted(body.model_fields_set),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(kb)
    return _kb_out(db, kb)


@router.delete("/{kb_id}")
def delete_kb(
    kb_id: str,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:delete")),
):
    """删除知识库及其文档（含磁盘文件、LightRAG 索引）与黄金 QA。"""
    # 先锁知识库，再取文档快照并执行引擎/文件/数据库清理：与上传写入共用同一行锁，
    # 避免上传在快照之后插入文档，造成引擎未删、数据库行却被级联删除的孤儿索引。
    kb = _get_kb_or_404(db, kb_id, lock=True)
    # 删除只需要标识、状态和磁盘路径，不读正文。
    docs = (
        db.query(KbDocument.id, KbDocument.status, KbDocument.storage_path)
        .filter(KbDocument.kb_id == kb.id)
        .all()
    )

    # 先清引擎索引：已建索引的文档删除失败即中止，避免留下无法再定位的脏召回。
    indexed = [doc.id for doc in docs if doc.status == "indexed"]
    others = [doc.id for doc in docs if doc.status != "indexed"]
    if not delete_documents(kb.id, indexed):
        raise AppError(ErrorCode.UPSTREAM, "LightRAG 索引删除失败，请稍后重试")
    # 建索引未完成/失败的文档在引擎里可能从未落库：删除失败不应阻断清理，
    # 否则引擎不可用时用户连空知识库都删不掉。
    if others and not delete_documents(kb.id, others):
        logger.warning(
            "知识库删除时未完成索引的文档未在引擎中清理 kb_id=%s 条数=%d", kb.id, len(others)
        )

    for doc in docs:
        if doc.storage_path:
            Path(doc.storage_path).unlink(missing_ok=True)
    # 知识库行锁自开头持有至 commit：与上传/参考问答共用“先锁知识库再删子表”的锁序。
    db.query(KbDocument).filter(KbDocument.kb_id == kb.id).delete()

    qa_ids = [qa.id for qa in db.query(GoldQa).filter(GoldQa.kb_id == kb.id).all()]
    if qa_ids:
        db.query(GoldQaItem).filter(GoldQaItem.gold_qa_id.in_(qa_ids)).delete()
    db.query(GoldQa).filter(GoldQa.kb_id == kb.id).delete()

    db.add(
        AuditLog(
            user_id=user.id,
            action="kb_delete",
            target_type="knowledge_base",
            target_id=kb.id,
            detail={"name": kb.name, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.delete(kb)
    db.commit()


# ─── 文档：上传 / 列表 / 切块预览 / 删除 ────────────────────────────────


@router.post("/{kb_id}/documents", response_model=KbDocOut, status_code=201)
async def upload_doc(
    kb_id: str,
    request: FastApiRequest,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:doc_upload")),
):
    """保留原件并安全提取正文，受理索引不等于索引完成，失败明确返回。"""
    kb = _get_kb_or_404(db, kb_id)
    if kb.kind != "lightrag":
        raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库不支持本地文档上传")
    filename = Path(file.filename or "").name
    if not filename:
        raise AppError(ErrorCode.VALIDATION, "文件名不能为空")
    doc_id = uuid_str()
    storage_dir = Path(settings.data_dir) / "kb" / kb_id
    storage_path = storage_dir / doc_id
    # 读取、落盘与正文提取全程持有上传闸门，避免多个 20MB 文档同时展开占用内存；
    # 送入 LightRAG 异步索引前释放闸门，不阻塞其它上传。
    with upload_slot():
        content = await read_upload_limited(file, MAX_DOC_BYTES, "单文件不能超过 20MiB")
        if not content:
            raise AppError(ErrorCode.VALIDATION, "文件不能为空")
        size_bytes = len(content)
        # 20MB 上限的落盘与解码都在线程池执行：同步 IO/CPU 留在事件循环里会阻塞
        # 同进程的所有 WS 与 REST 请求（上传高峰表现为整站卡顿）。
        await asyncio.to_thread(storage_dir.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(storage_path.write_bytes, content)
        failure_reason = None
        try:
            text = await asyncio.to_thread(_extract_kb_text, content, filename)
        except DocumentTextError as exc:
            text = ""
            # 共享解析器的公开错误只含固定安全说明，不回显解析器原始异常。
            failure_reason = str(exc)
    # 原件已落盘、正文已提取，释放原始字节引用，避免写库期间继续占用 20MB 内存。
    del content
    # 解析可能耗时较长（期间让出事件循环）：入库前重新锁定知识库并复核，避免并发删除
    # 知识库后仍插入孤儿文档行（外键失败/引擎残留）。
    try:
        kb = _get_kb_or_404(db, kb_id, lock=True)
        if kb.kind != "lightrag":
            raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库不支持本地文档上传")
    except Exception:
        storage_path.unlink(missing_ok=True)
        raise
    # 先记 indexing：真实索引由 LightRAG 适配服务异步完成，状态回读后再收敛。
    # 没有可用正文（二进制或解码失败）时直接 failed，不做乐观标记。
    doc_status = "indexing" if text else "failed"
    doc = KbDocument(
        id=doc_id,
        kb_id=kb_id,
        filename=filename,
        size=size_bytes,
        mime=file.content_type or "",
        text=text,
        status=doc_status,
        storage_path=str(storage_path),
        created_by=user.id,
    )
    db.add(doc)
    db.add(
        AuditLog(
            user_id=user.id,
            action="kb_doc_upload",
            target_type="kb_document",
            target_id=doc.id,
            detail={"filename": filename, "kb_id": kb_id, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    try:
        # flush 生成 created_at 等默认值；响应改用局部变量，避免 commit 后回表
        # 把整段正文（最大 20MB）重新拉回内存。
        db.flush()
        created_at = doc.created_at
        db.commit()
    except Exception:
        db.rollback()
        storage_path.unlink(missing_ok=True)
        raise

    if text:
        # 建索引是长耗时操作（LightRAG 需多次 LLM 抽取），必须离开事件循环执行；
        # 适配服务只受理入队，故此处等待时间与文档体积无关。索引期间正文仍驻留内存，
        # 返回后立即释放本地引用，写库与响应阶段不再持有整段正文。
        result = await asyncio.to_thread(index_document, kb_id, doc_id, filename, text)
        del text
        doc_status = result["status"]
        if doc_status == "failed":
            failure_reason = "LightRAG 未配置、不可用或拒绝受理，请检查服务后重新上传"
        try:
            # 只更新状态列：对象级赋值/refresh 会让该行整体重新加载。
            # synchronize_session=False 避免 update 反向同步会话对象时回表。
            # 若索引期间文档/知识库已被删除，rowcount 为 0：补偿清理刚写入引擎的
            # 索引与文件，避免产生孤儿召回。
            updated = db.query(KbDocument).filter(
                KbDocument.id == doc_id, KbDocument.kb_id == kb_id
            ).update({"status": doc_status}, synchronize_session=False)
            db.commit()
            if updated == 0:
                try:
                    await asyncio.to_thread(delete_documents, kb_id, [doc_id])
                except Exception:
                    logger.warning("补偿删除孤儿索引失败 kb_id=%s doc_id=%s", kb_id, doc_id)
                storage_path.unlink(missing_ok=True)
                raise AppError(ErrorCode.NOT_FOUND, "知识库或文档已被删除")
        except AppError:
            raise
        except Exception:
            db.rollback()
            logger.warning("文档索引状态回写失败 doc_id=%s", doc_id)
    return KbDocOut(
        doc_id=doc_id,
        filename=filename,
        status=doc_status,
        size=_format_size(size_bytes),
        created_at=created_at,
        failure_reason=failure_reason,
    )


def _extract_kb_text(content: bytes, filename: str) -> str:
    """复用共享 Office/PDF 安全提取，文本兼容 GBK，但不接受二进制乱码。"""
    if Path(filename).suffix.lower().lstrip(".") in TEXT_FORMATS:
        text = _decode_text(content)
        if not text:
            raise DocumentTextError("文本编码无效或没有可读正文，请使用 UTF-8 文本重新上传")
        content = text.encode("utf-8")
    return extract_document_text(content, filename=filename)


def _decode_text(content: bytes) -> str:
    """兼容 UTF-8/BOM/GBK；控制字节和解码失败不当作有效文本。"""
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = content.decode(encoding)
            if any(ord(char) < 32 and char not in "\t\r\n" for char in text):
                return ""
            return text
        except (UnicodeDecodeError, LookupError):
            continue
    return ""


# 状态回读的短 TTL 缓存：前端在建索引期间每 5 秒轮询，多标签页/多用户同时
# 打开同一库时会重复打引擎。缓存值 None 表示「引擎未收录」，同样避免重复查询。
_STATUS_CACHE_TTL_S = 3.0
_status_cache: dict[str, tuple[float, str | None]] = {}


def _cached_statuses(doc_ids: list[str]) -> dict[str, str]:
    """带短 TTL 的批量状态回读；过期项顺带清理，避免长期运行无限增长。"""
    now = time.monotonic()
    for doc_id in [key for key, (ts, _) in _status_cache.items() if now - ts > _STATUS_CACHE_TTL_S]:
        _status_cache.pop(doc_id, None)
    missing = [doc_id for doc_id in doc_ids if doc_id not in _status_cache]
    if missing:
        live = document_statuses(missing)
        stamp = time.monotonic()
        for doc_id in missing:
            _status_cache[doc_id] = (stamp, live.get(doc_id))
    return {
        doc_id: status
        for doc_id in doc_ids
        if (status := _status_cache.get(doc_id, (0.0, None))[1]) is not None
    }


def _refresh_doc_statuses(db: Session, rows: list) -> dict[str, str]:
    """回读仍在建索引或近期失败的文档状态，返回需要落库的新状态（不在此处提交）。

    由调用方先用返回结果构造响应、再统一 UPDATE：``commit`` 会让会话对象过期，
    逐行回表会把正文列（最大 20MB）重新拉进内存。引擎不可用或回读失败时返回
    空集合，保留数据库原值，避免把「查不到」误写成 failed。
    """
    # 适配层在重启观察窗内可能把仍在恢复的文档误报 failed；对 24 小时内失败
    # 的文档继续回读一次引擎终态，允许 processed 覆盖误报的 failed。历史失败
    # 文档不回读，避免列表接口长期重复打引擎。
    cutoff = datetime.now(UTC) - timedelta(hours=24)

    def _recent(value: object) -> bool:
        if not isinstance(value, datetime):
            return False
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value >= cutoff

    pending = [
        doc.id
        for doc in rows
        if doc.status == "indexing" or (doc.status == "failed" and _recent(doc.created_at))
    ]
    if not pending:
        return {}
    current = {doc.id: doc.status for doc in rows}
    live = _cached_statuses(pending)
    return {
        doc_id: status
        for doc_id, status in live.items()
        if status and current.get(doc_id) not in (None, status)
    }


@router.get("/{kb_id}/documents")
def list_docs(
    kb_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """返回知识库文档元信息（不含正文与切块）。

    只查元信息列：``KbDocument.text`` 单篇上限 20MB，列表接口若整行加载，
    一个知识库几十篇文档就会把数百 MB 正文读进内存。
    """
    _get_kb_or_404(db, kb_id)
    rows = (
        db.query(
            KbDocument.id,
            KbDocument.filename,
            KbDocument.status,
            KbDocument.size,
            KbDocument.created_at,
        )
        .filter(KbDocument.kb_id == kb_id)
        .order_by(KbDocument.created_at.asc())
        .all()
    )
    updates = _refresh_doc_statuses(db, rows)
    # 先按新状态构造响应，再做 UPDATE：commit 后对象过期，任何属性访问都会回表。
    items = [
        KbDocOut(
            doc_id=doc.id,
            filename=doc.filename,
            status=updates.get(doc.id, doc.status),
            size=_format_size(doc.size),
            created_at=doc.created_at,
        )
        for doc in rows
    ]
    if updates:
        try:
            for doc_id, status in updates.items():
                db.query(KbDocument).filter(KbDocument.id == doc_id).update(
                    {"status": status}, synchronize_session=False
                )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("文档索引状态同步失败（保留原状态） 条数=%d", len(updates))
    return {"items": items, "total": len(items)}


@router.get("/{kb_id}/documents/{doc_id}/chunks")
def get_doc_chunks(
    kb_id: str,
    doc_id: str,
    chunk_size: int = Query(default=512, ge=64, le=24_000),
    overlap: int = Query(default=64, ge=0, le=24_000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按请求切块参数返回服务端生成的切块预览。"""
    doc = _get_doc_or_404(db, kb_id, doc_id)
    chunks = chunk_text(doc.text, chunk_size=chunk_size, overlap=overlap, doc_id=doc.id)
    return {
        "items": [KbChunkOut(**chunk) for chunk in chunks],
        "total": len(chunks),
    }


@router.delete("/{kb_id}/documents/{doc_id}")
def delete_doc(
    kb_id: str,
    doc_id: str,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:doc_delete")),
):
    """删除文档记录、磁盘文件与 LightRAG 索引。

    先删引擎再删库内记录：引擎删除失败时抛错中止，避免留下「库里已删、
    向量库里仍在」的脏召回。引擎未配置或空库场景由适配服务按幂等处理。
    与上传保持「先锁知识库、再锁文档」的锁序；索引中的文档若在删除后才完成，
    由上传侧按 rowcount=0 补偿清理引擎索引。
    """
    _get_kb_or_404(db, kb_id, lock=True)
    doc = _get_doc_or_404(db, kb_id, doc_id, include_text=False, lock=True)
    if not delete_documents(kb_id, [doc.id]):
        if doc.status == "indexed":
            raise AppError(ErrorCode.UPSTREAM, "LightRAG 索引删除失败，请稍后重试")
        # 从未建成索引的文档在引擎里可能没有记录：引擎不可用不该把用户锁死。
        logger.warning(
            "删除未完成索引的文档时引擎不可用，按无残留处理 doc_id=%s status=%s",
            doc.id,
            doc.status,
        )
    if doc.storage_path:
        Path(doc.storage_path).unlink(missing_ok=True)
    db.add(
        AuditLog(
            user_id=user.id,
            action="kb_doc_delete",
            target_type="kb_document",
            target_id=doc.id,
            detail={"filename": doc.filename, "kb_id": kb_id, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.delete(doc)
    db.commit()


# ─── 检索 Playground ────────────────────────────────────────────────────


def _query_external_chat(db: Session, kb: KnowledgeBase, user: User, query: str, k: int) -> tuple[str, list[dict]]:
    """按绑定协议档问一次外部 RAG。不回退到本地文档检索。"""
    if not kb.profile_id:
        raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库尚未绑定协议档")
    profile = require_profile_usable(db, kb.profile_id, user.id)
    if profile.protocol != "openai_chat":
        raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库只支持 OpenAI Chat 协议档")
    base_url, model, api_key = _profile_connection(profile, allow_global_alias=False)
    if not base_url or not model or not api_key:
        raise AppError(ErrorCode.VALIDATION, "绑定的协议档缺少地址、模型或密钥")
    # 外部试问与其它同步模型接口共用进程内并发名额，避免慢响应占满请求线程池。
    with sync_model_slot():
        return ask_external_chat(base_url, model, api_key, query, limit=k)


@router.post("/{kb_id}/query", response_model=KbQueryOut)
def query_kb(
    kb_id: str,
    body: KbQueryIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """执行一次 Top-K 检索并计算指标。

    指标按「question 匹配的黄金 QA 行」计算：先精确后包含匹配该库下的
    黄金 QA 行，取期望文档与参考答案计算 hit_rate/mrr/recall/contain。
    外部 Chat 库改为调用绑定协议档，答案本身也参与 contain。
    """
    kb = _get_kb_or_404(db, kb_id)
    answer = ""
    if kb.kind == "external_chat":
        answer, items = _query_external_chat(db, kb, user, body.query, body.k)
        engine = "external_chat"
    elif kb.kind != "lightrag":
        raise AppError(ErrorCode.VALIDATION, "不支持的知识库类型")
    else:
        try:
            items, engine = retrieve_with_source(db, kb_id, body.query, mode=body.mode, k=body.k)
        except KbRetrievalError as exc:
            raise AppError(ErrorCode.UPSTREAM, str(exc)) from exc

    evaluation = _query_evaluation(db, kb_id, body.query)
    expected, reference = evaluation.expected_doc_ids, evaluation.reference or ""
    expected_set = set(expected)
    metrics = compute_metrics(items, expected, reference)
    if answer and reference and reference in answer:
        metrics = {**metrics, "contain": 1.0}
    if not expected:
        metrics.update(dict.fromkeys(("hit_rate", "mrr", "recall")))
    if not reference:
        metrics["contain"] = None
    reranked = [item["chunk_id"] for item in items]
    out_items = [
        KbQueryItemOut(
            chunk_id=item["chunk_id"],
            doc_id=item.get("doc_id") or None,
            # 外部上下文可没有文档来源，空名称仍是可读结果，不能把 None 交给字符串契约。
            doc_name=item.get("doc_name") or item.get("doc_id") or "",
            similarity=item.get("similarity"),
            text=item.get("text", ""),
            hit=bool(expected_set) and item.get("doc_id") in expected_set,
        )
        for item in items
    ]
    return KbQueryOut(
        query=body.query,
        mode=body.mode,
        items=out_items,
        reranked_ids=reranked,
        answer=answer or None,
        metrics=metrics,
        engine=engine,
        degraded=engine == "local",
        evaluation=evaluation,
    )


@router.get("/{kb_id}/graph", response_model=KbGraphOut)
def get_kb_graph(
    kb_id: str,
    limit: int = Query(default=200, ge=1, le=MAX_GRAPH_LIMIT),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """返回当前知识库的实体关系子图（只读，按文档来源前缀过滤）。

    图谱是引擎独有的产物，引擎不可用时返回 UPSTREAM 而不是空图：空图会被
    用户理解成「库里没有实体」，属于误导。外部 Chat 库没有本地图谱，直接拒绝。

    例外：平台侧确认该库**一条文档都没有**时，空图是事实而非误导，直接返回空图。
    否则新建的空库会因为引擎侧无命名空间而报「图谱读取失败」，把空库误报成故障。
    """
    kb = _get_kb_or_404(db, kb_id)
    if kb.kind != "lightrag":
        raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库不提供知识图谱")
    has_document = db.query(KbDocument.id).filter(KbDocument.kb_id == kb.id).first() is not None
    if not has_document:
        return KbGraphOut(kb_id=kb.id, nodes=[], edges=[], truncated=False, engine="lightrag")
    data = fetch_graph(kb_id, limit)
    if data is None:
        raise AppError(ErrorCode.UPSTREAM, "LightRAG 图谱读取失败，请稍后重试")
    return KbGraphOut(kb_id=kb.id, **data)


# 金标匹配在内存中做精确/包含判断；单库金标行数异常时限制扫描量，避免每次
# 检索都把整库问答加载进内存。超出上限时按“无匹配/未知”处理，不伪造指标。
_GOLD_QA_MATCH_LIMIT = 2000


def _query_evaluation(db: Session, kb_id: str, query: str) -> KbQueryEvaluationOut:
    """只读当前库金标；精确优先，依据有冲突时指标未知，并返回真实来源。"""
    rows = (
        db.query(
            GoldQaItem.question, GoldQaItem.reference, GoldQaItem.expected_doc_ids,
            GoldQa.id.label("qa_id"), GoldQa.name.label("qa_name"), GoldQa.version,
        )
        .join(GoldQa, GoldQaItem.gold_qa_id == GoldQa.id)
        .filter(GoldQa.kb_id == kb_id)
        .order_by(GoldQa.created_at.desc(), GoldQa.id, GoldQaItem.row_no, GoldQaItem.id)
        .limit(_GOLD_QA_MATCH_LIMIT)
        .all()
    )
    question = query.strip()
    exact = [row for row in rows if row.question.strip() == question]
    matches = exact or [
        row for row in rows
        if row.question.strip() and (row.question.strip() in question or question in row.question.strip())
    ]
    if not matches:
        return KbQueryEvaluationOut()
    # 相同参考和相同文档集合可视作同一依据；不同问题的包含匹配仍为歧义。
    fingerprints = {
        (row.question.strip(), (row.reference or "").strip(), tuple(sorted(set(_parse_expected(row.expected_doc_ids)))))
        for row in matches
    }
    if len(fingerprints) > 1:
        return KbQueryEvaluationOut(match="ambiguous")
    target = matches[0]
    return KbQueryEvaluationOut(
        match="exact" if exact else "contains",
        gold_qa_id=target.qa_id, gold_qa_name=target.qa_name, gold_qa_version=target.version,
        question=target.question, reference=(target.reference or "").strip() or None,
        expected_doc_ids=list(dict.fromkeys(_parse_expected(target.expected_doc_ids))),
    )


# ─── 黄金 QA ─────────────────────────────────────────────────────────────


@router.get("/{kb_id}/gold-qa")
def list_gold_qa(
    kb_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """返回知识库下的黄金 QA 集元信息。创建人一次取齐。"""
    _get_kb_or_404(db, kb_id)
    rows = db.query(GoldQa).filter(GoldQa.kb_id == kb_id).order_by(GoldQa.created_at.asc()).all()
    owners = _owner_map(db, {row.created_by for row in rows if row.created_by})
    items = [
        _gold_qa_out(db, row, owner=owners.get(row.created_by or "", ""))
        for row in rows
    ]
    return {"items": items, "total": len(items)}


_GOLD_QA_SOURCE_BUDGET = 12_000
_GOLD_QA_DOC_CLIP = 2_000


def _gold_qa_source(db: Session, kb_id: str) -> tuple[str, bool, set[str]]:
    """拼一段文档摘录给模型。超长正文只取开头，并记下是否被截断。

    单篇正文上限 20MB，而摘录每篇只用前 2000 字：在数据库里截取前缀与长度，
    不把整篇正文读进内存（50 篇 × 5MB 的知识库，一次生成曾要搬 250MB）。
    文档按顺序累计到 12000 字预算即停，读取数量也随之封顶。
    """
    rows = (
        db.query(
            KbDocument.id,
            KbDocument.filename,
            func.substr(KbDocument.text, 1, _GOLD_QA_DOC_CLIP + 200),
            func.length(KbDocument.text),
        )
        # 空正文不占预算，先在库里排除，避免 LIMIT 名额被空文档用掉。
        .filter(KbDocument.kb_id == kb_id, func.length(KbDocument.text) > 0)
        .order_by(KbDocument.created_at.asc())
        .limit(_GOLD_QA_SOURCE_BUDGET // 20 + 1)
        .all()
    )
    parts: list[str] = []
    used = 0
    truncated = False
    doc_ids: set[str] = set()
    for doc_id, filename, head, full_length in rows:
        # 多取 200 字只用于去掉首尾空白后仍能拿满 2000 字。
        body = (head or "").strip()
        if len(body) < _GOLD_QA_DOC_CLIP and (full_length or 0) > len(head or ""):
            # 罕见情况：正文开头空白超过 200 字，前缀去空白后不够 2000 字，回读该篇全文。
            full = db.query(KbDocument.text).filter(KbDocument.id == doc_id).scalar()
            body = (full or "").strip()
        if not body:
            continue
        doc_ids.add(doc_id)
        clip = body[:_GOLD_QA_DOC_CLIP]
        if len(body) > _GOLD_QA_DOC_CLIP or (full_length or 0) > _GOLD_QA_DOC_CLIP + 200:
            truncated = True
        piece = f"【文档 {filename} doc_id={doc_id}】\n{clip}"
        if used + len(piece) > _GOLD_QA_SOURCE_BUDGET:
            truncated = True
            remain = _GOLD_QA_SOURCE_BUDGET - used
            if remain > 200:
                parts.append(piece[:remain])
            break
        parts.append(piece)
        used += len(piece)
    if not parts:
        raise AppError(ErrorCode.VALIDATION, "知识库还没有可抽取的文档正文")
    return "\n\n".join(parts), truncated, doc_ids


def _parse_qa_items(text: str, doc_ids: set[str], limit: int) -> list[dict]:
    """把模型输出收成问答候选。文档编号不在本库内的引用直接丢掉。"""
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
        fence = raw.rfind("```")
        if fence >= 0:
            raw = raw[:fence]
    try:
        data = json.loads(raw.strip())
    except json.JSONDecodeError as exc:
        raise AppError(ErrorCode.UPSTREAM, "模型输出无法解析为黄金 QA") from exc
    if isinstance(data, dict):
        data = data.get("items") or data.get("questions") or []
    if not isinstance(data, list):
        raise AppError(ErrorCode.UPSTREAM, "模型输出无法解析为黄金 QA")
    items: list[dict] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        question = str(row.get("question") or "").strip()
        reference = str(row.get("reference") or "").strip()
        if not question or not reference:
            continue
        raw_ids = row.get("expected_doc_ids") or []
        if isinstance(raw_ids, str):
            raw_ids = [part.strip() for part in raw_ids.split(";") if part.strip()]
        elif not isinstance(raw_ids, list):
            # 模型可能把可选字段输出成数字/布尔/对象；按未提供处理，
            # 避免迭代抛 TypeError 变成 500（与上传解析的宽容口径一致）。
            raw_ids = []
        expected = [str(item) for item in raw_ids if str(item) in doc_ids][:8]
        items.append({
            "question": question[:500],
            "reference": reference[:2000],
            "expected_doc_ids": expected,
        })
        if len(items) >= limit:
            break
    if not items:
        raise AppError(ErrorCode.UPSTREAM, "模型未返回有效的问答")
    return items


@router.post("/{kb_id}/gold-qa/ai-generate", response_model=GoldQaGenerateOut, summary="生成黄金 QA 候选")
def generate_gold_qa(
    kb_id: str,
    body: GoldQaGenerateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:gold_qa_generate")),
):
    """根据已入库文档生成问答候选，不写入黄金 QA 表。

    确认后仍由原上传接口入库。不创建 RAG 评测任务。
    """
    _ = user
    kb = _get_kb_or_404(db, kb_id)
    if kb.kind != "lightrag":
        raise AppError(ErrorCode.VALIDATION, "外部 Chat 知识库不从本地文档生成黄金 QA")
    source, truncated, doc_ids = _gold_qa_source(db, kb_id)
    system = (
        "你是知识库评测出题助手。只根据给定文档摘录写出可核对的问答。"
        "输出 JSON 数组，每项含 question、reference、expected_doc_ids。"
        "expected_doc_ids 只能使用摘录里出现的 doc_id。不要输出解释。"
    )
    user_prompt = (
        f"请生成 {body.max_count} 条黄金 QA。reference 必须能在摘录中找到依据。\n\n{source}"
    )
    with sync_model_slot():
        result = call_agent_model(db, system, user_prompt, temperature=0.2, max_tokens=4096)
    items = _parse_qa_items(result.text, doc_ids, body.max_count)
    return GoldQaGenerateOut(
        items=[GoldQaDraftOut(**item) for item in items],
        source_truncated=truncated,
    )


@router.post("/{kb_id}/gold-qa", response_model=GoldQaOut, status_code=201)
async def upload_gold_qa(
    kb_id: str,
    request: FastApiRequest,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "kb:gold_qa_upload")),
):
    """上传黄金 QA（JSONL/CSV/JSON）；同名覆盖时 version 递增。"""
    _get_kb_or_404(db, kb_id)
    if not name.strip():
        raise AppError(ErrorCode.VALIDATION, "黄金 QA 名称不能为空")
    if Path(file.filename or "").suffix.lower() not in {".json", ".jsonl", ".csv"}:
        raise AppError(ErrorCode.VALIDATION, "黄金 QA 仅支持 JSON、JSONL 或 CSV 文件")
    # 读取与解析期间持有上传闸门，解析完成后立即释放原始字节再进入写库。
    with upload_slot():
        content = await read_upload_limited(file, MAX_DOC_BYTES, "黄金 QA 文件不能超过 20MiB")
        if not content:
            raise AppError(ErrorCode.VALIDATION, "文件不能为空")
        # 解码和解析大文件离开事件循环，仍只在返回后使用当前请求的数据库会话。
        rows = await asyncio.to_thread(_parse_gold_qa, content, filename=file.filename or "")
    del content
    if not rows:
        raise AppError(ErrorCode.VALIDATION, "未解析到任何有效行")
    if len(rows) > MAX_GOLD_QA_ROWS:
        raise AppError(ErrorCode.VALIDATION, f"行数超过上限 {MAX_GOLD_QA_ROWS}")

    # 文件解析完成后才持知识库行锁，避免等待 IO 时占用数据库锁；锁内重查同名集。
    _get_kb_or_404(db, kb_id, lock=True)
    qa_name = name.strip()
    existing = (
        db.query(GoldQa)
        .populate_existing()
        .filter(GoldQa.kb_id == kb_id, GoldQa.name == qa_name)
        .first()
    )
    if existing:
        version = existing.version + 1
        db.query(GoldQaItem).filter(GoldQaItem.gold_qa_id == existing.id).delete()
        qa = existing
    else:
        version = 1
        qa = GoldQa(kb_id=kb_id, name=qa_name, version=version, created_by=user.id)
        db.add(qa)
        db.flush()

    qa.version = version
    qa.row_count = len(rows)
    for row_no, row in enumerate(rows, start=1):
        db.add(
            GoldQaItem(
                gold_qa_id=qa.id,
                row_no=row_no,
                question=row.get("question", ""),
                reference=row.get("reference", ""),
                expected_doc_ids=row.get("expected_doc_ids", []),
            )
        )
    db.add(
        AuditLog(
            user_id=user.id,
            action="gold_qa_upload",
            target_type="gold_qa",
            target_id=qa.id,
            detail={
                "name": qa_name,
                "kb_id": kb_id,
                "version": version,
                "rows": len(rows),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(qa)
    return _gold_qa_out(db, qa)


def _parse_gold_qa(content: bytes, filename: str = "") -> list[dict]:
    """解析黄金 QA 上传文件，统一为 [{question, reference, expected_doc_ids}]。

    支持 JSONL（每行一个对象）、CSV（表头 question/reference/expected_doc_ids）、
    JSON（对象数组）。expected_doc_ids 可为数组、JSON 字符串或分号分隔串。
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(ErrorCode.VALIDATION, "黄金 QA 文件编码无效，请使用 UTF-8") from exc
    stripped = text.strip()
    if not stripped:
        return []
    suffix = Path(filename).suffix.lower()

    raw_rows: list[dict] = []
    def append_row(row: dict) -> None:
        """每加入一个有效问题即检查预算，不积累超额行或悄悄截断。"""
        if len(raw_rows) >= MAX_GOLD_QA_ROWS:
            raise AppError(ErrorCode.VALIDATION, f"有效行数超过上限 {MAX_GOLD_QA_ROWS}，请拆分文件")
        raw_rows.append(row)

    if suffix == ".csv":
        # 未闭合引号/引号后非法字符不能被宽松解析吞掉，否则会以损坏内容覆盖旧集。
        reader = csv.DictReader(io.StringIO(text), strict=True)
        try:
            for row in reader:
                if not row:
                    continue
                q = (row.get("question") or "").strip()
                if not q:
                    continue
                append_row(
                    {
                        "question": q,
                        "reference": (row.get("reference") or "").strip(),
                        "expected_doc_ids": _parse_expected(row.get("expected_doc_ids", "")),
                    }
                )
        except csv.Error as exc:
            raise AppError(ErrorCode.VALIDATION, "CSV 格式无效或单元格超过解析上限，请拆分后重试") from exc
    elif suffix == ".json" or stripped.lstrip().startswith("["):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise AppError(ErrorCode.VALIDATION, "JSON 文件格式不正确") from exc
        if isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                q = str(item.get("question") or "").strip()
                if not q:
                    continue
                append_row(
                    {
                        "question": q,
                        "reference": str(item.get("reference") or "").strip(),
                        "expected_doc_ids": _parse_expected(item.get("expected_doc_ids")),
                    }
                )
        elif isinstance(parsed, dict):
            q = str(parsed.get("question") or "").strip()
            if q:
                append_row(
                    {
                        "question": q,
                        "reference": str(parsed.get("reference") or "").strip(),
                        "expected_doc_ids": _parse_expected(parsed.get("expected_doc_ids")),
                    }
                )
    else:
        # JSONL：逐行解析，容忍空行与 # 注释
        for line_no, line in enumerate(stripped.splitlines(), start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AppError(ErrorCode.VALIDATION, f"黄金 QA 第 {line_no} 行 JSON 格式不正确") from exc
            if not isinstance(item, dict):
                continue
            q = str(item.get("question") or "").strip()
            if not q:
                continue
            append_row(
                {
                    "question": q,
                    "reference": str(item.get("reference") or "").strip(),
                    "expected_doc_ids": _parse_expected(item.get("expected_doc_ids")),
                }
            )
    return raw_rows


def _parse_expected(value) -> list[str]:
    """把 expected_doc_ids 归一为字符串数组：支持数组 / JSON 串 / 分隔串 / Python 列表字面量。"""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return []
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        except json.JSONDecodeError:
            pass
        # CSV 单元格常见写法：去掉 [ ] 外层后按分隔符拆分
        if s.startswith("[") and s.endswith("]"):
            s = s[1:-1]
        parts = re_split(s)
        cleaned: list[str] = []
        for part in parts:
            token = part.strip().strip("'").strip('"')
            if token:
                cleaned.append(token)
        return cleaned
    return []


def re_split(s: str) -> list[str]:
    """按逗号 / 分号 / 竖线拆分期望文档 ID 串。"""
    import re

    return [part for part in re.split(r"[,;|]", s) if part.strip()]
