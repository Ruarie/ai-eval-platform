from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .db import get_db
from .errors import AppError, ErrorCode
from .models import User
from .permissions import is_admin, is_owner_or_admin, role_of
from .security import TOKEN_TYPE_ACCESS, decode_token


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """从 HttpOnly Cookie 解析当前正常成员。"""
    token = request.cookies.get("aieval_session")
    if not token:
        raise AppError(ErrorCode.UNAUTHORIZED, "没有权限做这件事", status_code=401)
    try:
        payload = decode_token(token)
    except Exception:
        raise AppError(ErrorCode.UNAUTHORIZED, "登录已过期", status_code=401) from None
    if payload.get("type") != TOKEN_TYPE_ACCESS:
        raise AppError(ErrorCode.UNAUTHORIZED, "无效令牌", status_code=401)
    # 签名合法但缺 sub 的令牌按无效处理：直接取 payload["sub"] 会抛 KeyError 变成 500。
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise AppError(ErrorCode.UNAUTHORIZED, "无效令牌", status_code=401)
    user = db.query(User).filter(User.id == subject).first()
    if not user or user.disabled or payload.get("av") != user.auth_version:
        raise AppError(ErrorCode.UNAUTHORIZED, "用户不可用", status_code=401)
    if role_of(user) is None and request.url.path != "/api/auth/me":
        # /me 必须能把未知角色安全告知前端并落到 /forbidden；其他业务一律 fail-closed。
        raise AppError(
            ErrorCode.DENIED,
            "账号角色无效，请联系管理员",
            details={"scope": "role", "required_role": "member"},
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """管理端接口守卫：仅 role=admin 的账号可访问；未知角色 fail-closed。"""
    if not is_admin(user):
        raise AppError(
            ErrorCode.DENIED,
            "仅管理端账号可执行此操作",
            details={"scope": "role", "required_role": "admin"},
        )
    return user


def require_owner(user: User = Depends(get_current_user)) -> User:
    """团队治理接口守卫：Owner 或 Admin 可访问；未知角色 fail-closed。"""
    if not is_owner_or_admin(user):
        raise AppError(
            ErrorCode.DENIED,
            "需要团队负责人或管理员权限",
            details={"scope": "role", "required_role": "owner"},
        )
    return user


def get_current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    """可选鉴权：无 Cookie 或令牌无效时返回 None，由路由按 share 等免登通道自行裁决。"""
    token = request.cookies.get("aieval_session")
    if not token:
        return None
    try:
        payload = decode_token(token)
    except Exception:
        return None
    if payload.get("type") != TOKEN_TYPE_ACCESS:
        return None
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    user = db.query(User).filter(User.id == subject).first()
    if not user or user.disabled or payload.get("av") != user.auth_version:
        return None
    return user
