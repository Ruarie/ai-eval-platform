"""受控基准目录与独立导入作业 API（M3）。

目录只保存已审核的固定 release manifest；浏览器永不提交下载凭据、任意 URL
或解析脚本。导入作业与评测 Task 完全分离，Worker 仅领取已冻结的 manifest。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query, Request
from shared.dataset_import import DATASET_IMPORT_MAX_ARTIFACTS, SUPPORTED_DATASET_IMPORT_PARSERS
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user, require_owner
from ..errors import AppError, ErrorCode
from ..models import (
    Dataset,
    DatasetCatalogEntry,
    DatasetCatalogRelease,
    DatasetCatalogReview,
    DatasetFolder,
    DatasetImport,
    DatasetImportRow,
    DatasetVersion,
    DatasetVersionRow,
    User,
    utcnow,
    uuid_str,
)
from ..permissions import ROLE_OWNER, can_manage_catalog_submission, has_role, is_owner_or_admin
from ..role_guard import enforce_or_audit, require_role_or_audit
from ..schemas import (
    CatalogEntryIn,
    CatalogReleaseIn,
    DatasetImportCreate,
    PublishImportIn,
    ResolveBlockIn,
    ReviewNoteIn,
)
from ._common import write_audit

router = APIRouter(prefix="/api", tags=["dataset-catalog"])
_OPEN_IMPORT_STATUSES = {"queued", "downloading", "validating", "parsing", "review_ready"}
_RETRYABLE_IMPORT_ERRORS = {"UPSTREAM", "TIMEOUT", "INTERNAL"}
# 同一来源下 manifest 哈希唯一（uq_catalog_release_manifest）；撞上该约束按入参错误处理。
_DUPLICATE_MANIFEST_MESSAGE = "同一来源下已登记相同 manifest 的 release"


def _canonical_hash(value: dict[str, Any]) -> str:
    """为 manifest、筛选条件和幂等请求生成稳定 SHA-256。"""
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _validate_https_url(value: str, *, field_name: str) -> str:
    """目录登记仅允许 HTTPS URL，拒绝凭据和非网络协议。"""
    try:
        parsed = urlparse(value)
        host = parsed.hostname
    except ValueError as exc:
        # 残缺的 IPv6 方括号、NFKC 归一后变质的 netloc 会让 urlparse 抛 ValueError；
        # 这属于入参问题，归一为 VALIDATION，不作为未处理的服务端异常返回。
        raise AppError(ErrorCode.VALIDATION, f"{field_name} 必须是无凭据的 HTTPS 地址") from exc
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise AppError(ErrorCode.VALIDATION, f"{field_name} 必须是无凭据的 HTTPS 地址")
    return host.lower()


def _review(
    db: Session,
    *,
    entry: DatasetCatalogEntry | None,
    release: DatasetCatalogRelease | None,
    actor_id: str,
    action: str,
    previous_status: str | None,
    next_status: str,
    note: str | None,
) -> None:
    """追加目录状态迁移审计，避免用可变字段覆盖复核历史。"""
    db.add(
        DatasetCatalogReview(
            catalog_entry_id=entry.id if entry else None,
            release_id=release.id if release else None,
            actor_id=actor_id,
            action=action,
            previous_status=previous_status,
            next_status=next_status,
            manifest_hash=release.manifest_hash if release else None,
            note=note,
        )
    )


def _entry_or_404(
    db: Session, entry_id: str, *, lock: bool = False
) -> DatasetCatalogEntry:
    """读取目录来源；``lock`` 时持行锁串行化状态迁移与修订。"""
    query = db.query(DatasetCatalogEntry).filter(DatasetCatalogEntry.id == entry_id)
    if lock:
        query = query.populate_existing().with_for_update()
    entry = query.first()
    if not entry:
        raise AppError(ErrorCode.NOT_FOUND, "目录来源不存在")
    return entry


def _release_or_404(
    db: Session, release_id: str, *, lock: bool = False
) -> DatasetCatalogRelease:
    """读取固定 release；``lock`` 时持行锁后再复核状态与许可字段。"""
    query = db.query(DatasetCatalogRelease).filter(DatasetCatalogRelease.id == release_id)
    if lock:
        query = query.populate_existing().with_for_update()
    release = query.first()
    if not release:
        raise AppError(ErrorCode.NOT_FOUND, "目录 release 不存在")
    return release


def _assert_catalog_submission_access(
    user: User, submitted_by: str | None, message: str
) -> None:
    """保留既有提报人隔离，并始终开放 Owner/Admin 治理能力。"""
    if not can_manage_catalog_submission(user, submitted_by):
        raise AppError(ErrorCode.VALIDATION, message)


def _lock_import_target_name(db: Session, name: str) -> None:
    """按目标名称取得事务级互斥，避免并发按名导入各自建出同名数据集。"""
    if db.get_bind().dialect.name != "postgresql":
        # SQLite 测试环境由单写者串行化；生产 PostgreSQL 使用事务级 advisory lock。
        return
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)"),
        {"key": f"dataset-import-name:{name}"},
    )


def _entry_out(entry: DatasetCatalogEntry) -> dict[str, Any]:
    """返回来源草稿安全字段，不返回任何下载密钥或授权正文。"""
    return {
        "id": entry.id,
        "name": entry.name,
        "upstream_owner": entry.upstream_owner,
        "official_project_url": entry.official_project_url,
        "allowed_domains": entry.allowed_domains or [],
        "purpose": entry.purpose,
        "status": entry.status,
        "submitter_id": entry.submitted_by,
        "created_at": entry.created_at,
    }


def _release_metadata(release: DatasetCatalogRelease) -> dict[str, Any]:
    """读取 release manifest 的 metadata；缺失或不是对象时按空对象处理。

    写入前已校验 metadata 必须是对象，但校验存在之前写入的畸形数据仍可能留在库里。
    读取端不能因此让整条响应或公开目录失败，这里统一把非对象的 metadata 当作未提供。
    """
    manifest = release.manifest
    if not isinstance(manifest, dict):
        return {}
    metadata = manifest.get("metadata", {})
    return metadata if isinstance(metadata, dict) else {}


def _metadata_strings(metadata: dict[str, Any], key: str) -> list[str]:
    """读取 metadata 中的字符串列表字段（scenarios、language）。

    写入前已校验这两个字段是字符串列表；校验之前写入的历史数据可能不是列表，
    读取端按空列表处理，避免带筛选条件的公开目录查询因此失败。
    """
    value = metadata.get(key, [])
    return value if isinstance(value, list) else []


def _release_out(
    release: DatasetCatalogRelease, *, include_manifest: bool = False
) -> dict[str, Any]:
    """返回 release 元数据；manifest 保持可审计但不含凭据字段。"""
    metadata = _release_metadata(release)
    payload = {
        "id": release.id,
        "catalog_entry_id": release.catalog_entry_id,
        "display_version": release.display_version,
        "source_revision": release.source_revision,
        "manifest_hash": release.manifest_hash,
        "license": release.license or {},
        "license_status": (release.license or {}).get("status"),
        "allowed_splits": release.allowed_splits or [],
        "filter_schema": release.filter_schema or {},
        "parser_id": release.parser_id,
        "parser_version": release.parser_version,
        "task_family": release.task_family,
        "support_status": release.support_status,
        "risk_labels": release.risk_labels or [],
        "test_availability": metadata.get("test_availability"),
        "estimated_rows": metadata.get("estimated_rows"),
        "status": release.status,
        "submitter_id": release.submitted_by,
        "approved_by": release.approved_by,
    }
    if include_manifest:
        payload["manifest"] = release.manifest or {}
        payload["filter_schema"] = release.filter_schema or {}
        payload["created_at"] = release.created_at
    return payload


def _catalog_domains(raw_domains: list[str]) -> list[str]:
    """规范化来源允许域名，防止同一主机因大小写重复进入 manifest。"""
    return sorted(
        {
            _validate_https_url(f"https://{item.strip()}", field_name="allowed_domains")
            for item in raw_domains
        }
    )


def _validate_release_payload(entry: DatasetCatalogEntry, body: CatalogReleaseIn) -> str:
    """校验 release 草稿的静态边界并返回固定 manifest 哈希。"""
    if body.source_revision.strip().lower() in {"main", "master", "latest"}:
        raise AppError(ErrorCode.VALIDATION, "source_revision 不允许使用浮动分支")
    artifacts = body.manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise AppError(ErrorCode.VALIDATION, "manifest 必须包含 artifacts 制品清单")
    if len(artifacts) > DATASET_IMPORT_MAX_ARTIFACTS:
        raise AppError(
            ErrorCode.VALIDATION,
            f"manifest 制品数量超过上限（{DATASET_IMPORT_MAX_ARTIFACTS} 个）",
        )
    # 对整个请求体试序列化，而不只看 manifest：license、filter_schema 等字段同样会落库并在响应里回显。
    try:
        json.dumps(body.model_dump(), allow_nan=False)
    except ValueError:
        # 只把 NaN / Infinity 归一为入参错误：它们不是合法的 JSON 数值，宽松的客户端能把它们
        # 送进请求体，落库后响应无法序列化。其它序列化问题（例如 TypeError）不在此处理。
        raise AppError(ErrorCode.VALIDATION, "请求体含 NaN 或 Infinity，不是合法的 JSON 数值") from None
    metadata = body.manifest.get("metadata", {})
    # metadata 可省略，但提供时必须是对象：响应与公开目录按对象读取它，
    # 必须在写入之前拒绝，避免 release 已落库而响应失败。
    if not isinstance(metadata, dict):
        raise AppError(ErrorCode.VALIDATION, "manifest.metadata 必须是对象")
    for field in ("scenarios", "language"):
        # 这两个字段可省略；提供时（包括显式 null）必须是字符串列表，
        # 公开目录按列表读取并用它们筛选，不是列表会让带筛选条件的查询失败。
        if field in metadata and not (
            isinstance(metadata[field], list) and all(isinstance(item, str) for item in metadata[field])
        ):
            raise AppError(ErrorCode.VALIDATION, f"manifest.metadata.{field} 必须是字符串列表")
    allowed = set(entry.allowed_domains or [])
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not isinstance(artifact.get("url"), str):
            raise AppError(ErrorCode.VALIDATION, "制品必须包含 HTTPS url")
        host = _validate_https_url(artifact["url"], field_name="artifact.url")
        digest = artifact.get("sha256")
        if host not in allowed or not isinstance(digest, str) or len(digest) != 64:
            raise AppError(ErrorCode.VALIDATION, "制品域名或 SHA-256 不符合来源 manifest")
    if body.license.get("status") not in {"allowed", "review_required", "blocked"}:
        raise AppError(
            ErrorCode.VALIDATION, "license.status 必须明确为 allowed、review_required 或 blocked"
        )
    if body.filter_schema.get("version") != 1 or not isinstance(
        body.filter_schema.get("fields"), dict
    ):
        raise AppError(ErrorCode.VALIDATION, "filter_schema 必须提供 version=1 和 fields")
    if body.support_status == "supported" and body.parser_id not in SUPPORTED_DATASET_IMPORT_PARSERS:
        raise AppError(ErrorCode.VALIDATION, "标记为 supported 的 release 必须使用已注册解析器")
    return _canonical_hash(body.manifest)


def _validate_publish_rows(rows: list[DatasetImportRow]) -> None:
    """发布前校验必填字段、冻结 split 与重复样本，防止无效 staging 进入正式版本。"""
    invalid_rows: list[str] = []
    seen: dict[str, tuple[int, str]] = {}
    for row in rows:
        question = row.question.strip()
        reference = row.reference.strip()
        source_split = (row.provenance or {}).get("split")
        if not question or not reference:
            invalid_rows.append(f"第 {row.row_no} 行缺少题目或参考答案")
            continue
        if not isinstance(source_split, str) or not source_split.strip():
            invalid_rows.append(f"第 {row.row_no} 行缺少冻结 split")
            continue
        content_key = _canonical_hash({"question": question, "reference": reference})
        previous = seen.get(content_key)
        if previous is None:
            seen[content_key] = (row.row_no, source_split)
        elif previous[1] == source_split:
            invalid_rows.append(f"第 {row.row_no} 行与第 {previous[0]} 行重复")
        else:
            invalid_rows.append(
                f"第 {row.row_no} 行与第 {previous[0]} 行跨 split 重复"
            )
    if invalid_rows:
        summary = "；".join(invalid_rows[:8])
        raise AppError(ErrorCode.VALIDATION, f"选择的 staging 行未通过发布校验：{summary}")


def _import_fingerprint(
    release: DatasetCatalogRelease, body: DatasetImportCreate, dataset_id: str
) -> str:
    """按文档口径生成导入幂等指纹：manifest_hash + splits + filters + parser_version + dataset_id。"""
    return _canonical_hash(
        {
            "manifest_hash": release.manifest_hash,
            "splits": sorted(body.splits),
            "filters": body.filters,
            "parser_version": release.parser_version,
            "dataset_id": dataset_id,
        }
    )


def _assert_no_open_import(db: Session, dataset_id: str) -> None:
    """在目标数据集锁内排除其他未完成作业，新建、恢复和重试共用。"""
    if db.query(DatasetImport.id).filter(
        DatasetImport.dataset_id == dataset_id, DatasetImport.status.in_(_OPEN_IMPORT_STATUSES)
    ).first():
        raise AppError(ErrorCode.CONCURRENCY, "目标数据集已有未完成导入作业")


def _lock_import_accounts(db: Session, actor: User, job: DatasetImport | None) -> User | None:
    """取得目标锁后复核操作人的会话，同时读取失败作业的原发起人，供重试判定。"""
    actor_id, version = actor.id, actor.auth_version
    ids = {actor_id}
    if job and job.status == "failed":
        ids.add(job.created_by)
    # 账号治理写入也按用户 ID 取锁。共享锁只保护入队事务，不跨 Worker 执行期。
    accounts = (
        db.query(User)
        .filter(User.id.in_(ids))
        .order_by(User.id)
        .populate_existing()
        .with_for_update(read=True)
        .all()
    )
    by_id = {row.id: row for row in accounts}
    current = by_id.get(actor_id)
    if current is None or current.disabled or current.auth_version != version:
        raise AppError(ErrorCode.UNAUTHORIZED, "登录已过期，请重新登录", status_code=401)
    require_owner(current)
    return by_id.get(job.created_by) if job else None


def _import_needs_new_actor(job: DatasetImport, creator: User | None) -> bool:
    """账号或能力失效不能在原作业上换人重试，须由有权限的用户重新提交。"""
    if job.status != "failed":
        return False
    code = (job.error or {}).get("code")
    if code in {"DENIED", "NOT_FOUND"}:
        return True
    if code not in _RETRYABLE_IMPORT_ERRORS:
        return False
    # 上次失败后原账号也可能被停用或降级。原作业重试时 Worker 仍按原发起人执行。
    return (
        creator is None or creator.disabled or not is_owner_or_admin(creator)
        or job.required_capability != "dataset:import"
    )


def _replacement_fingerprint(previous: DatasetImport) -> str:
    """在上一条失败作业的指纹基础上派生唯一后继，不改写旧清单、指纹或尝试记录。"""
    return _canonical_hash(
        {"previous_import_id": previous.id, "fingerprint": previous.request_fingerprint}
    )


def _import_successor(db: Session, job: DatasetImport) -> DatasetImport | None:
    """沿唯一指纹查找后继，旧作业一旦被替代就不能再原地重试。"""
    return db.query(DatasetImport).filter_by(
        request_fingerprint=_replacement_fingerprint(job)
    ).first()


def _find_latest_import(
    db: Session, release: DatasetCatalogRelease, body: DatasetImportCreate, dataset_ids: list[str]
) -> DatasetImport | None:
    """按初始指纹定位同一请求，并沿唯一后继找到当前作业。"""
    fingerprints = [_import_fingerprint(release, body, dataset_id) for dataset_id in dataset_ids]
    if not fingerprints:
        return None
    job = (
        db.query(DatasetImport)
        .filter(DatasetImport.request_fingerprint.in_(fingerprints))
        # 按名称解析出多个同名数据集且各有匹配作业时，取最早登记的那一个。
        .order_by(DatasetImport.created_at.asc(), DatasetImport.id.asc())
        .first()
    )
    # 仅在失败时沿唯一索引查后继。原账号即便已恢复权限，也不能跳过已存在的新作业。
    while job is not None and job.status == "failed":
        successor = _import_successor(db, job)
        if successor is None:
            break
        job = successor
    return job


def _import_receipt(job: DatasetImport, *, reused: bool) -> dict[str, Any]:
    """新建与幂等返回使用相同的公开回执。"""
    return {
        "id": job.id,
        "dataset_id": job.dataset_id,
        "status": job.status,
        "stage": job.stage,
        "attempt": job.attempt,
        "manifest_hash": job.manifest_hash,
        "reused": reused,
        "created_at": job.created_at,
    }


@router.post("/dataset-catalog-entries", status_code=201)
def create_catalog_entry(
    body: CatalogEntryIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建来源草稿；release 通过双人复核前不会进入公开导入目录。"""
    _validate_https_url(body.official_project_url, field_name="official_project_url")
    domains = _catalog_domains(body.allowed_domains)
    entry = DatasetCatalogEntry(
        name=body.name.strip(),
        upstream_owner=body.upstream_owner.strip(),
        official_project_url=body.official_project_url,
        allowed_domains=domains,
        purpose=body.purpose,
        evidence_refs=body.evidence_refs,
        submitted_by=user.id,
    )
    db.add(entry)
    db.flush()
    _review(
        db,
        entry=entry,
        release=None,
        actor_id=user.id,
        action="create",
        previous_status=None,
        next_status="draft",
        note=None,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_entry_create",
        "dataset_catalog_entry",
        entry.id,
        {"status": "draft"},
    )
    db.commit()
    return _entry_out(entry)


