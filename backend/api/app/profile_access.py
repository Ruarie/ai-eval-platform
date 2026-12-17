"""协议档归属与可见性守卫（Q-T：Admin 仅可读他人个人模型元数据）。

约定：
- ``platform``：平台模型，所有已知角色可用；仅 admin 可改删与探活；
- ``personal``：仅属主可用、探活和改删；
- admin 可读取他人个人模型元数据用于治理观察，但不能使用、探活、编辑或删除；
- 未知角色 fail-closed，不可见资源统一 404，避免侧信道。
"""

from __future__ import annotations

from shared.profile_env import PLATFORM_MODEL_PROFILE_ID
from sqlalchemy import false, or_
from sqlalchemy.orm import Query, Session

from .errors import AppError, ErrorCode
from .models import ProtocolProfile, User
from .permissions import ROLE_MEMBER, has_role, is_admin

PLATFORM = "platform"
PERSONAL = "personal"


def profile_visibility(profile: ProtocolProfile) -> str:
    """归一未落库 ORM 实例的 None 默认值；历史行缺少字段时按平台模型处理。"""
    return getattr(profile, "visibility", None) or PLATFORM


def can_view_profile(profile: ProtocolProfile, user: User | None) -> bool:
    """视图权限：平台全员可见；个人模型属主可见；Admin 可见元数据。"""
    if not has_role(user, ROLE_MEMBER):
        return False
    if profile_visibility(profile) == PLATFORM:
        return True
    if getattr(profile, "owner_id", None) == getattr(user, "id", None):
        return True
    return is_admin(user)


def can_use_profile(profile: ProtocolProfile, user: User | None) -> bool:
    """使用/调用权限：平台全员可用；个人模型仅属主，Admin 不例外。"""
    if not has_role(user, ROLE_MEMBER):
        return False
    if profile_visibility(profile) == PLATFORM:
        return True
    return bool(
        user is not None
        and getattr(profile, "owner_id", None) == getattr(user, "id", None)
    )


def can_manage_profile(profile: ProtocolProfile, user: User | None) -> bool:
    """改删权限：内置档不可改；平台档仅 Admin；个人档仅属主。"""
    if profile.id == PLATFORM_MODEL_PROFILE_ID or not has_role(user, ROLE_MEMBER):
        return False
    if profile_visibility(profile) == PLATFORM:
        return is_admin(user)
    return bool(
        user is not None
        and getattr(profile, "owner_id", None) == getattr(user, "id", None)
    )


def can_check_profile(profile: ProtocolProfile, user: User | None) -> bool:
    """探活会读取凭据并产生外呼：平台档仅 Admin，个人档仅属主。"""
    if not has_role(user, ROLE_MEMBER):
        return False
    if profile_visibility(profile) == PLATFORM:
        return is_admin(user)
    return bool(
        user is not None
        and getattr(profile, "owner_id", None) == getattr(user, "id", None)
    )


def visible_profiles_query(db: Session, user: User) -> Query:
    """元数据列表查询：Admin 可见全部，其余仅平台档与本人模型。"""
    query = db.query(ProtocolProfile)
    if not has_role(user, ROLE_MEMBER):
        return query.filter(false())
    if is_admin(user):
        return query
    return query.filter(
        or_(
            ProtocolProfile.visibility == PLATFORM,
            ProtocolProfile.owner_id == user.id,
        )
    )


def _load_profile(db: Session, profile_id: str) -> ProtocolProfile | None:
    """优先走 Session.get；最小测试替身只实现 query 链时保持兼容。"""
    getter = getattr(db, "get", None)
    if callable(getter):
        return getter(ProtocolProfile, profile_id)
    return db.query(ProtocolProfile).filter(ProtocolProfile.id == profile_id).first()


def require_visible_profile(db: Session, profile_id: str, user: User) -> ProtocolProfile:
    """按 ID 读取可见元数据；不可见与不存在统一返回 NOT_FOUND。"""
    profile = _load_profile(db, profile_id)
    if profile is None or not can_view_profile(profile, user):
        raise AppError(ErrorCode.NOT_FOUND, "协议档不存在")
    return profile


def require_usable_profile(db: Session, profile_id: str, user: User) -> ProtocolProfile:
    """要求当前账号真正可使用该档；Admin 可看他人个人档但不能调用。"""
    profile = require_visible_profile(db, profile_id, user)
    if not can_use_profile(profile, user):
        raise AppError(ErrorCode.DENIED, "他人个人模型仅可查看元数据，不能用于会话或任务")
    return profile


def require_manageable_profile(db: Session, profile_id: str, user: User) -> ProtocolProfile:
    """按 ID 读取可改删协议档；Admin 对他人个人档无管理权。"""
    profile = require_visible_profile(db, profile_id, user)
    if not can_manage_profile(profile, user):
        raise AppError(ErrorCode.DENIED, "无权修改该协议档")
    return profile


def require_checkable_profile(db: Session, profile_id: str, user: User) -> ProtocolProfile:
    """探活/目录请求需要可用且可诊断；不能读取他人个人模型的凭据。"""
    profile = require_visible_profile(db, profile_id, user)
    if not can_check_profile(profile, user):
        raise AppError(ErrorCode.DENIED, "仅管理端平台模型或个人模型属主可执行模型检测")
    return profile


def require_profile_usable(db: Session, profile_id: str, user_id: str) -> ProtocolProfile:
    """任务/对比入口只拿到 user_id 时复核个人模型真实归属。"""
    user = db.get(User, user_id)
    if user is None:
        raise AppError(ErrorCode.UNAUTHORIZED, "用户不可用", status_code=401)
    return require_usable_profile(db, profile_id, user)


def assert_create_scope(user: User, requested: str | None) -> str:
    """创建归属收敛：Admin 可选平台/个人，其他已知角色只能创建个人模型。"""
    if requested is None:
        return PERSONAL
    if requested not in {PLATFORM, PERSONAL}:
        raise AppError(ErrorCode.VALIDATION, "协议档归属不合法")
    if requested == PLATFORM and not is_admin(user):
        raise AppError(ErrorCode.DENIED, "仅管理端可创建平台模型")
    return requested
