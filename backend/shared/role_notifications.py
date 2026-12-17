"""三端角色相关站内通知的安全投影与 best-effort 写入。

通知正文只包含资源名称、角色中文名与动作结论，不包含用例正文、需求原文、
提示词、凭据或请求参数。写入放在 savepoint 中，失败只回滚通知，不阻断主流程。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from .models import CaseReviewRequest, CaseSet, Notification, User, utcnow

logger = logging.getLogger("ai-eval.role_notifications")

ROLE_LABELS = {
    "admin": "管理员",
    "owner": "团队负责人",
    "member": "成员",
}


def _clean(value: object, limit: int) -> str:
    """限制通知字段长度并去除控制字符。"""
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    return text[:limit]


def _add_once(
    db: Session,
    *,
    user_id: str | None,
    kind: str,
    title: str,
    body: str,
    link: str,
    dedupe_key: str,
) -> Notification | None:
    """同用户同去重键只追加一条通知。"""
    if not user_id:
        return None
    exists = (
        db.query(Notification.id)
        .filter(Notification.user_id == user_id, Notification.dedupe_key == dedupe_key[:160])
        .first()
    )
    if exists:
        return None
    row = Notification(
        user_id=user_id,
        type=_clean(kind, 40) or "system",
        title=_clean(title, 120),
        body=_clean(body, 1000),
        link=_clean(link, 500),
        dedupe_key=_clean(dedupe_key, 160),
    )
    db.add(row)
    return row


def _best_effort(
    db: Session, action: Callable[[], list[Notification | None]]
) -> list[Notification]:
    """在独立 savepoint 中写通知；失败时仅记录异常类型，不向外抛出。"""
    try:
        with db.begin_nested():
            rows = action()
            db.flush()
            return [row for row in rows if row is not None]
    except Exception as exc:
        logger.warning("角色通知写入失败 type=%s", type(exc).__name__)
        return []


def governance_recipients(db: Session) -> list[str]:
    """返回活跃 Owner；没有 Owner 时回退到活跃 Admin。"""
    owners = (
        db.query(User.id)
        .filter(User.role == "owner", User.disabled.is_(False))
        .order_by(User.id)
        .all()
    )
    if owners:
        return [user_id for (user_id,) in owners]
    admins = (
        db.query(User.id)
        .filter(User.role == "admin", User.disabled.is_(False))
        .order_by(User.id)
        .all()
    )
    return [user_id for (user_id,) in admins]


def notify_pending_case_confirm(db: Session, case_set: CaseSet) -> list[Notification]:
    """新草稿进入待确认队列时通知活跃 Owner（无 Owner 时 Admin）。"""
    if (
        case_set is None
        or case_set.id is None
        or getattr(case_set, "status", None) != "generated"
        or getattr(case_set, "deleted_at", None) is not None
        or int(getattr(case_set, "generated_count", 0) or 0) < 1
    ):
        return []
    deadline = getattr(case_set, "expires_at", None)
    if isinstance(deadline, datetime):
        normalized = deadline.replace(tzinfo=UTC) if deadline.tzinfo is None else deadline
        if normalized <= utcnow():
            return []

    def write() -> list[Notification | None]:
        rows: list[Notification | None] = []
        for user_id in governance_recipients(db):
            rows.append(
                _add_once(
                    db,
                    user_id=user_id,
                    kind="pending_case_confirm",
                    title="有待确认入库的用例集",
                    body=f"《{_clean(case_set.name, 120)}》已生成，等待团队负责人确认入库。",
                    link=f"/cases?set_id={case_set.id}",
                    dedupe_key=f"pending_case:{case_set.id}:{user_id}",
                )
            )
        return rows

    return _best_effort(db, write)


def notify_unassigned_review(
    db: Session, case_set: CaseSet, review: CaseReviewRequest
) -> list[Notification]:
    """未指派评审进入待负责人队列时通知治理账号。"""
    if review is None or getattr(review, "assignee_id", None):
        return []

    def write() -> list[Notification | None]:
        rows: list[Notification | None] = []
        for user_id in governance_recipients(db):
            rows.append(
                _add_once(
                    db,
                    user_id=user_id,
                    kind="review_unassigned",
                    title="有未指派的人工评审请求",
                    body=f"《{_clean(case_set.name, 120)}》等待团队负责人指派或处理。",
                    link=f"/cases?set_id={case_set.id}",
                    dedupe_key=f"review_unassigned:{review.id}:{user_id}",
                )
            )
        return rows

    return _best_effort(db, write)


def notify_role_changed(
    db: Session,
    *,
    user_id: str,
    old_role: str,
    new_role: str,
    event_version: int | str,
) -> list[Notification]:
    """角色变更后持久化通知；目标重新登录后仍可查看。"""
    old_label = ROLE_LABELS.get(old_role, "未知角色")
    new_label = ROLE_LABELS.get(new_role, "未知角色")
    return _best_effort(
        db,
        lambda: [
            _add_once(
                db,
                user_id=user_id,
                kind="role_changed",
                title="你的账号角色已变更",
                body=f"角色已由「{old_label}」变更为「{new_label}」，请重新登录后按新角色使用。",
                link="/notifications",
                dedupe_key=f"role_changed:{user_id}:{event_version}",
            )
        ],
    )


def notify_case_set_terminal(
    db: Session,
    case_set: CaseSet,
    *,
    event: str,
    actor_id: str | None,
) -> list[Notification]:
    """确认、废弃或软删草稿后通知创建人；本人操作不重复通知。"""
    creator_id = getattr(case_set, "created_by", None)
    if not creator_id or creator_id == actor_id:
        return []
    templates: dict[str, tuple[str, str, str]] = {
        "confirmed": ("case_set_confirmed", "用例集已确认入库", "/cases?set_id={set_id}"),
        "cancelled": ("case_set_cancelled", "用例集已废弃", "/cases?set_id={set_id}"),
        "deleted": ("case_set_deleted", "用例集已删除", "/cases"),
    }
    kind, title, link_template = templates.get(event, ("case_set_updated", "用例集状态已更新", "/cases"))
    link = link_template.format(set_id=case_set.id)
    return _best_effort(
        db,
        lambda: [
            _add_once(
                db,
                user_id=creator_id,
                kind=kind,
                title=title,
                body=f"《{_clean(case_set.name, 120)}》状态已更新。",
                link=link,
                dedupe_key=f"case_set:{event}:{case_set.id}:{creator_id}",
            )
        ],
    )