@router.put("/dataset-catalog-entries/{entry_id}")
def update_catalog_entry(
    entry_id: str,
    body: CatalogEntryIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """仅允许提报成员或 Owner/Admin 在 draft 阶段修订来源身份，避免破坏已审核 release。"""
    entry = _entry_or_404(db, entry_id, lock=True)
    _assert_catalog_submission_access(
        user, entry.submitted_by, "仅提报成员可修改 draft 来源"
    )
    if entry.status != "draft":
        raise AppError(ErrorCode.VALIDATION, "仅提报成员可修改 draft 来源")
    _validate_https_url(body.official_project_url, field_name="official_project_url")
    entry.name = body.name.strip()
    entry.upstream_owner = body.upstream_owner.strip()
    entry.official_project_url = body.official_project_url
    entry.allowed_domains = _catalog_domains(body.allowed_domains)
    entry.purpose = body.purpose
    entry.evidence_refs = body.evidence_refs
    _review(
        db,
        entry=entry,
        release=None,
        actor_id=user.id,
        action="update",
        previous_status="draft",
        next_status="draft",
        note=None,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_entry_update",
        "dataset_catalog_entry",
        entry.id,
        {"status": "draft"},
    )
    db.commit()
    return _entry_out(entry)


@router.post("/dataset-catalog-entries/{entry_id}/releases", status_code=201)
def create_catalog_release(
    entry_id: str,
    body: CatalogReleaseIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """登记带 SHA-256 的固定 release 草稿，禁止浮动 revision 和任意制品地址。"""
    entry = _entry_or_404(db, entry_id, lock=True)
    _assert_catalog_submission_access(
        user, entry.submitted_by, "仅来源提报人或团队负责人可创建 release"
    )
    if entry.status == "archived":
        raise AppError(ErrorCode.VALIDATION, "已归档来源不能新增 release")
    manifest_hash = _validate_release_payload(entry, body)
    release = DatasetCatalogRelease(
        catalog_entry_id=entry.id,
        display_version=body.display_version,
        source_revision=body.source_revision,
        manifest=body.manifest,
        manifest_hash=manifest_hash,
        license=body.license,
        allowed_splits=sorted(set(body.allowed_splits)),
        filter_schema=body.filter_schema,
        parser_id=body.parser_id,
        parser_version=body.parser_version,
        task_family=body.task_family,
        support_status=body.support_status,
        risk_labels=body.risk_labels,
        submitted_by=user.id,
    )
    db.add(release)
    try:
        db.flush()
    except IntegrityError:
        # 同一来源下重复登记相同 manifest：回滚后不留下 release、复核轨迹或审计。
        db.rollback()
        raise AppError(ErrorCode.VALIDATION, _DUPLICATE_MANIFEST_MESSAGE) from None
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="create",
        previous_status=None,
        next_status="draft",
        note=None,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_create",
        "dataset_catalog_release",
        release.id,
        {"manifest_hash": manifest_hash},
    )
    db.commit()
    return _release_out(release)


@router.put("/dataset-catalog-releases/{release_id}")
def update_catalog_release(
    release_id: str,
    body: CatalogReleaseIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """草稿修订会重算 manifest 哈希；提交审核后必须新建 release。"""
    release = _release_or_404(db, release_id, lock=True)
    _assert_catalog_submission_access(
        user, release.submitted_by, "仅提报成员可修改 draft release"
    )
    if release.status != "draft":
        raise AppError(ErrorCode.VALIDATION, "仅提报成员可修改 draft release")
    entry = _entry_or_404(db, release.catalog_entry_id, lock=True)
    manifest_hash = _validate_release_payload(entry, body)
    release.display_version = body.display_version
    release.source_revision = body.source_revision
    release.manifest = body.manifest
    release.manifest_hash = manifest_hash
    release.license = body.license
    release.allowed_splits = sorted(set(body.allowed_splits))
    release.filter_schema = body.filter_schema
    release.parser_id = body.parser_id
    release.parser_version = body.parser_version
    release.task_family = body.task_family
    release.support_status = body.support_status
    release.risk_labels = body.risk_labels
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="update",
        previous_status="draft",
        next_status="draft",
        note=None,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_update",
        "dataset_catalog_release",
        release.id,
        {"manifest_hash": manifest_hash},
    )
    try:
        db.commit()
    except IntegrityError:
        # 修订后的 manifest 与同一来源下另一条 release 相同，同样按重复登记处理；
        # 回滚后这条草稿、复核轨迹和审计都保持原样。
        db.rollback()
        raise AppError(ErrorCode.VALIDATION, _DUPLICATE_MANIFEST_MESSAGE) from None
    return _release_out(release)


@router.post("/dataset-catalog-releases/{release_id}/submit-review")
def submit_release_review(
    release_id: str,
    body: ReviewNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """将自己的草稿提交复核，提交后不允许原地修改 manifest。"""
    release = _release_or_404(db, release_id, lock=True)
    _assert_catalog_submission_access(
        user, release.submitted_by, "仅提报成员可提交处于 draft 的 release"
    )
    if release.status != "draft":
        raise AppError(ErrorCode.VALIDATION, "仅提报成员可提交处于 draft 的 release")
    entry = _entry_or_404(db, release.catalog_entry_id, lock=True)
    release.status = "reviewing"
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="submit_review",
        previous_status="draft",
        next_status="reviewing",
        note=body.note,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_submit_review",
        "dataset_catalog_release",
        release.id,
        {},
    )
    db.commit()
    return _release_out(release)


@router.post("/dataset-catalog-releases/{release_id}/approve")
def approve_release(
    release_id: str,
    body: ReviewNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset_catalog:approve")),
):
    """非提报成员复核 release；许可证未允许时不得批准为可导入。"""
    release = _release_or_404(db, release_id, lock=True)
    if release.status != "reviewing" or release.submitted_by == user.id:
        raise AppError(ErrorCode.VALIDATION, "release 必须由非提报成员在 reviewing 状态批准")
    if (release.license or {}).get("status") != "allowed" or release.support_status != "supported":
        raise AppError(ErrorCode.VALIDATION, "许可证或任务族尚未满足可导入条件")
    entry = _entry_or_404(db, release.catalog_entry_id, lock=True)
    release.status = "approved"
    release.approved_by = user.id
    release.approved_at = utcnow()
    entry.status = "active"
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="approve",
        previous_status="reviewing",
        next_status="approved",
        note=body.note,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_approve",
        "dataset_catalog_release",
        release.id,
        {"manifest_hash": release.manifest_hash},
    )
    db.commit()
    return _release_out(release)


