"""API 与 Worker 共用的用例终态评审清理，调用方负责事务及集合锁。"""

from sqlalchemy.orm import Session

from .models import CaseReviewRequest, CaseSet, Notification, utcnow


def close_pending_reviews(db: Session, case_set: CaseSet, *, actor_id: str | None, reason: str) -> int:
    """关闭待审请求并更新原通知；历史结论不改写，重复调用没有额外副作用。"""
    pending = (
        db.query(CaseReviewRequest)
        .filter(CaseReviewRequest.case_set_id == case_set.id, CaseReviewRequest.status == "pending")
        .with_for_update()
        .all()
    )
    now = utcnow()
    for review in pending:
        review.status = "cancelled"
        review.decision_note = reason
        review.decided_by = actor_id
        review.decided_at = now
        if review.assignee_id:
            notice = (
                db.query(Notification)
                .filter(Notification.user_id == review.assignee_id, Notification.type == "review_requested",
                        Notification.dedupe_key == f"review:{review.id}:requested")
                .with_for_update()
                .first()
            )
            if notice:
                notice.type = "review_closed"
                notice.title = "评审请求已关闭"
                notice.body = f"{case_set.name}：{reason}"[:1000]
                notice.link = ""
    if case_set.review_state == "reviewing":
        case_set.review_state = "draft"
    case_set.review_assignee_id = None
    return len(pending)
