"""三端角色与资源权限的唯一事实源（Admin ⊇ Owner ⊇ User）。

R-ROLE-01/02、R-RUN-02：REST、WebSocket、Agent 工具与 Worker 只通过本模块判定；
未知角色、缺失字段与空对象一律 fail-closed（无权限）。本模块不查询数据库，
只做纯判定，便于路由、依赖与 Worker 复用及单测。
"""

from __future__ import annotations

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
    "case_review:request_own": ROLE_MEMBER,
    "case_review:request_any": ROLE_OWNER,
    "case_review:decide_any": ROLE_OWNER,
    "case_review:withdraw_any": ROLE_OWNER,
    "dispatch:read": ROLE_OWNER,
    "dispatch:write": ROLE_ADMIN,
    "mcp:read": ROLE_ADMIN,
    "kb:write": ROLE_OWNER,
    "dataset:write": ROLE_OWNER,
    "requirement:confirm": ROLE_OWNER,
    "case_asset:write": ROLE_OWNER,
    "user:manage_member": ROLE_OWNER,
    "user:manage_any": ROLE_ADMIN,
    "user:role_change": ROLE_ADMIN,
    "audit:read_team": ROLE_OWNER,
    "audit:read_all": ROLE_ADMIN,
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


def can_edit_case_set(user: Any | None, case_set: Any | None) -> bool:
    """用例集编辑判定：Owner/Admin 可编辑任意集合；User 仅本人创建的未入库草稿。

    缺少 created_by 的历史行视为无归属，User 不可写（仅 Owner/Admin 可处理）。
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


def required_role_label(required: str) -> str:
    """把最低角色需求转换为面向用户的中文说明。"""
    if required == ROLE_ADMIN:
        return "管理端账号"
    if required == ROLE_OWNER:
        return "团队负责人或管理员"
    return "登录成员"