@router.post("/dataset-catalog-releases/{release_id}/block")
def block_release(
    release_id: str,
    body: ReviewNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """任一成员可紧急封禁 release，立即阻止新导入并保留复核审计。"""
    release = _release_or_404(db, release_id, lock=True)
    if release.status not in {"approved", "reviewing"}:
        raise AppError(ErrorCode.VALIDATION, "当前 release 不可封禁")
    entry = _entry_or_404(db, release.catalog_entry_id, lock=True)
    previous = release.status
    release.status = "blocked"
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="block",
        previous_status=previous,
        next_status="blocked",
        note=body.note,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_block",
        "dataset_catalog_release",
        release.id,
        {},
    )
    db.commit()
    return _release_out(release)


@router.post("/dataset-catalog-releases/{release_id}/resolve-block")
def resolve_release_block(
    release_id: str,
    body: ResolveBlockIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset_catalog:resolve_block")),
):
    """封禁解除必须由不同成员复核；恢复时再次执行许可证与能力门禁。"""
    release = _release_or_404(db, release_id, lock=True)
    if release.status != "blocked":
        raise AppError(ErrorCode.VALIDATION, "仅 blocked release 可以处理封禁复核")
    latest_block = (
        db.query(DatasetCatalogReview)
        .filter(
            DatasetCatalogReview.release_id == release.id, DatasetCatalogReview.action == "block"
        )
        .order_by(DatasetCatalogReview.created_at.desc())
        .first()
    )
    if not latest_block or user.id in {release.submitted_by, latest_block.actor_id}:
        raise AppError(ErrorCode.VALIDATION, "封禁复核必须由不同于提报和封禁成员的成员完成")
    entry = _entry_or_404(db, release.catalog_entry_id, lock=True)
    if body.decision == "approved":
        if (release.license or {}).get(
            "status"
        ) != "allowed" or release.support_status != "supported":
            raise AppError(ErrorCode.VALIDATION, "许可证或任务族尚未满足可导入条件")
        release.status = "approved"
        release.approved_by = user.id
        release.approved_at = utcnow()
        entry.status = "active"
    _review(
        db,
        entry=entry,
        release=release,
        actor_id=user.id,
        action="resolve_block",
        previous_status="blocked",
        next_status=body.decision,
        note=body.note,
    )
    write_audit(
        db,
        request,
        user,
        "dataset_catalog_release_resolve_block",
        "dataset_catalog_release",
        release.id,
        {"decision": body.decision},
    )
    db.commit()
    return _release_out(release)


