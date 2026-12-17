"""API 与 Worker 共用的用例终态评审清理，调用方负责事务及集合锁。"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from .models import CaseReviewRequest, CaseSet, Notification, utcnow


def confirmation_expired(deadline: datetime | None, now: datetime) -> bool:
    """草稿到达确认截止时刻即失效。未设期限的草稿不限时，SQLite 无时区值按 UTC 读。"""
    if deadline is None:
        return False
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return deadline <= now


def mark_review_notice_closed(
    db: Session,
    case_set: CaseSet,
    review: CaseReviewRequest,
    reason: str,
    *,
    notice_type: str = "review_closed",
    title: str = "评审请求已关闭",
    link: str = "",
) -> None:
    """把指派给评审人的待评审通知改为已关闭/已评审，保留已读状态。

    未指派评审人或原通知缺失时直接返回，重复调用不会产生额外副作用。
    调用方负责事务与用例集/请求锁；这里只在命中时加通知行锁。
    默认参数保持原「关闭」语义（失效/撤回/终态）；评审结束时由调用方传入
    ``notice_type="review_decided"`` 与用例集链接。
    """
    if not review.assignee_id:
        return
    notices = (
        db.query(Notification)
        .filter(
            Notification.user_id == review.assignee_id,
            Notification.type == "review_requested",
            Notification.dedupe_key.like(f"review:{review.id}:%"),
        )
        .with_for_update()
        .all()
    )
    if not notices:
        return
    for notice in notices:
        notice.type = notice_type
        notice.title = title
        notice.body = f"{case_set.name}：{reason}"[:1000]
        notice.link = link[:512]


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
        mark_review_notice_closed(db, case_set, review, reason)
    if case_set.review_state == "reviewing":
        case_set.review_state = "draft"
    case_set.review_assignee_id = None
    return len(pending)
