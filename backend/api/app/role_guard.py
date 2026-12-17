"""三端角色收紧规则的灰度执行与 would-deny 审计（R-AUD-02、R-ROLE-02）。

- ``off``：不拦截、不记录；
- ``audit``：不拦截，写 ``role_guard_would_deny`` 审计后继续（只记元数据，
  不写请求正文/凭据），用于判断切换 ``enforce`` 前的影响面；
- ``enforce``：不满足策略统一抛 403 ``DENIED``；
- 未知取值按 ``enforce`` fail-closed。

“始终强制”的新能力（角色任命、Owner 管成员）直接使用 ``deps.require_admin``
或 ``deps.require_owner``，不经过本模块的灰度开关。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .deps import get_current_user
from .errors import AppError, ErrorCode
from .models import AuditLog, User
from .permissions import has_role, required_role_label, role_of

ENFORCEMENT_MODES = frozenset({"off", "audit", "enforce"})
WOULD_DENY_ACTION = "role_guard_would_deny"


def enforcement_mode() -> str:
    """读取灰度开关并归一；未知取值按 enforce 处理（fail-closed）。"""
    raw = str(getattr(settings, "role_enforcement_mode", "") or "").strip().lower()
    return raw if raw in ENFORCEMENT_MODES else "enforce"


def _request_ip(request: Any | None) -> str | None:
    """兼容真实 Request 与测试替身：缺 client 时返回 None。"""
    client = getattr(request, "client", None)
    return getattr(client, "host", None) if client is not None else None


def _request_meta(request: Any | None) -> tuple[str, str]:
    """提取短方法名与路径，仅用于审计，不触发属性缺失异常。"""
    if request is None:
        return "", ""
    method = str(getattr(request, "method", "") or "")
    url = getattr(request, "url", None)
    path = str(getattr(url, "path", "") or "") if url is not None else ""
    return method[:16], path[:200]


def _would_deny_row(
    request: Any | None,
    user: Any,
    *,
    required: str,
    action: str,
    target_type: str,
    target_id: str | None,
) -> AuditLog:
    """构造 would-deny 审计行：字段全部来自服务端与短白名单。"""
    method, path = _request_meta(request)
    return AuditLog(
        user_id=getattr(user, "id", None),
        action=WOULD_DENY_ACTION,
        target_type=target_type,
        target_id=str(target_id or action)[:128],
        detail={
            "action": action,
            "required_role": required,
            "actual_role": role_of(user),
            "method": method,
            "path": path,
        },
        ip=_request_ip(request),
    )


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
    """在路由处理器内执行策略：enforce 拒绝，audit 挂起审计行，off 放行。

    注意：本函数只 ``db.add`` 不提交，与处理器事务一起提交；处理器失败回滚时
    审计也回滚。需要“即使失败也留痕”的入口（dispatch 写）在上方依赖中先行提交。
    """
    if allowed:
        return
    mode = enforcement_mode()
    if mode == "enforce":
        raise AppError(
            ErrorCode.DENIED,
            message or f"需要{required_role_label(required)}权限",
            details={"scope": "role", "required_role": required},
        )
    if mode == "audit" and audit:
        db.add(
            _would_deny_row(
                request,
                user,
                required=required,
                action=action,
                target_type=target_type,
                target_id=target_id,
            )
        )


def require_role_or_audit(
    required: str, action: str, *, audit: bool = True
) -> Callable[..., User]:
    """FastAPI 依赖：按灰度模式校验角色，返回当前用户。

    - 已满足角色：直接放行，不写审计；
    - 未满足且 enforce：403 DENIED；
    - 未满足且 audit：写 ``role_guard_would_deny`` 并提交后放行；
    - 未满足且 off：放行。
    """

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> User:
        if has_role(user, required):
            return user
        mode = enforcement_mode()
        if mode == "enforce":
            raise AppError(
                ErrorCode.DENIED,
                f"需要{required_role_label(required)}权限",
                details={"scope": "role", "required_role": required},
            )
        if mode == "audit" and audit:
            db.add(
                _would_deny_row(
                    request,
                    user,
                    required=required,
                    action=action,
                    target_type="endpoint",
                    target_id=action,
                )
            )
            # 依赖先于处理器执行，此提交只含一条审计，避免处理器中途报错时丢失观察样本。
            db.commit()
        return user

    return dependency
