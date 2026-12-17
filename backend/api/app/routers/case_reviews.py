"""用例评审工作流与版本历史路由（N-02，API V2.53）。

职责：
- 人工评审请求、结论与评论；
- AI 评审历史查询（写入由 ``/ai-review`` 完成）；
- 用例集版本快照、字段级 diff 与回滚为新草稿。

权限按三端角色与资源归属判定：评论按已知角色开放，评审写入受草稿编辑权、
指派关系与禁止自审约束；已确认用例集只读，不再接受新的评审请求或版本写入。
所有写操作落 AuditLog。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi import Request as FastApiRequest
from shared.case_review import CASE_DIFF_FIELDS, diff_snapshots
from shared.case_review_terminal import confirmation_expired, mark_review_notice_closed
from shared.casegen import incomplete_case_fields
from shared.role_notifications import notify_pending_case_confirm, notify_unassigned_review
from sqlalchemy.orm import Session, defer

from ..case_review_service import (
    build_snapshot,
    confirmation_method,
    create_version,
    latest_review_request,
    outstanding_requests,
    user_names,
)
from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..models import (
    AuditLog,
    CaseItem,
    CaseReviewComment,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSet,
    CaseSetVersion,
    Notification,
    User,
    utcnow,
)
from ..notification_service import add_notification
from ..permissions import (
    ROLE_OWNER,
    can_decide_review,
    can_edit_case_set,
    can_reassign_review,
    can_withdraw_review,
    role_of,
)
from ..role_guard import enforce_or_audit, enforcement_mode
from ..schemas import (
    CaseReviewCommentIn,
    CaseReviewCommentOut,
    CaseReviewDecisionIn,
    CaseReviewReassignIn,
    CaseReviewRequestIn,
    CaseReviewRequestOut,
    CaseReviewRunOut,
    CaseReviewWithdrawIn,
    CaseReviewWorkspaceOut,
    CaseSetVersionDetailOut,
    CaseSetVersionOut,
    CaseVersionCreateIn,
    CaseVersionDiffOut,
    CaseVersionRestoreOut,
)
from ._common import client_ip

router = APIRouter(prefix="/api/case-sets", tags=["case-review"])


def _get_set(db: Session, set_id: str, *, lock: bool = False) -> CaseSet:
    """读取用例集；锁定时用于版本号与评审状态串行化。"""
    query = db.query(CaseSet).filter(
        CaseSet.id == set_id, CaseSet.deleted_at.is_(None)
    )
    if lock:
        query = query.populate_existing().with_for_update()
    case_set = query.first()
    if not case_set:
        raise AppError(ErrorCode.NOT_FOUND, "用例集不存在")
    return case_set


def _review_target(db: Session, set_id: str) -> CaseSet:
    """评审写入在集合锁内核验期限，不依赖定时清理。历史读取、已入库评论仍按原规则。"""
    case_set = _get_set(db, set_id, lock=True)
    if case_set.status == "generated" and confirmation_expired(case_set.expires_at, utcnow()):
        raise AppError(ErrorCode.VALIDATION, "用例确认已超时，请重新生成")
    return case_set


def _parse_due(value: Any) -> datetime | None:
    """把前端 ISO 字符串/日期归一为带 UTC 时区的时间；空值返回 None。"""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AppError(ErrorCode.VALIDATION, "评审截止时间格式不正确") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _require_active_user(db: Session, user_id: str) -> User:
    """评审负责人必须是正常成员，不能指向已停用账号。"""
    user = db.get(User, user_id)
    if not user or user.disabled or role_of(user) is None:
        raise AppError(ErrorCode.VALIDATION, "评审负责人不存在或已停用")
    return user


def _assert_review_window(case_set: CaseSet) -> None:
    """仅过期草稿拒绝评审写入；已确认/已废弃集合保留历史阅读与评论语义。"""
    if case_set.status != "generated":
        return
    deadline = case_set.expires_at
    if deadline and deadline.replace(tzinfo=deadline.tzinfo or UTC) <= utcnow():
        raise AppError(ErrorCode.VALIDATION, "用例确认已超时，请重新生成")


def _request_out(request: CaseReviewRequest, names: dict[str, str]) -> CaseReviewRequestOut:
    """评审请求响应；负责人/发起人名称由批量查询注入。"""
    return CaseReviewRequestOut(
        id=request.id,
        status=request.status,
        note=request.note or "",
        decision_note=request.decision_note or "",
        assignee_id=request.assignee_id,
        assignee_name=names.get(request.assignee_id or "", ""),
        due_at=request.due_at,
        created_by=request.created_by,
        created_by_name=names.get(request.created_by or "", ""),
        created_at=request.created_at,
        decided_by=request.decided_by,
        decided_at=request.decided_at,
        revision=request.revision,
        resolved_at=request.resolved_at,
        resolution_note=request.resolution_note,
    )


def _comment_out(comment: CaseReviewComment, names: dict[str, str]) -> CaseReviewCommentOut:
    """评论响应。"""
    return CaseReviewCommentOut(
        id=comment.id,
        case_item_id=comment.case_item_id,
        author_id=comment.author_id,
        author_name=names.get(comment.author_id or "", ""),
        body=comment.body,
        created_at=comment.created_at,
    )


def _run_out(run: CaseReviewRun) -> CaseReviewRunOut:
    """AI 评审历史响应。"""
    return CaseReviewRunOut(
        id=run.id,
        score=run.score,
        verdict=run.verdict,
        summary=run.summary or "",
        dimensions=run.dimensions or {},
        issues=run.issues or [],
        case_count=run.case_count,
        source_truncated=run.source_truncated,
        created_at=run.created_at,
    )


def _version_out(version: CaseSetVersion, names: dict[str, str]) -> CaseSetVersionOut:
    """版本元信息响应。"""
    return CaseSetVersionOut(
        id=version.id,
        version=version.version,
        reason=version.reason or "",
        case_count=version.case_count,
        created_by=version.created_by,
        created_by_name=names.get(version.created_by or "", ""),
        created_at=version.created_at,
    )


def _version_metadata(db: Session, set_id: str, limit: int) -> list[CaseSetVersion]:
    """列表只读元数据，禁止按版本懒加载完整用例。详情、差异与恢复仍读取快照。"""
    return (
        db.query(CaseSetVersion)
        .options(defer(CaseSetVersion.snapshot, raiseload=True))
        .filter(CaseSetVersion.case_set_id == set_id)
        .order_by(CaseSetVersion.version.desc())
        .limit(limit)
        .all()
    )


def _workspace(db: Session, case_set: CaseSet) -> CaseReviewWorkspaceOut:
    """聚合评审工作台：当前请求、评论、AI 历史与版本列表。"""
    latest = latest_review_request(db, case_set.id)
    active = (
        db.query(CaseReviewRequest)
        .filter(
            CaseReviewRequest.case_set_id == case_set.id,
            CaseReviewRequest.status == "pending",
        )
        .order_by(CaseReviewRequest.created_at.desc())
        .first()
    )
    outstanding = outstanding_requests(db, case_set.id)
    comments = (
        db.query(CaseReviewComment)
        .filter(CaseReviewComment.case_set_id == case_set.id)
        .order_by(CaseReviewComment.created_at.desc())
        .limit(200)
        .all()
    )
    runs = (
        db.query(CaseReviewRun)
        .filter(CaseReviewRun.case_set_id == case_set.id)
        .order_by(CaseReviewRun.created_at.desc())
        .limit(20)
        .all()
    )
    versions = _version_metadata(db, case_set.id, 50)
    names = user_names(
        db,
        [
            case_set.review_assignee_id,
            latest.assignee_id if latest else None,
            latest.created_by if latest else None,
            active.assignee_id if active else None,
            active.created_by if active else None,
            active.decided_by if active else None,
            latest.decided_by if latest else None,
            *(item.assignee_id for item in outstanding),
            *(item.created_by for item in outstanding),
            *(item.decided_by for item in outstanding),
            *(comment.author_id for comment in comments),
            *(version.created_by for version in versions),
        ],
    )
    state = case_set.review_state or "draft"
    # 历史通过记录缺少正文修订时只能展示为历史，不能声称当前草稿已通过。
    if (case_set.status == "generated" and state == "approved"
            and (not latest or latest.status != "approved" or latest.revision != case_set.revision)):
        state = "draft"
    return CaseReviewWorkspaceOut(
        case_set_id=case_set.id,
        revision=case_set.revision,
        review_state=state,
        confirmation_method=confirmation_method(db, case_set, latest),
        review_assignee_id=case_set.review_assignee_id,
        review_assignee_name=names.get(case_set.review_assignee_id or "", ""),
        active_request=_request_out(active, names) if active else None,
        latest_request=_request_out(latest, names) if latest else None,
        outstanding_requests=[_request_out(item, names) for item in outstanding],
        comments=[_comment_out(comment, names) for comment in comments],
        ai_runs=[_run_out(run) for run in runs],
        versions=[_version_out(version, names) for version in versions],
    )


@router.get("/{set_id}/review", response_model=CaseReviewWorkspaceOut)
def get_review_workspace(
    set_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """读取评审工作台；已确认/已废弃用例集也允许查看历史。"""
    return _workspace(db, _get_set(db, set_id))


@router.post("/{set_id}/review-requests", response_model=CaseReviewWorkspaceOut)
def create_review_request(
    set_id: str,
    body: CaseReviewRequestIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """发起人工评审；同一用例集在锁内只允许一个 pending 请求（R-BIZ-04/14）。"""
    case_set = _review_target(db, set_id)
    if case_set.status != "generated":
        raise AppError(ErrorCode.VALIDATION, "只有草稿用例集可以发起评审")
    _assert_review_window(case_set)
    if body.expected_revision != case_set.revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已更新，请刷新正文后再发起评审")
    enforce_or_audit(
        db,
        request,
        user,
        can_edit_case_set(user, case_set),
        required=ROLE_OWNER,
        action="case_review:request",
        target_type="case_set",
        target_id=case_set.id,
        message="只能对本人未入库草稿发起评审，或联系团队负责人",
    )
    active = (
        db.query(CaseReviewRequest)
        .filter(
            CaseReviewRequest.case_set_id == case_set.id,
            CaseReviewRequest.status == "pending",
        )
        .first()
    )
    if active:
        raise AppError(ErrorCode.CONCURRENCY, "已有进行中的评审，请先完成或关闭")
    raw_assignee = (body.assignee_id or "").strip()
    if enforcement_mode() == "enforce":
        # 新规则：未指定即进入「待负责人处理」；不能把自己设为评审人（自审禁令）。
        if raw_assignee == user.id:
            raise AppError(ErrorCode.VALIDATION, "不能把自己设为评审人；可留空由团队负责人处理")
        assignee_id: str | None = raw_assignee or None
    else:
        # 兼容旧客户端与 off/audit 灰度：缺省仍指派给发起人，保持既有行为。
        assignee_id = raw_assignee or user.id
    if assignee_id:
        _require_active_user(db, assignee_id)
    review = CaseReviewRequest(
        case_set_id=case_set.id,
        assignee_id=assignee_id,
        status="pending",
        note=(body.note or "").strip(),
        due_at=_parse_due(body.due_at),
        created_by=user.id,
        revision=case_set.revision,
        snapshot=build_snapshot(db, case_set),
    )
    db.add(review)
    db.flush()
    if not outstanding_requests(db, case_set.id) and case_set.review_state != "changes_requested":
        case_set.review_state = "reviewing"
    case_set.review_assignee_id = assignee_id
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_review_request",
            target_type="case_set",
            target_id=case_set.id,
            detail={"request_id": review.id, "assignee_id": assignee_id or "",
                    "due_at": str(review.due_at or ""), "revision": case_set.revision,
                    "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    if assignee_id and assignee_id != user.id:
        add_notification(
            db,
            user_id=assignee_id,
            type="review_requested",
            title="有一份用例集待评审",
            body=f"{case_set.name} 已提交评审，请在截止时间前处理。",
            link=f"/cases?set_id={case_set.id}",
            dedupe_key=f"review:{review.id}:requested",
        )
    elif assignee_id is None:
        notify_unassigned_review(db, case_set, review)
    db.commit()
    db.refresh(case_set)
    return _workspace(db, case_set)


@router.post(
    "/{set_id}/review-requests/{request_id}/reassign",
    response_model=CaseReviewWorkspaceOut,
)
def reassign_review_request(
    set_id: str,
    request_id: str,
    body: CaseReviewReassignIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """改派 pending 评审负责人；写审计并通知新旧负责人。"""
    case_set = _review_target(db, set_id)
    if case_set.status != "generated":
        raise AppError(ErrorCode.VALIDATION, "只有草稿用例集可以改派评审")
    _assert_review_window(case_set)
    if body.expected_revision != case_set.revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已更新，请刷新后再改派")
    review = (
        db.query(CaseReviewRequest)
        .filter(
            CaseReviewRequest.id == request_id,
            CaseReviewRequest.case_set_id == case_set.id,
        )
        .with_for_update()
        .first()
    )
    if not review:
        raise AppError(ErrorCode.NOT_FOUND, "评审请求不存在")
    if not can_reassign_review(user, review):
        # 改派是新增能力，不受灰度开关放宽：普通成员只能改派本人发起的 pending。
        raise AppError(
            ErrorCode.DENIED,
            "仅请求发起人或团队负责人可改派待处理评审",
            details={"scope": "role", "required_role": ROLE_OWNER},
        )
    if review.status != "pending":
        raise AppError(ErrorCode.CONCURRENCY, "评审已结束，不能改派")
    if review.revision is None or review.revision != case_set.revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例正文已变化，请重新发起评审")
    new_assignee_id = body.assignee_id.strip()
    if new_assignee_id == review.created_by:
        raise AppError(ErrorCode.VALIDATION, "不能将评审指派给请求发起人")
    _require_active_user(db, new_assignee_id)
    old_assignee_id = review.assignee_id
    if old_assignee_id == new_assignee_id:
        return _workspace(db, case_set)
    mark_review_notice_closed(
        db,
        case_set,
        review,
        "评审负责人已调整",
        notice_type="review_closed",
        title="评审请求已改派",
        link=f"/cases?set_id={case_set.id}",
    )
    if old_assignee_id is None:
        queued = (
            db.query(Notification)
            .filter(
                Notification.type == "review_unassigned",
                Notification.dedupe_key.like(f"review_unassigned:{review.id}:%"),
            )
            .with_for_update()
            .all()
        )
        for notice in queued:
            notice.type = "review_closed"
            notice.title = "未指派评审已改派"
            notice.body = f"{case_set.name} 已指派评审负责人。"
            notice.link = f"/cases?set_id={case_set.id}"
    review.assignee_id = new_assignee_id
    case_set.review_assignee_id = new_assignee_id
    add_notification(
        db,
        user_id=new_assignee_id,
        type="review_requested",
        title="有一份用例集待评审",
        body=f"{case_set.name} 已改派给你，请在截止时间前处理。",
        link=f"/cases?set_id={case_set.id}",
        dedupe_key=(
            f"review:{review.id}:reassigned:{old_assignee_id or 'none'}:{new_assignee_id}"
        ),
    )
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_review_reassign",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "request_id": review.id,
                "previous_assignee_id": old_assignee_id,
                "assignee_id": new_assignee_id,
                "revision": case_set.revision,
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _workspace(db, case_set)


def _snapshot_case_content(cases: Any) -> list[str] | None:
    """提取与顺序无关的业务内容签名；排序调整不算修改正文。"""
    if not isinstance(cases, list):
        return None
    rows: list[str] = []
    for case in cases:
        if not isinstance(case, dict):
            return None
        payload = {field: case.get(field) for field in ("id", *CASE_DIFF_FIELDS)}
        rows.append(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str))
    return sorted(rows)


def _has_review_content_change(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    """判断旧修改意见之后是否真的改了正文或列定义；仅重排不应解除阻断。"""
    if previous.get("column_schema") != current.get("column_schema"):
        return True
    before = _snapshot_case_content(previous.get("cases"))
    after = _snapshot_case_content(current.get("cases"))
    if before is not None and after is not None:
        return before != after
    # 旧/损坏快照无法规范化时退回原始比较，保守视为内容可能已变化。
    return previous.get("cases") != current.get("cases")


@router.post("/{set_id}/review-requests/{request_id}/decision", response_model=CaseReviewWorkspaceOut)
def decide_review_request(
    set_id: str,
    request_id: str,
    body: CaseReviewDecisionIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """提交评审结论；通过时自动生成版本快照，要求修改必须填原因。"""
    case_set = _review_target(db, set_id)
    if case_set.status in {"confirmed", "cancelled"}:
        raise AppError(ErrorCode.VALIDATION, "用例集已结束评审，不能再提交结论")
    review = (
        db.query(CaseReviewRequest)
        .filter(
            CaseReviewRequest.id == request_id,
            CaseReviewRequest.case_set_id == case_set.id,
        )
        .with_for_update()
        .first()
    )
    if not review:
        raise AppError(ErrorCode.NOT_FOUND, "评审请求不存在")
    enforce_or_audit(
        db,
        request,
        user,
        can_decide_review(user, review),
        required=ROLE_OWNER,
        action="case_review:decide",
        target_type="case_review_request",
        target_id=review.id,
        message=(
            "不能评审自己发起的请求"
            if review.created_by == user.id
            else "仅被指派的评审人、团队负责人或管理员可提交评审结论"
        ),
    )
    _assert_review_window(case_set)
    if review.status != "pending":
        raise AppError(ErrorCode.CONCURRENCY, "评审已结束，请刷新后查看")
    if (review.revision is None or body.expected_revision != review.revision
            or case_set.revision != review.revision):
        raise AppError(ErrorCode.CONCURRENCY, "评审内容已变化，请查看差异并重新发起评审")
    note = (body.note or "").strip()
    if body.decision == "changes_requested" and not note:
        raise AppError(ErrorCode.VALIDATION, "要求修改时必须填写原因")
    outstanding = outstanding_requests(db, case_set.id)
    if body.decision == "approved" and case_set.review_state == "changes_requested" and not outstanding:
        raise AppError(ErrorCode.VALIDATION, "历史修改意见无法核实，请先核对评审记录")
    if body.decision == "approved" and outstanding:
        current = build_snapshot(db, case_set)
        for objection in outstanding:
            previous = objection.snapshot
            # 单纯重新保存相同内容、仅调整排序或历史来源未知不能自动消除明确反对意见。
            if (objection.revision is None or not isinstance(previous, dict)
                    or case_set.revision <= objection.revision
                    or not _has_review_content_change(previous, current)):
                raise AppError(ErrorCode.VALIDATION, "仍有未解决的修改意见，请修改正文或明确撤回")
        for objection in outstanding:
            objection.resolved_at = utcnow()
            objection.resolved_by = user.id
            objection.resolution_request_id = review.id
            objection.resolution_note = "新修订评审通过"
    review.status = body.decision
    review.decision_note = note
    review.decided_by = user.id
    review.decided_at = utcnow()
    case_set.review_state = "approved" if body.decision == "approved" else "changes_requested"
    case_set.review_assignee_id = None
    # 评审已结束：同步关闭被指派人的原待评审提醒，避免通知仍指向未完成评审。
    mark_review_notice_closed(
        db,
        case_set,
        review,
        "评审已结束",
        notice_type="review_decided",
        title="用例评审已结束",
        link=f"/cases?set_id={case_set.id}",
    )
    if body.decision == "approved" and case_set.status == "generated":
        create_version(db, case_set, user_id=user.id, reason="review_approved")
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_review_decision",
            target_type="case_set",
            target_id=case_set.id,
            detail={"request_id": review.id, "decision": body.decision,
                    "revision": review.revision, "actor_role": role_of(user),
                    "resolved_requests": [item.id for item in outstanding]
                    if body.decision == "approved" else []},
            ip=client_ip(request),
        )
    )
    if review.created_by and review.created_by != user.id:
        approved = body.decision == "approved"
        add_notification(
            db,
            user_id=review.created_by,
            type="review_approved" if approved else "review_changes",
            title="用例评审已通过" if approved else "用例评审要求修改",
            body=f"{case_set.name}：{note or ('评审通过' if approved else '请按意见修改')}",
            link=f"/cases?set_id={case_set.id}",
            dedupe_key=f"review:{review.id}:decided",
        )
    db.commit()
    db.refresh(case_set)
    return _workspace(db, case_set)


@router.get("/{set_id}/review-requests/{request_id}/diff")
def diff_review_request(
    set_id: str,
    request_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """比较请求快照和当前正文；历史缺失快照时明确返回未知。"""
    case_set = _get_set(db, set_id, lock=True)
    review = db.query(CaseReviewRequest).filter(
        CaseReviewRequest.id == request_id, CaseReviewRequest.case_set_id == set_id
    ).first()
    if not review:
        raise AppError(ErrorCode.NOT_FOUND, "评审请求不存在")
    if not isinstance(review.snapshot, dict) or review.revision is None:
        return {"available": False, "base_revision": None, "current_revision": case_set.revision}
    current = build_snapshot(db, case_set)
    base = review.snapshot
    result = diff_snapshots(list(base.get("cases") or []), list(current.get("cases") or []))
    return {
        "available": True,
        "base_revision": review.revision,
        "current_revision": case_set.revision,
        "column_schema_before": base.get("column_schema") or [],
        "column_schema_after": current.get("column_schema") or [],
        **result,
    }


@router.post("/{set_id}/review-requests/{request_id}/withdraw", response_model=CaseReviewWorkspaceOut)
def withdraw_review_request(
    set_id: str,
    request_id: str,
    body: CaseReviewWithdrawIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """明确关闭待审请求或撤回未解决意见，保留原结论与撤回理由。"""
    case_set = _review_target(db, set_id)
    if case_set.status != "generated":
        raise AppError(ErrorCode.VALIDATION, "只有草稿用例集可以撤回评审")
    _assert_review_window(case_set)
    if body.expected_revision != case_set.revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已更新，请刷新后再撤回")
    reason = body.reason.strip()
    if not reason:
        raise AppError(ErrorCode.VALIDATION, "撤回时必须填写理由")
    review = db.query(CaseReviewRequest).filter(
        CaseReviewRequest.id == request_id, CaseReviewRequest.case_set_id == set_id
    ).with_for_update().first()
    if not review:
        raise AppError(ErrorCode.NOT_FOUND, "评审请求不存在")
    enforce_or_audit(
        db,
        request,
        user,
        can_withdraw_review(user, review),
        required=ROLE_OWNER,
        action="case_review:withdraw",
        target_type="case_review_request",
        target_id=review.id,
        message="无权撤回该评审请求或修改意见",
    )
    if review.status == "pending":
        review.status = "cancelled"
        review.decision_note = reason
        review.decided_by = user.id
        review.decided_at = utcnow()
        mark_review_notice_closed(db, case_set, review, reason)
        case_set.review_assignee_id = None
        if case_set.review_state != "changes_requested":
            case_set.review_state = "draft"
    elif review.status == "changes_requested" and review.resolved_at is None:
        review.resolved_at = utcnow()
        review.resolved_by = user.id
        review.resolution_note = reason
        remaining = [item for item in outstanding_requests(db, set_id) if item.id != review.id]
        if not remaining:
            active = db.query(CaseReviewRequest.id).filter(
                CaseReviewRequest.case_set_id == set_id, CaseReviewRequest.status == "pending"
            ).first()
            case_set.review_state = "reviewing" if active else "draft"
    else:
        raise AppError(ErrorCode.CONCURRENCY, "评审请求或修改意见已处理，请刷新后查看")
    db.add(AuditLog(
        user_id=user.id, action="case_review_withdraw", target_type="case_set", target_id=set_id,
        detail={"request_id": request_id, "reason": reason, "revision": case_set.revision,
                "actor_role": role_of(user)},
        ip=client_ip(request),
    ))
    db.commit()
    db.refresh(case_set)
    return _workspace(db, case_set)


@router.post("/{set_id}/comments", response_model=CaseReviewWorkspaceOut)
def add_review_comment(
    set_id: str,
    body: CaseReviewCommentIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """新增整体或行级评论；不修改用例内容与 revision。"""
    case_set = _review_target(db, set_id)
    if case_set.status == "cancelled":
        raise AppError(ErrorCode.VALIDATION, "已废弃用例集不能再评论")
    _assert_review_window(case_set)
    case_item_id = (body.case_item_id or "").strip() or None
    if case_item_id:
        item = (
            db.query(CaseItem)
            .filter(CaseItem.id == case_item_id, CaseItem.case_set_id == case_set.id)
            .first()
        )
        if not item:
            raise AppError(ErrorCode.VALIDATION, "评论关联的用例不存在")
    comment = CaseReviewComment(
        case_set_id=case_set.id,
        case_item_id=case_item_id,
        author_id=user.id,
        body=body.body.strip(),
    )
    db.add(comment)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_review_comment",
            target_type="case_set",
            target_id=case_set.id,
            detail={"comment_id": comment.id, "case_item_id": case_item_id,
                    "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _workspace(db, case_set)


@router.get("/{set_id}/ai-reviews", response_model=list[CaseReviewRunOut])
def list_ai_reviews(
    set_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """AI 评审历史；最新在前，不覆盖旧结果。"""
    _get_set(db, set_id)
    runs = (
        db.query(CaseReviewRun)
        .filter(CaseReviewRun.case_set_id == set_id)
        .order_by(CaseReviewRun.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_run_out(run) for run in runs]


@router.post("/{set_id}/versions", response_model=CaseSetVersionOut)
def create_case_version(
    set_id: str,
    body: CaseVersionCreateIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """手动创建版本快照；用于评审前留档或阶段性对比。"""
    case_set = _review_target(db, set_id)
    if case_set.status != "generated":
        raise AppError(ErrorCode.VALIDATION, "只有草稿用例集可以手动创建版本")
    _assert_review_window(case_set)
    enforce_or_audit(
        db, request, user, can_edit_case_set(user, case_set),
        required=ROLE_OWNER, action="case_review:version_create",
        target_type="case_set", target_id=case_set.id,
        message="只能对本人未入库草稿手动存版，或联系团队负责人",
    )
    if case_set.generated_count < 1:
        raise AppError(ErrorCode.VALIDATION, "空用例集不能创建版本")
    version = create_version(db, case_set, user_id=user.id, reason=body.reason or "手动存版")
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_version_create",
            target_type="case_set",
            target_id=case_set.id,
            detail={"version": version.version, "reason": version.reason, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(version)
    return _version_out(version, user_names(db, [version.created_by]))


@router.get("/{set_id}/versions", response_model=list[CaseSetVersionOut])
def list_case_versions(
    set_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """版本列表；只返回元信息，避免一次传输全部快照。"""
    _get_set(db, set_id)
    versions = _version_metadata(db, set_id, 100)
    names = user_names(db, [version.created_by for version in versions])
    return [_version_out(version, names) for version in versions]


@router.get("/{set_id}/versions/{version}/diff", response_model=CaseVersionDiffOut)
def diff_case_version(
    set_id: str,
    version: int,
    base_version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """版本字段级 diff；默认对比上一版，第一版对比空快照。"""
    _get_set(db, set_id)
    target = (
        db.query(CaseSetVersion)
        .filter(CaseSetVersion.case_set_id == set_id, CaseSetVersion.version == version)
        .first()
    )
    if not target:
        raise AppError(ErrorCode.NOT_FOUND, "版本不存在")
    base_number = base_version if base_version is not None else max(version - 1, 0)
    base_cases: list[dict[str, Any]] = []
    if base_number > 0:
        base = (
            db.query(CaseSetVersion)
            .filter(CaseSetVersion.case_set_id == set_id, CaseSetVersion.version == base_number)
            .first()
        )
        if not base:
            raise AppError(ErrorCode.NOT_FOUND, "对比版本不存在")
        base_cases = list((base.snapshot or {}).get("cases") or [])
    target_cases = list((target.snapshot or {}).get("cases") or [])
    result = diff_snapshots(base_cases, target_cases)
    return CaseVersionDiffOut(base_version=base_number, target_version=version, **result)


@router.get("/{set_id}/versions/{version}", response_model=CaseSetVersionDetailOut)
def get_case_version(
    set_id: str,
    version: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """读取版本详情与完整快照。"""
    _get_set(db, set_id)
    row = (
        db.query(CaseSetVersion)
        .filter(CaseSetVersion.case_set_id == set_id, CaseSetVersion.version == version)
        .first()
    )
    if not row:
        raise AppError(ErrorCode.NOT_FOUND, "版本不存在")
    names = user_names(db, [row.created_by])
    return CaseSetVersionDetailOut(
        **_version_out(row, names).model_dump(),
        snapshot=row.snapshot or {},
    )


@router.post("/{set_id}/versions/{version}/restore", response_model=CaseVersionRestoreOut)
def restore_case_version(
    set_id: str,
    version: int,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """以历史版本创建新草稿，不覆盖历史或当前用例集。"""
    source_set = _get_set(db, set_id)
    row = (
        db.query(CaseSetVersion)
        .filter(CaseSetVersion.case_set_id == set_id, CaseSetVersion.version == version)
        .first()
    )
    if not row:
        raise AppError(ErrorCode.NOT_FOUND, "版本不存在")
    snapshot = row.snapshot or {}
    cases = list(snapshot.get("cases") or [])
    if not cases:
        raise AppError(ErrorCode.VALIDATION, "版本快照为空，无法回滚")
    new_set = CaseSet(
        name=f"{source_set.name}（回滚 v{version}）"[:120],
        status="generated",
        generated_count=len(cases),
        confirmed_count=0,
        revision=0,
        folder_id=source_set.folder_id,
        column_schema=list(snapshot.get("column_schema") or []),
        # 原评分只属于原集合的快照，不能被修订为 0 的新集合继承。
        checks=[
            check for check in (snapshot.get("checks") or [])
            if isinstance(check, dict) and check.get("kind") != "ai_review"
        ],
        # 历史快照未存绑定字段时保留旧导航，但不会继承关系或评审来源。
        requirement_baseline_id=snapshot.get("requirement_baseline_id", source_set.requirement_baseline_id),
        created_by=user.id,
    )
    db.add(new_set)
    db.flush()
    for index, case in enumerate(cases):
        db.add(
            CaseItem(
                case_set_id=new_set.id,
                strategy=str(case.get("strategy") or "正向"),
                priority=str(case.get("priority") or "HX"),
                module=str(case.get("module") or ""),
                submodule=str(case.get("submodule") or ""),
                feature_point=str(case.get("feature_point") or ""),
                name=str(case.get("name") or "未命名用例"),
                precondition=str(case.get("precondition") or ""),
                steps=str(case.get("steps") or ""),
                expected=str(case.get("expected") or ""),
                test_type=str(case.get("test_type") or ""),
                extras=case.get("extras") or {},
                sort_order=index,
                # 与保存/导入/确认统一使用 incomplete_case_fields 的判定口径。
                pending_complete=bool(incomplete_case_fields(case)),
            )
        )
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_version_restore",
            target_type="case_set",
            target_id=new_set.id,
            detail={
                "source_set_id": source_set.id,
                "source_version": version,
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    notify_pending_case_confirm(db, new_set)
    db.commit()
    db.refresh(new_set)
    return CaseVersionRestoreOut(
        case_set_id=new_set.id,
        name=new_set.name,
        source_version=version,
    )
