"""团队负责人（Owner）工作台只读接口。

仅 Owner 与管理端可访问，不复用 `/api/admin/*`；不返回用例正文、需求原文、
提示词或凭据。待确认队列的入库门禁复用确认入库同一组质量/评审校验函数，
只输出安全 code 与 message。
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..audit_scope import owner_audit_condition
from ..case_review_service import generation_origin, outstanding_requests
from ..db import get_db
from ..deps import require_owner
from ..errors import AppError, ErrorCode
from ..models import AuditLog, CaseItem, CaseReviewRequest, CaseReviewRun, CaseSet, Task, User
from ._common import safe_audit_detail
from .cases import (
    _active_ai_review,
    _case_creator_names,
    _require_case_quality,
    _require_p0_waiver,
    _review_checks,
)
from .usage import usage_summary
from .users import _parse_bound

router = APIRouter(prefix="/api/owner", tags=["owner"])

# 概览窗口聚合上限：超过后标记 truncated，与质量看板同一保护尺度。
_CASEGEN_WINDOW_LIMIT = 1000

def _utc(value: datetime | None) -> datetime | None:
    """把数据库读出的时间统一为 UTC aware；缺失返回 None。"""
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _day_start(now: datetime, days: int) -> datetime:
    """与用量/质量看板一致的 UTC 自然日窗口起点。"""
    start_day = (now - timedelta(days=days - 1)).date()
    return datetime.combine(start_day, time.min, tzinfo=UTC)


def _casegen_window(db: Session, now: datetime, days: int) -> dict:
    """按用例生成任务统计近 N 天生成与确认数；口径对齐 /api/metrics/casegen。"""
    start_at = _day_start(now, days)
    base = db.query(Task).filter(Task.kind == "testcase", Task.created_at >= start_at)
    matched = base.with_entities(func.count(Task.id)).scalar() or 0
    rows = (
        base.with_entities(Task.id, Task.result)
        .order_by(Task.created_at.desc())
        .limit(_CASEGEN_WINDOW_LIMIT)
        .all()
    )
    task_ids = [task_id for task_id, _result in rows]
    set_map: dict[str, tuple[int, int]] = {}
    if task_ids:
        sets = (
            db.query(CaseSet.task_id, CaseSet.generated_count, CaseSet.confirmed_count)
            .filter(CaseSet.task_id.in_(task_ids), CaseSet.deleted_at.is_(None))
            .all()
        )
        for task_id, generated_count, confirmed_count in sets:
            if task_id:
                set_map[task_id] = (int(generated_count or 0), int(confirmed_count or 0))
    generated = confirmed = 0
    for task_id, result in rows:
        result_dict = result if isinstance(result, dict) else {}
        set_generated, set_confirmed = set_map.get(task_id, (0, 0))
        generated += int(result_dict.get("generated_count") or set_generated or 0)
        confirmed += set_confirmed
    return {
        "generated": generated,
        "confirmed": confirmed,
        # 与 PRD D-03 对齐：该值是入库/生成比，允许超过 100%，不冒充候选逐条采纳率。
        "confirmed_ratio": round(confirmed / generated, 4) if generated else 0.0,
        "truncated": matched > _CASEGEN_WINDOW_LIMIT,
    }


def _usage_window(summary: Any) -> dict:
    """把用量汇总裁剪为概览需要的聚合数字，不带会话标题与模型明细。"""
    return {
        "calls": summary.calls,
        "prompt_tokens": summary.prompt_tokens,
        "completion_tokens": summary.completion_tokens,
        "total_tokens": summary.total_tokens,
        "truncated": summary.truncated,
    }


def _pending_item(
    db: Session, case_set: CaseSet, names: dict[str, str], viewer: User, now: datetime
) -> dict:
    """构造待确认队列条目；gate 复用确认入库同一校验函数，只输出安全文案。"""
    reviews = _review_checks(db, case_set)
    has_history = (
        db.query(CaseReviewRun.id).filter(CaseReviewRun.case_set_id == case_set.id).first()
        is not None
    )
    active = _active_ai_review(db, case_set.id, case_set.revision)
    case_count = (
        db.query(func.count(CaseItem.id))
        .filter(CaseItem.case_set_id == case_set.id)
        .scalar()
        or 0
    )
    current = reviews[-1] if reviews else {}
    if active is not None:
        ai_state = "in_progress"
    elif not reviews:
        ai_state = "stale" if has_history else "missing"
    else:
        invalid = (
            current.get("case_set_id", case_set.id) != case_set.id
            or type(current.get("revision")) is not int
            or current.get("revision") != case_set.revision
            or type(current.get("case_count")) is not int
            or current.get("case_count") != case_count
        )
        ai_state = "stale" if invalid else "valid"
    raw_score = current.get("score")
    score = (
        raw_score
        if isinstance(raw_score, int | float) and not isinstance(raw_score, bool)
        else None
    )
    revision = current.get("revision") if type(current.get("revision")) is int else None
    scored_at = current.get("reviewed_at") if isinstance(current.get("reviewed_at"), str) else None

    deadline = _utc(case_set.expires_at)
    expired = deadline is not None and deadline <= now
    reasons: list[dict[str, str]] = []
    if expired:
        reasons.append({"code": "expired", "message": "确认已超时，草稿不可再确认入库"})
    if active is not None:
        reasons.append(
            {
                "code": "ai_review_in_progress",
                "message": "当前修订的 AI 评审正在进行，请完成后再确认入库",
            }
        )
    outstanding = outstanding_requests(db, case_set.id)
    pending_requests = (
        db.query(func.count(CaseReviewRequest.id))
        .filter(
            CaseReviewRequest.case_set_id == case_set.id,
            CaseReviewRequest.status == "pending",
        )
        .scalar()
        or 0
    )
    if case_set.review_state == "changes_requested" or outstanding:
        reasons.append(
            {
                "code": "human_review_changes_requested",
                "message": "评审要求修改，请先处理评审意见或重新发起评审",
            }
        )
    if pending_requests:
        reasons.append(
            {
                "code": "human_review_pending",
                "message": "人工评审仍在进行，请先完成评审或明确关闭请求",
            }
        )
    quality_task, _restored = generation_origin(db, case_set)
    try:
        _require_case_quality(db, case_set, quality_task)
    except AppError as exc:
        reasons.append({"code": "quality_blocked", "message": exc.message})
    try:
        _require_p0_waiver(db, case_set, viewer.id, case_set.p0_waiver_reason)
    except AppError as exc:
        reasons.append({"code": "p0_waiver_required", "message": exc.message})
    return {
        "id": case_set.id,
        "name": case_set.name,
        "created_by": case_set.created_by,
        "created_by_name": names.get(case_set.created_by or "", "已删除账号"),
        "updated_at": case_set.updated_at,
        "case_count": int(case_count),
        "revision": case_set.revision,
        "status": case_set.status,
        "expires_at": case_set.expires_at,
        "expired": expired,
        "task_id": case_set.task_id,
        "ai_review": {
            "state": ai_state,
            "score": score,
            "revision": revision,
            "scored_at": scored_at,
        },
        "human_review_state": case_set.review_state,
        "outstanding_requests": len(outstanding),
        "pending_review_requests": int(pending_requests),
        "gate": {"blocked": bool(reasons), "reasons": reasons},
    }


@router.get("/overview", summary="Owner 团队概览")
def owner_overview(
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
) -> dict:
    """聚合待确认草稿、待处理评审、近 7/30 天生成与用量、成员数。"""
    now = datetime.now(UTC)
    generated_sets = (
        db.query(CaseSet.expires_at)
        .filter(CaseSet.status == "generated", CaseSet.deleted_at.is_(None))
        .all()
    )
    pending_case_sets = 0
    expired_case_sets = 0
    for (expires_at,) in generated_sets:
        deadline = _utc(expires_at)
        if deadline is not None and deadline <= now:
            expired_case_sets += 1
        else:
            pending_case_sets += 1
    review_rows = (
        db.query(CaseReviewRequest.assignee_id)
        .join(CaseSet, CaseSet.id == CaseReviewRequest.case_set_id)
        .filter(CaseReviewRequest.status == "pending", CaseSet.deleted_at.is_(None))
        .all()
    )
    unassigned_reviews = sum(1 for (assignee_id,) in review_rows if not assignee_id)
    outstanding_reviews = (
        db.query(func.count(CaseReviewRequest.id))
        .join(CaseSet, CaseSet.id == CaseReviewRequest.case_set_id)
        .filter(
            CaseReviewRequest.status == "changes_requested",
            CaseReviewRequest.resolved_at.is_(None),
            CaseSet.deleted_at.is_(None),
        )
        .scalar()
        or 0
    )
    member_rows = db.query(User.disabled, func.count(User.id)).group_by(User.disabled).all()
    active_members = sum(int(count) for disabled, count in member_rows if not disabled)
    disabled_members = sum(int(count) for disabled, count in member_rows if disabled)
    usage_7 = usage_summary(days=7, db=db, user=user)
    usage_30 = usage_summary(days=30, db=db, user=user)
    casegen_7 = _casegen_window(db, now, 7)
    casegen_30 = _casegen_window(db, now, 30)
    return {
        "generated_at": now,
        "pending_case_sets": pending_case_sets,
        "expired_case_sets": expired_case_sets,
        "pending_reviews": len(review_rows),
        "unassigned_reviews": unassigned_reviews,
        "outstanding_reviews": int(outstanding_reviews),
        "casegen": {"7d": casegen_7, "30d": casegen_30},
        "usage": {"7d": _usage_window(usage_7), "30d": _usage_window(usage_30)},
        "members": {
            "active": active_members,
            "disabled": disabled_members,
            "total": active_members + disabled_members,
        },
        "truncated": bool(
            casegen_7["truncated"]
            or casegen_30["truncated"]
            or usage_7.truncated
            or usage_30.truncated
        ),
    }


@router.get("/pending-case-sets", summary="待确认入库用例集队列")
def owner_pending_case_sets(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    created_by: str | None = Query(default=None, max_length=128),
    review_state: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    include_expired: bool = Query(default=True),
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
) -> dict:
    """分页列出待确认草稿；不返回用例正文或需求原文。"""
    if review_state is not None and review_state not in {
        "draft",
        "reviewing",
        "approved",
        "changes_requested",
    }:
        raise AppError(ErrorCode.VALIDATION, "review_state 过滤值不合法")
    now = datetime.now(UTC)
    filters = [CaseSet.status == "generated", CaseSet.deleted_at.is_(None)]
    if created_by and created_by.strip():
        filters.append(CaseSet.created_by == created_by.strip())
    if review_state is not None:
        filters.append(CaseSet.review_state == review_state)
    if q and q.strip():
        filters.append(CaseSet.name.ilike(f"%{q.strip()}%"))
    if not include_expired:
        filters.append(or_(CaseSet.expires_at.is_(None), CaseSet.expires_at > now))
    total = db.query(func.count(CaseSet.id)).filter(*filters).scalar() or 0
    rows = (
        db.query(CaseSet)
        .filter(*filters)
        .order_by(CaseSet.updated_at.desc(), CaseSet.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    names = _case_creator_names(db, rows)
    return {
        "items": [_pending_item(db, row, names, user, now) for row in rows],
        "total": int(total),
        "offset": offset,
        "limit": limit,
        "truncated": int(total) > offset + len(rows),
        "generated_at": now,
    }


@router.get("/review-requests", summary="Owner 待处理评审请求队列")
def owner_review_requests(
    status: str = Query(default="pending"),
    unassigned: bool | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
) -> dict:
    """按状态列出未删除用例集的人工评审请求，供 Owner 处理未指派请求。"""
    if status not in {"pending", "approved", "changes_requested", "cancelled"}:
        raise AppError(ErrorCode.VALIDATION, "status 过滤值不合法")
    query = (
        db.query(CaseReviewRequest, CaseSet.name)
        .join(CaseSet, CaseSet.id == CaseReviewRequest.case_set_id)
        .filter(CaseSet.deleted_at.is_(None), CaseReviewRequest.status == status)
    )
    if unassigned is True:
        query = query.filter(CaseReviewRequest.assignee_id.is_(None))
    elif unassigned is False:
        query = query.filter(CaseReviewRequest.assignee_id.is_not(None))
    total = query.with_entities(func.count(CaseReviewRequest.id)).scalar() or 0
    rows = (
        query.order_by(CaseReviewRequest.created_at.desc(), CaseReviewRequest.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    user_ids = {
        value
        for request, _name in rows
        for value in (request.created_by, request.assignee_id, request.decided_by)
        if value
    }
    users = db.query(User.id, User.username).filter(User.id.in_(user_ids)).all() if user_ids else []
    names = {user_id: username for user_id, username in users}
    items = [
        {
            "id": request.id,
            "case_set_id": request.case_set_id,
            "case_set_name": case_set_name,
            "created_by": request.created_by,
            "created_by_name": names.get(request.created_by or "", "已删除账号"),
            "assignee_id": request.assignee_id,
            "assignee_name": names.get(request.assignee_id or "", "") or None,
            "status": request.status,
            "revision": request.revision,
            "due_at": request.due_at,
            "created_at": request.created_at,
            "decided_by": request.decided_by,
            "decided_by_name": names.get(request.decided_by or "", "") or None,
            "decided_at": request.decided_at,
            "resolved_at": request.resolved_at,
        }
        for request, case_set_name in rows
    ]
    return {
        "items": items,
        "total": int(total),
        "offset": offset,
        "limit": limit,
        "truncated": int(total) > offset + len(rows),
    }


@router.get("/audit-actions", summary="Owner 可查看的审计动作目录")
def owner_audit_actions(
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
) -> dict:
    """只统计 Owner 白名单内的审计动作，不泄露平台级动作是否存在。"""
    _ = user
    rows = (
        db.query(AuditLog.action, func.count(AuditLog.id))
        .filter(owner_audit_condition())
        .group_by(AuditLog.action)
        .order_by(func.count(AuditLog.id).desc(), AuditLog.action.asc())
        .all()
    )
    return {
        "items": [
            {"action": action, "count": int(count)}
            for action, count in rows
            if action
        ]
    }


@router.get("/audit-logs", summary="Owner 业务与成员审计子集")
def owner_audit_logs(
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    action: str | None = Query(default=None, max_length=64),
    target_id: str | None = Query(default=None, max_length=64),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
) -> dict:
    """白名单、脱敏、无 IP 的 Owner 审计分页查询（R-OWNER-05）。"""
    _ = user
    conditions = [owner_audit_condition(action)]
    from_bound = _parse_bound(from_ts, "from", None)
    to_bound = _parse_bound(to_ts, "to", None)
    if from_bound is not None:
        conditions.append(AuditLog.ts >= from_bound)
    if to_bound is not None:
        conditions.append(AuditLog.ts < to_bound)
    if target_id:
        conditions.append(AuditLog.target_id.contains(target_id, autoescape=True))
    total = db.query(func.count(AuditLog.id)).filter(*conditions).scalar() or 0
    rows = (
        db.query(AuditLog, User.username, User.display_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .filter(*conditions)
        .order_by(AuditLog.ts.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    items = []
    for row, username, display in rows:
        detail = safe_audit_detail(row.detail, owner_safe=True)
        actor_role = str(detail.get("actor_role") or detail.get("actual_role") or "unknown")
        detail["actor_role"] = actor_role
        items.append(
            {
                "id": row.id,
                "at": row.ts,
                "actor_id": row.user_id,
                "actor_name": display or username or "",
                "actor_role": actor_role,
                "action": row.action,
                "target": {"type": row.target_type, "id": row.target_id},
                "detail": detail,
            }
        )
    return {"items": items, "total": int(total)}