@router.get("/dataset-catalog")
def list_catalog(
    view: Literal["public", "manage"] = Query(default="public"),
    scenario: str | None = Query(default=None),
    task_family: str | None = Query(default=None),
    language: str | None = Query(default=None),
    license_status: str | None = Query(default=None),
    test_availability: str | None = Query(default=None),
    support_status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    entry_status: Literal["draft", "active", "blocked", "deprecated"] | None = Query(default=None),
    release_status: Literal["draft", "reviewing", "approved", "rejected", "blocked"] | None = Query(
        default=None
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """查询公开目录，或按角色查询目录治理工作台。"""
    if view == "manage":
        return _list_catalog_manage(
            db=db,
            user=user,
            q=q,
            entry_status=entry_status,
            release_status=release_status,
        )
    query = (
        db.query(DatasetCatalogRelease, DatasetCatalogEntry)
        .join(DatasetCatalogEntry, DatasetCatalogEntry.id == DatasetCatalogRelease.catalog_entry_id)
        .filter(DatasetCatalogEntry.status == "active", DatasetCatalogRelease.status == "approved")
    )
    if task_family:
        query = query.filter(DatasetCatalogRelease.task_family == task_family)
    if support_status:
        query = query.filter(DatasetCatalogRelease.support_status == support_status)
    if q:
        query = query.filter(DatasetCatalogEntry.name.ilike(f"%{q.strip()}%"))
    items: dict[str, dict[str, Any]] = {}
    for release, entry in query.order_by(DatasetCatalogEntry.name.asc()).all():
        metadata = _release_metadata(release)
        scenarios = _metadata_strings(metadata, "scenarios")
        languages = _metadata_strings(metadata, "language")
        if scenario and scenario not in scenarios:
            continue
        if language and language not in languages:
            continue
        if license_status and (release.license or {}).get("status") != license_status:
            continue
        if test_availability and metadata.get("test_availability") != test_availability:
            continue
        item = items.setdefault(
            entry.id,
            {
                "id": entry.id,
                "name": entry.name,
                "scenarios": scenarios,
                "task_family": release.task_family,
                "language": languages,
                "license": release.license,
                "license_status": (release.license or {}).get("status"),
                "test_availability": metadata.get("test_availability"),
                "risk_labels": release.risk_labels or [],
                "releases": [],
            },
        )
        item["releases"].append(_release_out(release))
    return {"items": list(items.values()), "total": len(items)}


def _list_catalog_manage(
    *,
    db: Session,
    user: User,
    q: str | None,
    entry_status: str | None,
    release_status: str | None,
) -> dict[str, Any]:
    """治理列表：Owner/Admin 看全部，User 只看本人提报的来源与 release。"""
    entry_query = db.query(DatasetCatalogEntry)
    release_query = db.query(DatasetCatalogRelease)
    if not is_owner_or_admin(user):
        own_entries = db.query(DatasetCatalogEntry.id).filter(
            DatasetCatalogEntry.submitted_by == user.id
        )
        entry_query = entry_query.filter(DatasetCatalogEntry.submitted_by == user.id)
        release_query = release_query.filter(
            or_(
                DatasetCatalogRelease.submitted_by == user.id,
                DatasetCatalogRelease.catalog_entry_id.in_(own_entries),
            )
        )
    if q and q.strip():
        entry_query = entry_query.filter(DatasetCatalogEntry.name.ilike(f"%{q.strip()}%"))
    if entry_status:
        entry_query = entry_query.filter(DatasetCatalogEntry.status == entry_status)
    entries = entry_query.order_by(
        DatasetCatalogEntry.created_at.desc(), DatasetCatalogEntry.id.desc()
    ).all()
    if not entries:
        return {"items": [], "total": 0, "view": "manage"}
    entry_ids = [entry.id for entry in entries]
    release_query = release_query.filter(DatasetCatalogRelease.catalog_entry_id.in_(entry_ids))
    if release_status:
        release_query = release_query.filter(DatasetCatalogRelease.status == release_status)
    releases = release_query.order_by(
        DatasetCatalogRelease.created_at.desc(), DatasetCatalogRelease.id.desc()
    ).all()
    releases_by_entry: dict[str, list[dict[str, Any]]] = {entry.id: [] for entry in entries}
    for release in releases:
        if release.catalog_entry_id in releases_by_entry:
            releases_by_entry[release.catalog_entry_id].append(
                _release_out(release, include_manifest=True)
            )
    items = []
    for entry in entries:
        item = _entry_out(entry)
        item["evidence_refs"] = entry.evidence_refs or []
        item["releases"] = releases_by_entry.get(entry.id, [])
        items.append(item)
    return {"items": items, "total": len(items), "view": "manage"}


@router.post("/dataset-imports", status_code=202)
def create_import(
    body: DatasetImportCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset:import_create")),
):
    """按固定 release 创建幂等导入作业，绝不接收浏览器给出的下载地址。

    完全相同的请求（同一数据集、同一 release manifest、split、筛选条件与 parser 版本）
    默认带回原作业。仅在原作业因账号或能力失效无法执行时，允许另建可审计的后继。
    """
    # 灰度依赖继续记录拒绝计数，执行资格与 Worker 一致，任何模式均不得创建空数据集。
    require_owner(user)
    release = _release_or_404(db, body.release_id, lock=True)
    entry = _entry_or_404(db, body.catalog_entry_id, lock=True)
    if (
        release.catalog_entry_id != entry.id
        or entry.status != "active"
        or release.status != "approved"
    ):
        raise AppError(ErrorCode.VALIDATION, "目录来源或 release 尚未获准导入")
    if set(body.splits) - set(release.allowed_splits or []):
        raise AppError(ErrorCode.VALIDATION, "选择了 release 未允许的 split")
    schema = release.filter_schema or {}
    if body.filter_schema_version != schema.get("version") or set(body.filters) - set(
        schema.get("fields") or {}
    ):
        raise AppError(ErrorCode.VALIDATION, "筛选条件与 release filter_schema 不匹配")
    if body.target_dataset_id:
        dataset = (
            db.query(Dataset).filter(Dataset.id == body.target_dataset_id).with_for_update().first()
        )
        if not dataset:
            raise AppError(ErrorCode.NOT_FOUND, "目标数据集不存在")
        if body.target_name and body.target_name != dataset.name:
            raise AppError(ErrorCode.VALIDATION, "target_name 与 target_dataset_id 不一致")
        # 指定已有数据集时，幂等指纹落在这一条数据集上。
        target_dataset_ids = [dataset.id]
    else:
        if body.folder_id and not db.query(DatasetFolder).filter(DatasetFolder.id == body.folder_id).first():
            raise AppError(ErrorCode.VALIDATION, "目标目录不存在")
        # 只按名称导入时数据集尚未创建：先按名称取得事务级互斥，再查重/建集，
        # 避免两个相同请求并发时各自建出同名数据集和作业。
        _lock_import_target_name(db, str(body.target_name or ""))
        # 按固定顺序锁住所选名称的候选容器，避免检查失败作业时另一事务将其重新入队。
        targets = (
            db.query(Dataset.id)
            .filter(Dataset.name == body.target_name)
            .order_by(Dataset.id)
            .with_for_update()
            .all()
        )
        target_dataset_ids = [row.id for row in targets]
    # release 行锁串行化同一来源的恢复请求，重发优先复用已创建的后继。
    previous = _find_latest_import(db, release, body, target_dataset_ids)
    creator = _lock_import_accounts(db, user, previous)
    if previous and not _import_needs_new_actor(previous, creator):
        return _import_receipt(previous, reused=True)
    # 按名称恢复时也必须复用原容器，只有全新且按名称提交的请求需要建集。
    dataset_id = previous.dataset_id if previous else body.target_dataset_id
    if not dataset_id:
        dataset = Dataset(
            name=body.target_name or "未命名导入数据集",
            folder_id=body.folder_id,
            created_by=user.id,
        )
        db.add(dataset)
        db.flush()
        dataset_id = dataset.id
    _assert_no_open_import(db, dataset_id)
    fingerprint = (
        _replacement_fingerprint(previous)
        if previous
        else _import_fingerprint(release, body, dataset_id)
    )
    manifest = {
        "release_id": release.id,
        "release_manifest_hash": release.manifest_hash,
        "release_manifest": release.manifest,
        # 导入领取后仍使用这份来源快照，目录后续编辑不会改变已提报作业的下载边界。
        "catalog_entry": {
            "id": entry.id,
            "official_project_url": entry.official_project_url,
            "allowed_domains": sorted(entry.allowed_domains or []),
        },
        "parser_id": release.parser_id,
        "parser_version": release.parser_version,
        "splits": sorted(body.splits),
        "filters": body.filters,
    }
    job = DatasetImport(
        dataset_id=dataset_id,
        catalog_release_id=release.id,
        request_fingerprint=fingerprint,
        manifest=manifest,
        manifest_hash=_canonical_hash(manifest),
        created_by=user.id,
        required_capability="dataset:import",
    )
    db.add(job)
    db.flush()
    write_audit(
        db,
        request,
        user,
        "dataset_import_create",
        "dataset_import",
        job.id,
        {
            "dataset_id": dataset_id,
            "manifest_hash": job.manifest_hash,
            **({"previous_import_id": previous.id} if previous else {}),
        },
    )
    db.commit()
    return _import_receipt(job, reused=False)


@router.get("/dataset-imports/{import_id}")
def get_import(
    import_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """轮询独立导入作业；详情仅 Owner/Admin 可读，错误仅返回归一错误码和安全摘要。"""
    enforce_or_audit(
        db, request, user, has_role(user, ROLE_OWNER),
        required=ROLE_OWNER, action="dataset:import_read",
        target_type="dataset_import", target_id=import_id,
        message="导入作业详情仅团队负责人或管理员可读",
    )
    job = db.query(DatasetImport).filter(DatasetImport.id == import_id).first()
    if not job:
        raise AppError(ErrorCode.NOT_FOUND, "导入作业不存在")
    return {
        "id": job.id,
        "dataset_id": job.dataset_id,
        "status": job.status,
        "stage": job.stage,
        "attempt": job.attempt,
        "max_attempts": job.max_attempts,
        "manifest_hash": job.manifest_hash,
        "staging_revision": job.staging_revision
        if job.status in {"review_ready", "published"}
        else None,
        "summary": job.summary or {},
        "error": job.error or None,
        "creator_id": job.created_by,
        "reviewer_id": job.reviewed_by,
    }


@router.post("/dataset-imports/{import_id}/retry", status_code=202)
def retry_import(
    import_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset:import_retry")),
):
    """仅允许对可恢复的上游/超时/内部失败重新排队，保持原 manifest 与指纹不变。"""
    require_owner(user)
    # 与新建、恢复及发布共用数据集锁，避免重试与创建后继同时入队。先锁容器再锁作业。
    dataset = (
        db.query(Dataset)
        .join(DatasetImport, DatasetImport.dataset_id == Dataset.id)
        .filter(DatasetImport.id == import_id)
        .with_for_update(of=Dataset)
        .first()
    )
    if not dataset:
        raise AppError(ErrorCode.NOT_FOUND, "导入作业不存在")
    job = db.query(DatasetImport).filter(DatasetImport.id == import_id).with_for_update().first()
    if not job:
        raise AppError(ErrorCode.NOT_FOUND, "导入作业不存在")
    error_code = (job.error or {}).get("code")
    creator = _lock_import_accounts(db, user, job)
    if _import_needs_new_actor(job, creator):
        raise AppError(ErrorCode.VALIDATION, "原作业不能重试，请由负责人或管理员按原条件重新创建导入")
    if job.status != "failed" or error_code not in _RETRYABLE_IMPORT_ERRORS:
        raise AppError(ErrorCode.VALIDATION, "仅 UPSTREAM、TIMEOUT 或 INTERNAL 失败的作业可以重试")
    if job.attempt >= job.max_attempts:
        raise AppError(ErrorCode.VALIDATION, "作业已达到最大尝试次数，需新建导入")
    if _import_successor(db, job):
        raise AppError(ErrorCode.VALIDATION, "原导入已有后续作业，请查看新作业")
    _assert_no_open_import(db, dataset.id)
    job.status = "queued"
    job.stage = "queued"
    job.lease_token = None
    job.lease_owner = None
    job.lease_expires_at = None
    job.error = {}
    write_audit(
        db,
        request,
        user,
        "dataset_import_retry",
        "dataset_import",
        job.id,
        {"attempt": job.attempt},
    )
    db.commit()
    return {"id": job.id, "status": job.status, "stage": job.stage, "attempt": job.attempt}


@router.post("/dataset-imports/{import_id}/reject")
def reject_import(
    import_id: str,
    body: ReviewNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset:import_reject")),
):
    """非提报成员可拒绝 staging；拒绝不会修改任何已发布数据集版本。"""
    job = db.query(DatasetImport).filter(DatasetImport.id == import_id).with_for_update().first()
    if not job:
        raise AppError(ErrorCode.NOT_FOUND, "导入作业不存在")
    if job.status != "review_ready" or job.created_by == user.id:
        raise AppError(ErrorCode.VALIDATION, "仅非提报成员可拒绝 review_ready 导入")
    job.status = "rejected"
    job.stage = "rejected"
    job.reviewed_by = user.id
    job.summary = {**(job.summary or {}), "review_note": body.note}
    write_audit(
        db, request, user, "dataset_import_reject", "dataset_import", job.id, {"note": body.note}
    )
    db.commit()
    return {"id": job.id, "status": job.status, "stage": job.stage}


@router.post("/datasets/{dataset_id}/publish-import")
def publish_import(
    dataset_id: str,
    body: PublishImportIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "dataset:import_publish")),
):
    """以 import/revision/稳定行 ID 三重门禁原子发布不可变数据集版本。"""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).with_for_update().first()
    job = (
        db.query(DatasetImport).filter(DatasetImport.id == body.import_id).with_for_update().first()
    )
    if not dataset or not job or job.dataset_id != dataset_id:
        raise AppError(ErrorCode.NOT_FOUND, "目标数据集或导入作业不存在")
    if job.created_by == user.id:
        raise AppError(ErrorCode.VALIDATION, "提报成员不能发布自己的导入")
    if job.status != "review_ready" or job.staging_revision != body.expected_staging_revision:
        raise AppError(ErrorCode.CONCURRENCY, "staging 已变化、未就绪或已发布，请刷新后重试")
    rows = (
        db.query(DatasetImportRow)
        .filter(
            DatasetImportRow.import_id == job.id,
            DatasetImportRow.id.in_(body.accepted_row_ids),
            DatasetImportRow.row_status == "staging",
        )
        .order_by(DatasetImportRow.row_no)
        .all()
    )
    # 与请求里的原始个数比较（不是去重后的个数）：查询结果每个 ID 至多一行，
    # 个数不等即说明有无效、重复或已拒绝的行。
    if len(rows) != len(body.accepted_row_ids):
        raise AppError(ErrorCode.VALIDATION, "存在无效、重复或已拒绝的 staging 行")
    _validate_publish_rows(rows)
    content_hash = _canonical_hash(
        {"manifest_hash": job.manifest_hash, "rows": [row.content_sha256 for row in rows]}
    )
    version_no = (
        db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset.id).count()
    ) + 1
    version = DatasetVersion(
        id=uuid_str(),
        dataset_id=dataset.id,
        import_id=job.id,
        version_no=version_no,
        manifest=job.manifest,
        content_sha256=content_hash,
        scorer_version="m3-initial",
        published_by=user.id,
    )
    db.add(version)
    db.flush()
    for row in rows:
        db.add(
            DatasetVersionRow(
                dataset_version_id=version.id,
                source_import_row_id=row.id,
                row_no=row.row_no,
                question=row.question,
                reference=row.reference,
                context=row.context,
                extras=row.extras or {},
                provenance=row.provenance or {},
                content_sha256=row.content_sha256,
            )
        )
    dataset.active_version_id = version.id
    dataset.status = "active"
    dataset.row_count = len(rows)
    dataset.pending_complete_count = sum(
        1 for row in rows if not row.question.strip() or not row.reference.strip()
    )
    job.status = "published"
    job.stage = "published"
    job.reviewed_by = user.id
    job.summary = {**(job.summary or {}), "published_rows": len(rows), "version_id": version.id}
    write_audit(
        db,
        request,
        user,
        "dataset_import_publish",
        "dataset_import",
        job.id,
        {"version_id": version.id, "staging_revision": job.staging_revision, "note": body.note},
    )
    db.commit()
    return {
        "id": version.id,
        "dataset_id": dataset.id,
        "version_no": version.version_no,
        "status": "active",
        "import_id": job.id,
    }
