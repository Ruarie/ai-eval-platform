"""用例评审的数据库辅助：版本快照、版本号与用户名投影（N-02）。

只被路由层与确认链路调用；不承载权限判断与 HTTP 语义。
"""

from __future__ import annotations

from typing import Any

from shared.case_review import snapshot_cases
from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import AuditLog, CaseItem, CaseReviewRequest, CaseSet, CaseSetVersion, User, utcnow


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
    }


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
    """正文修订变化时关闭旧请求，保留尚未解决的修改意见。"""
    pending = (
        db.query(CaseReviewRequest)
        .filter(CaseReviewRequest.case_set_id == case_set.id, CaseReviewRequest.status == "pending")
        .with_for_update()
        .all()
    )
    previous_state = case_set.review_state
    for review in pending:
        review.status = "cancelled"
        review.decision_note = "用例正文或列定义已变更，原评审请求失效"
        review.decided_by = user_id
        review.decided_at = utcnow()
    case_set.review_assignee_id = None
    if outstanding_requests(db, case_set.id) or case_set.review_state == "changes_requested":
        case_set.review_state = "changes_requested"
    else:
        case_set.review_state = "draft"
    if pending or previous_state == "approved":
        db.add(AuditLog(
            user_id=user_id, action="case_review_invalidated", target_type="case_set",
            target_id=case_set.id,
            detail={"revision": case_set.revision, "requests": [item.id for item in pending],
                    "previous_state": previous_state},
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
