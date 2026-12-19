"""外部试点工作台：成员反馈与管理员只读聚合。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user, require_admin
from ..errors import AppError, ErrorCode
from ..models import CaseSet, PilotFeedback, User
from ..schemas import (
    PilotFeedbackIn,
    PilotFeedbackOut,
    PilotFeedbackSummaryOut,
    PilotValueCountOut,
)
from ._common import write_audit

router = APIRouter(prefix="/api/pilot", tags=["pilot"])

# 聚合顺序固定，避免数据库分组顺序变化造成页面抖动。
_VALUE_ORDER = ("generation", "review", "traceability", "export", "setup", "other")


def _feedback_out(row: PilotFeedback, username: str) -> PilotFeedbackOut:
    """把数据库行与成员账号名投影为公开安全响应。"""
    return PilotFeedbackOut(
        id=row.id,
        user_id=row.user_id,
        username=username,
        overall_rating=row.overall_rating,
        completed_without_help=row.completed_without_help,
        minutes_spent=row.minutes_spent,
        most_valuable=row.most_valuable,
        would_recommend=row.would_recommend,
        pain_point=row.pain_point,
        allow_follow_up=row.allow_follow_up,
        case_set_id=row.case_set_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/feedback/mine", response_model=PilotFeedbackOut | None, summary="读取本人试点反馈")
def get_my_pilot_feedback(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PilotFeedbackOut | None:
    """只返回当前登录成员自己的反馈；从未提交时返回 null。"""
    row = db.query(PilotFeedback).filter(PilotFeedback.user_id == user.id).first()
    return _feedback_out(row, user.username) if row else None


@router.post("/feedback", response_model=PilotFeedbackOut, summary="提交或更新本人试点反馈")
def save_my_pilot_feedback(
    body: PilotFeedbackIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PilotFeedbackOut:
    """同一成员复提更新原行，不制造重复反馈；自由文本不进入审计明细。"""
    if body.case_set_id:
        case_set = db.get(CaseSet, body.case_set_id)
        if case_set is None or case_set.deleted_at is not None:
            raise AppError(ErrorCode.NOT_FOUND, "关联的用例集不存在")

    # PostgreSQL 下先锁成员行，串行化同一成员的并发首提，避免唯一键竞争。
    db.query(User.id).filter(User.id == user.id).with_for_update().scalar()
    row = db.query(PilotFeedback).filter(PilotFeedback.user_id == user.id).first()
    created = row is None
    if row is None:
        row = PilotFeedback(user_id=user.id)
        db.add(row)

    row.overall_rating = body.overall_rating
    row.completed_without_help = body.completed_without_help
    row.minutes_spent = body.minutes_spent
    row.most_valuable = body.most_valuable
    row.would_recommend = body.would_recommend
    row.pain_point = body.pain_point
    row.allow_follow_up = body.allow_follow_up
    row.case_set_id = body.case_set_id
    db.flush()

    write_audit(
        db,
        request,
        user,
        "pilot_feedback_submit",
        "pilot_feedback",
        row.id,
        {
            "created": created,
            "overall_rating": body.overall_rating,
            "completed_without_help": body.completed_without_help,
            "minutes_spent": body.minutes_spent,
            "most_valuable": body.most_valuable,
            "would_recommend": body.would_recommend,
        },
    )
    db.commit()
    db.refresh(row)
    return _feedback_out(row, user.username)


@router.get(
    "/feedback/summary",
    response_model=PilotFeedbackSummaryOut,
    summary="试点反馈聚合",
)
def get_pilot_feedback_summary(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> PilotFeedbackSummaryOut:
    """管理员读取聚合与最近 20 条反馈；空库时比率返回 null。"""
    count_expr = func.count(PilotFeedback.id)
    complete_expr = func.sum(
        case((PilotFeedback.completed_without_help.is_(True), 1), else_=0)
    )
    recommend_expr = func.sum(
        case((PilotFeedback.would_recommend.is_(True), 1), else_=0)
    )
    total, avg_rating, avg_minutes, complete_count, recommend_count = (
        db.query(
            count_expr,
            func.avg(PilotFeedback.overall_rating),
            func.avg(PilotFeedback.minutes_spent),
            complete_expr,
            recommend_expr,
        ).one()
    )
    total = int(total or 0)

    grouped = dict(
        db.query(PilotFeedback.most_valuable, count_expr)
        .group_by(PilotFeedback.most_valuable)
        .all()
    )
    by_valuable = [
        PilotValueCountOut(value=value, count=int(grouped.get(value, 0)))
        for value in _VALUE_ORDER
    ]
    recent_rows = (
        db.query(PilotFeedback, User.username)
        .join(User, User.id == PilotFeedback.user_id)
        .order_by(PilotFeedback.updated_at.desc(), PilotFeedback.id.desc())
        .limit(20)
        .all()
    )
    return PilotFeedbackSummaryOut(
        total=total,
        average_rating=round(float(avg_rating), 2) if avg_rating is not None else None,
        independent_completion_rate=(
            round(float(complete_count or 0) / total, 4) if total else None
        ),
        recommend_rate=(
            round(float(recommend_count or 0) / total, 4) if total else None
        ),
        average_minutes=round(float(avg_minutes), 1) if avg_minutes is not None else None,
        by_valuable=by_valuable,
        recent=[_feedback_out(row, username) for row, username in recent_rows],
    )
