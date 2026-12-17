"""三端角色与资源权限的唯一事实源（Admin ⊇ Owner ⊇ User）。

API、Worker 与测试共用本模块；REST、WebSocket、Agent 工具与 Worker 只通过这里
判定。未知角色、缺失字段与空对象一律 fail-closed（无权限）。本模块不查询
数据库，只做纯判定。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

ROLE_MEMBER = "member"   # User：成员（沿用存量 member 取值）
ROLE_OWNER = "owner"     # 团队负责人
ROLE_ADMIN = "admin"     # 管理员
ROLES: tuple[str, ...] = (ROLE_MEMBER, ROLE_OWNER, ROLE_ADMIN)
ROLE_RANK: dict[str, int] = {ROLE_MEMBER: 0, ROLE_OWNER: 1, ROLE_ADMIN: 2}

# 跨入口共享的能力码 → 最低角色（Worker 作业权限快照与路由均使用同一张表）。
PERMISSION_MIN_ROLE: dict[str, str] = {
    "case_set:edit_own": ROLE_MEMBER,
    "case_set:create": ROLE_MEMBER,
    "case_set:edit_any": ROLE_OWNER,
    "case_set:confirm": ROLE_OWNER,
    "case_set:cancel_any": ROLE_OWNER,
    "case_set:delete_any": ROLE_OWNER,
    "case_set:review": ROLE_OWNER,
    "case_review:request_own": ROLE_MEMBER,
    "case_review:request_any": ROLE_OWNER,
    "case_review:decide_any": ROLE_OWNER,
    "case_review:reassign_own": ROLE_MEMBER,
    "case_review:reassign_any": ROLE_OWNER,
    "case_review:withdraw_any": ROLE_OWNER,
    "case_folder:write": ROLE_OWNER,
    "dispatch:read": ROLE_OWNER,
    "dispatch:write": ROLE_ADMIN,
    "mcp:read": ROLE_ADMIN,
    "kb:read": ROLE_MEMBER,
    "kb:write": ROLE_OWNER,
    "dataset:read": ROLE_MEMBER,
    "dataset:write": ROLE_OWNER,
    "dataset:import": ROLE_OWNER,
    "requirement:read": ROLE_MEMBER,
    "requirement:confirm": ROLE_OWNER,
    "requirement:write": ROLE_OWNER,
    "case_asset:read": ROLE_MEMBER,
    "case_asset:write": ROLE_OWNER,
    "user:manage_member": ROLE_OWNER,
    "user:manage_any": ROLE_ADMIN,
    "user:role_change": ROLE_ADMIN,
    "audit:read_team": ROLE_OWNER,
    "audit:read_all": ROLE_ADMIN,
    "owner:workspace": ROLE_OWNER,
    "task:cancel_any": ROLE_OWNER,
}


def role_of(user: Any | None) -> str | None:
    """返回白名单内的角色；未知角色、缺失字段与空对象返回 None。"""
    role = getattr(user, "role", None)
    return role if isinstance(role, str) and role in ROLE_RANK else None


def has_role(user: Any | None, minimum: str) -> bool:
    """判断 user 是否至少具备 minimum 角色；未知角色永远 False。"""
    current = role_of(user)
    required = ROLE_RANK.get(minimum)
    if current is None or required is None:
        return False
    return ROLE_RANK[current] >= required


def has_permission(user: Any | None, permission: str) -> bool:
    """按能力码判断；未登记的能力码 fail-closed 返回 False。"""
    minimum = PERMISSION_MIN_ROLE.get(permission)
    return bool(minimum) and has_role(user, minimum)


def is_admin(user: Any | None) -> bool:
    """是否管理端账号（精确 admin；历史/未知角色按非管理员处理）。"""
    return role_of(user) == ROLE_ADMIN


def is_owner(user: Any | None) -> bool:
    """是否团队负责人（精确 owner，不含 admin）。"""
    return role_of(user) == ROLE_OWNER


def is_owner_or_admin(user: Any | None) -> bool:
    """是否至少为团队负责人（Owner 或 Admin）。"""
    return has_role(user, ROLE_OWNER)


def can_manage_account(actor: Any | None, target: Any | None) -> bool:
    """账号写判定：Admin 可管理任意账号；Owner 仅可管理 member 账号。

    是否允许操作本人由调用方按 endpoint 语义单独决定（例如角色变更禁止改自己）。
    """
    if is_admin(actor):
        return True
    return role_of(actor) == ROLE_OWNER and role_of(target) == ROLE_MEMBER


def case_set_is_editable(case_set: Any | None, *, now: datetime | None = None) -> bool:
    """用例集当前是否处于可编辑状态：generated、未软删、未超过确认期限。"""
    if case_set is None:
        return False
    if getattr(case_set, "deleted_at", None) is not None:
        return False
    if getattr(case_set, "status", None) != "generated":
        return False
    deadline = getattr(case_set, "expires_at", None)
    if deadline is None:
        return True
    if not isinstance(deadline, datetime):
        return False
    current = now or datetime.now(UTC)
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return deadline > current


def can_edit_case_set(user: Any | None, case_set: Any | None) -> bool:
    """用例集编辑判定：Owner/Admin 任意；User 仅本人创建的未入库草稿。

    缺少 created_by 的历史行视为无归属，User 不可写（仅 Owner/Admin 可处理）。
    编辑状态（过期/软删）由调用方结合 ``case_set_is_editable`` 与行锁复核。
    """
    if is_owner_or_admin(user):
        return True
    if role_of(user) != ROLE_MEMBER:
        return False
    creator = getattr(case_set, "created_by", None)
    return bool(
        creator
        and creator == getattr(user, "id", None)
        and getattr(case_set, "status", None) == "generated"
        and getattr(case_set, "deleted_at", None) is None
    )


def can_decide_review(user: Any | None, review: Any | None) -> bool:
    """评审决策（通过/要求修改）判定。

    - 任何人（含 Owner/Admin）不得决策自己发起的请求；
    - Owner/Admin 可决策他人请求（含未指派请求，即「待负责人处理」）；
    - 普通成员仅可决策明确指派给自己的请求。
    """
    if review is None or role_of(user) is None:
        return False
    actor_id = getattr(user, "id", None)
    if getattr(review, "created_by", None) == actor_id:
        return False
    if is_owner_or_admin(user):
        return True
    assignee = getattr(review, "assignee_id", None)
    return bool(assignee and assignee == actor_id)


def can_withdraw_review(user: Any | None, review: Any | None) -> bool:
    """评审撤回/关闭判定。

    - 待审请求（pending）：发起人本人或 Owner/Admin；
    - 未解决的修改意见（changes_requested）：原评审人（decided_by）或 Owner/Admin。
    发起人不能自行撤回他人提出的修改意见。
    """
    if review is None or role_of(user) is None:
        return False
    if is_owner_or_admin(user):
        return True
    actor_id = getattr(user, "id", None)
    if getattr(review, "status", None) == "pending":
        return getattr(review, "created_by", None) == actor_id
    return getattr(review, "decided_by", None) == actor_id


def can_reassign_review(user: Any | None, review: Any | None) -> bool:
    """评审改派：仅 pending 请求的发起人本人或 Owner/Admin。"""
    if review is None or role_of(user) is None:
        return False
    if getattr(review, "status", None) != "pending":
        return False
    if is_owner_or_admin(user):
        return True
    return getattr(review, "created_by", None) == getattr(user, "id", None)


def can_cancel_task(user: Any | None, task: Any | None) -> bool:
    """取消任务：任务创建者本人，或 Owner/Admin（R-BIZ-10 / Q-D 草案默认）。"""
    if task is None or user is None:
        return False
    if getattr(task, "created_by", None) == getattr(user, "id", None):
        return True
    return is_owner_or_admin(user)


def can_manage_baseline(user: Any | None, baseline: Any | None) -> bool:
    """需求基线草稿校对：Owner/Admin 任意；User 仅本人创建的 draft 基线。"""
    if baseline is None or role_of(user) is None:
        return False
    if is_owner_or_admin(user):
        return True
    return bool(
        role_of(user) == ROLE_MEMBER
        and getattr(baseline, "status", None) == "draft"
        and getattr(baseline, "created_by", None) == getattr(user, "id", None)
    )


def can_manage_catalog_submission(user: Any | None, submitted_by: str | None) -> bool:
    """数据集目录草稿/提报维护：Owner/Admin 或提报人本人（Q-A 方案 B 默认）。"""
    if role_of(user) is None:
        return False
    return is_owner_or_admin(user) or submitted_by == getattr(user, "id", None)


def can_view_trace(session: Any | None, user: Any | None) -> bool:
    """轨迹可见性：私有会话仅属主；team 会话所有可见成员；Admin 无私有会话例外。"""
    if session is None or role_of(user) is None:
        return False
    if getattr(session, "deleted_at", None) is not None:
        return False
    owner_id = getattr(session, "user_id", None)
    if owner_id == getattr(user, "id", None):
        return True
    return getattr(session, "visibility", "private") == "team"


def can_view_task_source(task: Any | None, user: Any | None) -> bool:
    """任务来源原文可见性：任务创建者始终可见；其他成员仅当来源会话对其可见。

    「来源会话可见」由调用方在 DB 上判定后以 ``session_visible`` 参数传入；
    本函数只处理创建人判断。
    """
    if task is None or user is None:
        return False
    return getattr(task, "created_by", None) == getattr(user, "id", None)


def required_role_label(required: str) -> str:
    """把最低角色需求转换为面向用户的中文说明。"""
    if required == ROLE_ADMIN:
        return "管理端账号"
    if required == ROLE_OWNER:
        return "团队负责人或管理员"
    return "登录成员"
