"""三端角色收紧规则的灰度执行、审计与拒绝计数（R-AUD-02/03、R-ROLE-02）。

- ``off``：不拦截、不记录；
- ``audit``：不拦截，best-effort 写 ``role_guard_would_deny``，仅保存安全元数据；
- ``enforce``：不满足策略统一抛 403 ``DENIED``，并按 UTC 日与路由维度聚合计数；
- 未知取值按 ``enforce`` fail-closed。

“始终强制”的新能力（角色任命、Owner 管成员）直接使用 ``deps.require_admin``
或 ``deps.require_owner``，不经过本模块的灰度开关。
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .deps import get_current_user
from .errors import AppError, ErrorCode
from .models import AuditLog, RoleDenialCounter, User, utcnow
from .permissions import has_role, required_role_label, role_of

logger = logging.getLogger("ai-eval.role_guard")

ENFORCEMENT_MODES = frozenset({"off", "audit", "enforce"})
WOULD_DENY_ACTION = "role_guard_would_deny"


def enforcement_mode() -> str:
    """读取灰度开关并归一；未知取值按 enforce 处理（fail-closed）。"""
    raw = str(getattr(settings, "role_enforcement_mode", "") or "").strip().lower()
    return raw if raw in ENFORCEMENT_MODES else "enforce"


def _request_meta(request: Any | None) -> tuple[str, str]:
    """提取 HTTP 方法与路由模板（不含查询串），用于稳定聚合与审计。"""
    if request is None:
        return "", ""
    method = str(getattr(request, "method", "") or "").strip().upper()[:16]
    scope = getattr(request, "scope", None)
    route = scope.get("route") if isinstance(scope, dict) else None
    template = getattr(route, "path", None)
    if not template:
        url = getattr(request, "url", None)
        template = getattr(url, "path", "") if url is not None else ""
    return method, str(template or "")[:255]


def _would_deny_row(
    request: Any | None,
    user: Any,
    *,
    required: str,
    target_type: str,
    target_id: str | None,
) -> AuditLog:
    """构造 would-deny 审计行；字段固定且不包含 IP、正文、查询或凭据。"""
    method, route_template = _request_meta(request)
    actor_id = getattr(user, "id", None)
    detail: dict[str, Any] = {
        "actor_id": actor_id,
        "actor_role": role_of(user) or "unknown",
        "method": method,
        "route_template": route_template,
        "resource_type": target_type,
        "required_role": required,
        "mode": "audit",
        "ts": utcnow().isoformat(),
    }
    if target_type not in {"route", "endpoint"} and target_id:
        detail["resource_id"] = str(target_id)[:128]
    return AuditLog(
        user_id=actor_id,
        action=WOULD_DENY_ACTION,
        target_type="route",
        target_id=route_template,
        detail=detail,
        ip=None,
    )


def _record_denial_counter(
    db: Session,
    request: Any | None,
    user: Any,
    required: str,
) -> None:
    """enforce 拒绝按作用域 UPSERT 计数；独立会话写入，不提交或回滚调用方事务。"""
    method, route_template = _request_meta(request)
    day = datetime.now(UTC).date()
    actor_role = role_of(user) or "unknown"
    try:
        # 独立会话避免把处理器里尚未校验完的预约回执/业务写入一并提交。
        with Session(bind=db.get_bind(), expire_on_commit=False) as counter_db:
            if counter_db.get_bind().dialect.name == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                now = utcnow()
                statement = (
                    pg_insert(RoleDenialCounter)
                    .values(
                        day=day,
                        actor_role=actor_role,
                        method=method,
                        route_template=route_template,
                        required_role=required,
                        count=1,
                        updated_at=now,
                    )
                    .on_conflict_do_update(
                        constraint="uq_role_denial_counter_scope",
                        set_={
                            "count": RoleDenialCounter.count + 1,
                            "updated_at": now,
                        },
                    )
                )
                counter_db.execute(statement)
                counter_db.commit()
                return
            row = (
                counter_db.query(RoleDenialCounter)
                .filter(
                    RoleDenialCounter.day == day,
                    RoleDenialCounter.actor_role == actor_role,
                    RoleDenialCounter.method == method,
                    RoleDenialCounter.route_template == route_template,
                    RoleDenialCounter.required_role == required,
                )
                .with_for_update()
                .first()
            )
            if row is None:
                counter_db.add(
                    RoleDenialCounter(
                        day=day,
                        actor_role=actor_role,
                        method=method,
                        route_template=route_template,
                        required_role=required,
                        count=1,
                    )
                )
            else:
                row.count = int(row.count or 0) + 1
                row.updated_at = utcnow()
            counter_db.commit()
    except Exception as exc:
        logger.warning("角色拒绝计数写入失败 type=%s", type(exc).__name__)


def _deny(
    db: Session,
    request: Any | None,
    user: Any,
    *,
    required: str,
    message: str | None,
) -> None:
    """enforce 模式写聚合计数并抛出带角色作用域的统一 403。"""
    _record_denial_counter(db, request, user, required)
    raise AppError(
        ErrorCode.DENIED,
        message or f"需要{required_role_label(required)}权限",
        details={"scope": "role", "required_role": required},
    )


def _persist_would_deny(
    db: Session,
    request: Any | None,
    user: Any,
    *,
    required: str,
    target_type: str,
    target_id: str | None,
) -> None:
    """best-effort 写入灰度审计，不提交、不回滚调用方业务事务。"""
    try:
        row = _would_deny_row(
            request,
            user,
            required=required,
            target_type=target_type,
            target_id=target_id,
        )
        with Session(bind=db.get_bind(), expire_on_commit=False) as audit_db:
            audit_db.add(row)
            audit_db.commit()
    except Exception as exc:
        logger.warning("角色灰度审计写入失败 type=%s", type(exc).__name__)


def enforce_or_audit(
    db: Session,
    request: Any | None,
    user: Any,
    allowed: bool,
    *,
    required: str,
    action: str,
    target_type: str = "endpoint",
    target_id: str | None = None,
    message: str | None = None,
    audit: bool = True,
) -> None:
    """在路由处理器内执行策略：enforce 拒绝并计数，audit 暂存审计，off 放行。"""
    _ = action
    if allowed:
        return
    mode = enforcement_mode()
    if mode == "enforce":
        _deny(db, request, user, required=required, message=message)
    if mode == "audit" and audit:
        _persist_would_deny(
            db,
            request,
            user,
            required=required,
            target_type=target_type,
            target_id=target_id,
        )


def require_role_or_audit(
    required: str, action: str, *, audit: bool = True
) -> Callable[..., User]:
    """FastAPI 依赖：按灰度模式校验角色，返回当前用户。

    已满足角色直接放行；enforce 拒绝并计数；audit 提交一条独立审计后放行，
    避免后续业务处理器回滚导致观察样本丢失。
    """

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> User:
        _ = action
        if has_role(user, required):
            return user
        mode = enforcement_mode()
        if mode == "enforce":
            _deny(db, request, user, required=required, message=None)
        if mode == "audit" and audit:
            _persist_would_deny(
                db,
                request,
                user,
                required=required,
                target_type="route",
                target_id=None,
            )
        return user

    return dependency


def role_enforcement_report(db: Session, *, row_limit: int = 10_000) -> dict[str, Any]:
    """汇总当前模式、audit 期 would-deny 与 enforce 聚合拒绝计数（Admin 专用）。"""
    from .routers._common import safe_audit_detail

    audit_total = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == WOULD_DENY_ACTION)
        .scalar()
        or 0
    )
    audit_rows = (
        db.query(AuditLog.detail, AuditLog.ts)
        .filter(AuditLog.action == WOULD_DENY_ACTION)
        .order_by(AuditLog.ts.desc(), AuditLog.id.desc())
        .limit(row_limit + 1)
        .all()
    )
    audit_truncated = len(audit_rows) > row_limit
    grouped: dict[tuple[str, str, str, str], int] = defaultdict(int)
    recent: list[dict[str, Any]] = []
    for detail, ts in audit_rows[:row_limit]:
        safe = safe_audit_detail(detail if isinstance(detail, dict) else {}, owner_safe=True)
        key = (
            str(safe.get("method") or ""),
            str(safe.get("route_template") or ""),
            str(safe.get("actor_role") or safe.get("actual_role") or "unknown"),
            str(safe.get("required_role") or ""),
        )
        grouped[key] += 1
        if len(recent) < 20:
            recent.append({**safe, "at": ts})
    audit_by_route = [
        {
            "method": method,
            "route_template": route_template,
            "actor_role": actor_role,
            "required_role": required_role,
            "count": count,
        }
        for (method, route_template, actor_role, required_role), count in sorted(
            grouped.items(), key=lambda item: (-item[1], item[0])
        )
    ]
    enforce_total = (
        db.query(func.coalesce(func.sum(RoleDenialCounter.count), 0)).scalar() or 0
    )
    counters = (
        db.query(RoleDenialCounter)
        .order_by(RoleDenialCounter.day.desc(), RoleDenialCounter.id.desc())
        .limit(2000)
        .all()
    )
    return {
        "mode": enforcement_mode(),
        "generated_at": utcnow(),
        "audit": {
            "action": WOULD_DENY_ACTION,
            "total": int(audit_total),
            "truncated": audit_truncated,
            "scanned": min(len(audit_rows), row_limit),
            "by_route": audit_by_route,
            "recent": recent,
        },
        "enforce": {
            "total": int(enforce_total),
            "truncated": len(counters) == 2000,
            "counters": [
                {
                    "day": row.day,
                    "actor_role": row.actor_role,
                    "method": row.method,
                    "route_template": row.route_template,
                    "required_role": row.required_role,
                    "count": int(row.count or 0),
                    "updated_at": row.updated_at,
                }
                for row in counters
            ],
        },
    }
