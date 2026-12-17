"""用例评审的数据库辅助：版本快照、版本号与用户名投影（N-02）。

只被路由层与确认链路调用；不承载权限判断与 HTTP 语义。
"""

from __future__ import annotations

from typing import Any

from shared.case_review import snapshot_cases
from shared.case_review_terminal import mark_review_notice_closed
from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import (
    AuditLog,
    CaseItem,
    CaseReviewRequest,
    CaseSet,
    CaseSetVersion,
    Task,
    User,
    utcnow,
)
from .permissions import role_of


def latest_version_number(db: Session, case_set_id: str) -> int:
    """当前用例集最大版本号；没有版本时返回 0。"""
    value = (
        db.query(func.max(CaseSetVersion.version))
        .filter(CaseSetVersion.case_set_id == case_set_id)
        .scalar()
    )
    return int(value or 0)


def build_snapshot(db: Session, case_set: CaseSet) -> dict[str, Any]:
    """读取当前用例行并生成完整快照；调用方负责事务边界。"""
    items = (
        db.query(CaseItem)
        .filter(CaseItem.case_set_id == case_set.id)
        .order_by(CaseItem.sort_order)
        .all()
    )
    return {
        "cases": snapshot_cases(items),
        "checks": list(case_set.checks or []),
        "column_schema": list(case_set.column_schema or []),
        "requirement_baseline_id": case_set.requirement_baseline_id,
    }


def restore_origin(db: Session, set_id: str) -> dict[str, Any] | None:
    """查找服务端写入的恢复回执；空回执与手工草稿分开处理。"""
    row = db.query(AuditLog.detail).filter(
        AuditLog.action == "case_set_version_restore",
        AuditLog.target_type == "case_set",
        AuditLog.target_id == set_id,
    ).order_by(AuditLog.id.desc()).first()
    if row is None:
        return None
    return row.detail if isinstance(row.detail, dict) else {}


def generation_origin(db: Session, case_set: CaseSet) -> tuple[Task | None, bool]:
    """沿真实恢复回执定位原生成任务，不把派生集合当作任务的活动草稿。"""
    from .errors import AppError, ErrorCode

    seen: set[str] = set()
    restored = False
    while case_set.id not in seen and len(seen) < 64:
        seen.add(case_set.id)
        if case_set.task_id:
            task = db.get(Task, case_set.task_id)
            if restored and (task is None or task.kind != "testcase"):
                break
            return task, restored
        origin = restore_origin(db, case_set.id)
        if origin is None:
            return None, restored
        restored = True
        source_id, version = origin.get("source_set_id"), origin.get("source_version")
        if not isinstance(source_id, str) or type(version) is not int:
            break
        snapshot_exists = db.query(CaseSetVersion.id).filter_by(
            case_set_id=source_id, version=version,
        ).first()
        source_set = db.get(CaseSet, source_id)
        if not snapshot_exists or source_set is None:
            break
        # 软删除保留审计与版本，不能把删除原集当作免除派生草稿的门禁。
        case_set = source_set
    raise AppError(ErrorCode.VALIDATION, "无法核验恢复稿的生成来源，请核对原版本后重新生成")


def current_human_approval(case_set: CaseSet, latest: CaseReviewRequest | None) -> bool:
    """只承认绑定当前修订的真实人工批准。"""
    return bool(case_set.review_state == "approved" and latest
                and latest.status == "approved" and latest.revision == case_set.revision)


def latest_review_request(db: Session, set_id: str) -> CaseReviewRequest | None:
    """按同一顺序确定确认和工作台所用的最新请求。"""
    return db.query(CaseReviewRequest).filter_by(case_set_id=set_id).order_by(
        CaseReviewRequest.created_at.desc(), CaseReviewRequest.id.desc(),
    ).first()


def confirmation_method(db: Session, case_set: CaseSet, latest: CaseReviewRequest | None) -> str | None:
    """使用新确认审计或可核验的历史批准；缺少证据时不猜测。"""
    if case_set.status != "confirmed":
        return None
    row = db.query(AuditLog.detail).filter(
        AuditLog.action == "case_set_confirm", AuditLog.target_type == "case_set",
        AuditLog.target_id == case_set.id,
    ).order_by(AuditLog.id.desc()).first()
    if row and isinstance(row.detail, dict) and row.detail.get("ok") is True:
        method = row.detail.get("confirmation_method")
        if method in ("human_review", "direct"):
            return method
    return "human_review" if current_human_approval(case_set, latest) else "unknown"


def outstanding_requests(db: Session, case_set_id: str) -> list[CaseReviewRequest]:
    """读取尚未解决的明确修改意见；调用方先持有用例集锁进行写操作。"""
    return (
        db.query(CaseReviewRequest)
        .filter(
            CaseReviewRequest.case_set_id == case_set_id,
            CaseReviewRequest.status == "changes_requested",
            CaseReviewRequest.resolved_at.is_(None),
        )
        .order_by(CaseReviewRequest.created_at, CaseReviewRequest.id)
        .all()
    )


def invalidate_review_for_edit(db: Session, case_set: CaseSet, user_id: str) -> None:
    """正文修订变化时关闭旧请求并更新原通知，保留尚未解决的修改意见。"""
    pending = (
        db.query(CaseReviewRequest)
        .filter(CaseReviewRequest.case_set_id == case_set.id, CaseReviewRequest.status == "pending")
        .with_for_update()
        .all()
    )
    previous_state = case_set.review_state
    reason = "用例正文或列定义已变更，原评审请求失效"
    for review in pending:
        review.status = "cancelled"
        review.decision_note = reason
        review.decided_by = user_id
        review.decided_at = utcnow()
        # 通知查询只在确有 pending 请求时发生，避免无通知表的最小库/无待审集合受影响。
        mark_review_notice_closed(db, case_set, review, reason)
    case_set.review_assignee_id = None
    if outstanding_requests(db, case_set.id) or case_set.review_state == "changes_requested":
        case_set.review_state = "changes_requested"
    else:
        case_set.review_state = "draft"
    if pending or previous_state == "approved":
        actor = db.get(User, user_id) if user_id else None
        db.add(AuditLog(
            user_id=user_id, action="case_review_invalidated", target_type="case_set",
            target_id=case_set.id,
            detail={"revision": case_set.revision, "requests": [item.id for item in pending],
                    "previous_state": previous_state,
                    "actor_role": role_of(actor) or "unknown"},
        ))


def create_version(
    db: Session,
    case_set: CaseSet,
    *,
    user_id: str | None,
    reason: str = "",
) -> CaseSetVersion:
    """为用例集生成下一个不可变版本；不提交事务。"""
    next_version = latest_version_number(db, case_set.id) + 1
    snapshot = build_snapshot(db, case_set)
    version = CaseSetVersion(
        case_set_id=case_set.id,
        version=next_version,
        reason=(reason or "").strip()[:200],
        case_count=len(snapshot["cases"]),
        snapshot=snapshot,
        created_by=user_id,
    )
    db.add(version)
    return version


def user_names(db: Session, user_ids: list[str | None]) -> dict[str, str]:
    """批量查询成员展示名，缺失时回退用户名；避免逐行查库。"""
    ids = {value for value in user_ids if value}
    if not ids:
        return {}
    rows = db.query(User).filter(User.id.in_(ids)).all()
    return {
        row.id: (row.display_name or row.username or row.id)
        for row in rows
    }


def now_iso() -> str:
    """统一 UTC ISO 时间，供审计/响应使用。"""
    return utcnow().isoformat()
