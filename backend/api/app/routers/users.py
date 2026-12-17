"""成员账号与审计查询接口。"""

import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from shared.role_notifications import notify_role_changed
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit_scope import owner_audit_condition
from ..db import get_db
from ..deps import get_current_user, require_admin, require_owner
from ..errors import AppError, ErrorCode
from ..models import AuditLog, Task, User
from ..permissions import (
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    can_manage_account,
    is_admin,
    role_of,
)
from ..schemas import (
    ResetPasswordRequest,
    UserCreate,
    UserOut,
    UserRoleUpdate,
    UserStatusUpdate,
    UserUpdate,
)
from ..security import hash_password, verify_password
from ..session_connections import SESSION_CONNECTION_HUB
from ._common import client_ip, safe_audit_detail

router = APIRouter(prefix="/api/users", tags=["users"])


def _validate_password(password: str) -> None:
    """执行 PRD 规定的至少八位且包含字母和数字的密码校验。"""
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AppError(ErrorCode.VALIDATION, "密码至少 8 位且包含字母和数字")


def _serialize_directory_user(row: User, viewer: User | None) -> dict:
    """序列化成员目录行，并按三端角色收敛邮箱与最近登录信息（R-ROLE-07 / Q-E）。

    - Admin 与本人：返回全部实际值；
    - Owner 查看他人：保留 email 与 last_login_at，last_login_ip 置 null；
    - User（及其他/未知角色）查看他人：三字段均为 null，保留键名。
    任何裁剪都只把值置 null，不删键，避免破坏旧客户端。
    """
    data = UserOut.model_validate(row).model_dump(mode="json")
    viewer_role = role_of(viewer)
    is_self = viewer is not None and row.id == getattr(viewer, "id", None)
    if viewer_role == ROLE_ADMIN or is_self:
        return data
    if viewer_role == ROLE_OWNER:
        data["last_login_ip"] = None
        return data
    data["email"] = None
    data["last_login_at"] = None
    data["last_login_ip"] = None
    return data


def _assert_account_manageable(actor: User, target: User) -> None:
    """账号写操作目标校验：Owner 只能管理 member；Admin 可管理任意账号。"""
    if not can_manage_account(actor, target):
        raise AppError(ErrorCode.DENIED, "团队负责人只能管理成员账号")


@router.get("")
def list_users(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按 API §1.1 统一分页约定列出成员账号（offset 默认 0，limit 默认 50）。"""
    query = db.query(User)
    total = query.count()
    rows = query.order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(limit).all()
    return {"items": [_serialize_directory_user(row, user) for row in rows], "total": total}


@router.post("", response_model=UserOut, status_code=201)
def create_user(
    body: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """创建成员账号（R-ROLE-03）：Admin 可指定任意角色；Owner 仅能创建 member。"""
    if body.role != ROLE_MEMBER and not is_admin(user):
        raise AppError(ErrorCode.DENIED, "团队负责人只能创建成员账号")
    _validate_password(body.password)
    member = User(
        username=body.username.strip(),
        display_name=body.display_name.strip() if body.display_name else None,
        email=body.email.strip().lower() if body.email else None,
        password_hash=hash_password(body.password),
        role=body.role,
        # V1.83 起机制废除：忽略请求字段，开户一律不强制首次改密。
        must_change_password=False,
    )
    db.add(member)
    try:
        # 先 flush 取得主键，审计 target_id 才不会为空。
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(ErrorCode.VALIDATION, "用户名或邮箱已存在") from None
    db.add(
        AuditLog(
            user_id=user.id,
            action="user_create",
            target_type="user",
            target_id=member.id,
            detail={
                "username": member.username,
                "role": member.role,
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(ErrorCode.VALIDATION, "用户名或邮箱已存在") from None
    db.refresh(member)
    return member


def _parse_bound(value: str | None, name: str, default: datetime | None) -> datetime | None:
    """解析 ISO 8601 时间边界，非法输入按 VALIDATION 拒绝并补 UTC 时区；缺省返回 default。"""
    if not value:
        return default
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise AppError(ErrorCode.VALIDATION, f"{name} 不是合法的 ISO 8601 时间") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


@router.get("/activity-summary")
def activity_summary(
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """按 [from, to) 区间聚合成员活跃 KPI 与逐小时登录桶（API §3.3）。

    缺省区间为最近 24 小时；成功登录与 login_failed 都来自审计日志。
    Admin 查看全部账号；Owner 仅统计 member 账号范围（R-ROLE-05/B-56）。
    shared_reports 待报告分享域落地后接入，当前如实返回 0。
    """
    to_bound = _parse_bound(to_ts, "to", datetime.now(UTC))
    from_bound = _parse_bound(from_ts, "from", to_bound - timedelta(hours=24))
    if from_bound >= to_bound:
        raise AppError(ErrorCode.VALIDATION, "from 必须早于 to")
    # 逐小时桶的硬上限：过大的区间会构造百万级桶并拖垮 API 进程。
    if to_bound - from_bound > timedelta(days=92):
        raise AppError(ErrorCode.VALIDATION, "活动统计区间最多 92 天")

    # Owner 只能看 member 范围；Admin 不加角色过滤（未知/历史角色仅 Admin 可见）。
    scope = () if is_admin(user) else (User.role == ROLE_MEMBER,)

    login_query = db.query(AuditLog.user_id, AuditLog.ts)
    if scope:
        login_query = login_query.join(User, User.id == AuditLog.user_id)
    login_rows = login_query.filter(
        AuditLog.action == "login",
        AuditLog.ts >= from_bound,
        AuditLog.ts < to_bound,
        *scope,
    ).all()
    active_members = len({uid for uid, _ in login_rows if uid})
    # 失败次数单独计数：不进入成功登录桶，供账号页替换原先写死的拦截数。
    failed_query = db.query(func.count(AuditLog.id)).select_from(AuditLog)
    if scope:
        failed_query = failed_query.join(User, User.id == AuditLog.user_id)
    login_failed = failed_query.filter(
        AuditLog.action == "login_failed",
        AuditLog.ts >= from_bound,
        AuditLog.ts < to_bound,
        *scope,
    ).scalar() or 0

    # 逐小时成功登录桶：内部键对齐整点，响应 ts 写成契约要求的 UTC ISO。
    buckets: dict[str, int] = {}
    cursor = from_bound.replace(minute=0, second=0, microsecond=0)
    while cursor < to_bound:
        buckets[cursor.strftime("%Y-%m-%dT%H:00")] = 0
        cursor += timedelta(hours=1)
    for _, ts in login_rows:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        key = ts.strftime("%Y-%m-%dT%H:00")
        if key in buckets:
            buckets[key] += 1

    new_members = (
        db.query(func.count(User.id))
        .filter(User.created_at >= from_bound, User.created_at < to_bound, *scope)
        .scalar()
        or 0
    )
    task_query = db.query(func.count(Task.id)).select_from(Task)
    if scope:
        task_query = task_query.join(User, User.id == Task.created_by)
    total_tasks = task_query.filter(
        Task.created_at >= from_bound, Task.created_at < to_bound, *scope
    ).scalar() or 0
    login_count = len(login_rows)
    user_query = db.query(User) if not scope else db.query(User).filter(*scope)
    disabled = user_query.filter(User.disabled.is_(True)).count()
    total = user_query.count()

    return {
        "range": {"from": from_bound.isoformat(), "to": to_bound.isoformat()},
        "kpis": {
            "active_members": active_members,
            "total_tasks": total_tasks,
            "new_members": new_members,
            # M2 前无 share_links 表：分享数为契约占位 0，不做假聚合
            "shared_reports": 0,
            "login_count": login_count,
            "login_failed": int(login_failed),
            "disabled_members": disabled,
            "total_members": total,
        },
        "login_buckets": [{"ts": f"{key}:00Z", "count": count} for key, count in buckets.items()],
    }


@router.get("/{user_id}/audit-logs")
def user_audit_logs(
    user_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """读取指定成员作为行为人的近期审计记录；Owner 仅可查看 member 账号。"""
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise AppError(ErrorCode.NOT_FOUND, "成员不存在")
    if not is_admin(user) and target.role != ROLE_MEMBER:
        raise AppError(ErrorCode.DENIED, "团队负责人只能查看成员审计")
    query = db.query(AuditLog).filter(AuditLog.user_id == user_id)
    if not is_admin(user):
        # 成员审计入口与 /api/owner/audit-logs 共用同一白名单，不能借此绕过
        # 平台配置、灰度记录或引导账号恢复等平台级动作的隔离。
        query = query.filter(owner_audit_condition())
    rows = query.order_by(AuditLog.ts.desc(), AuditLog.id.desc()).limit(100).all()
    items = []
    for row in rows:
        if is_admin(user):
            detail = row.detail
        else:
            detail = safe_audit_detail(row.detail, owner_safe=True)
            detail.setdefault("actor_role", "unknown")
        items.append(
            {
                "id": row.id,
                "at": row.ts,
                "actor_id": row.user_id,
                "action": row.action,
                "target": {"type": row.target_type, "id": row.target_id},
                "detail": detail,
            }
        )
    return {"items": items, "total": len(rows)}


@router.put("/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: str,
    body: UserRoleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """任命/撤销角色（R-ROLE-04/06）：仅 Admin；不可改自己；不可降级最后一名 Admin。

    角色变化后递增目标账号 ``auth_version`` 并关闭其现有连接：旧 Cookie、旧
    ws-ticket 与在线 WS 会在下一次动作被拒绝，重新登录后按新角色权限生效。
    """
    if user_id == user.id:
        raise AppError(ErrorCode.VALIDATION, "不能修改自己的角色")
    # 与停用保护同序：先按 id 锁定全部活跃账号，避免并发降级两个 Admin 时
    # 两边都认为对方仍是管理员。目标为停用账号时再单独加锁读取。
    active_users = (
        db.query(User)
        .filter(User.disabled.is_(False))
        .order_by(User.id)
        .populate_existing()
        .with_for_update()
        .all()
    )
    member = next((row for row in active_users if row.id == user_id), None)
    if member is None:
        member = (
            db.query(User)
            .filter(User.id == user_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
    if not member:
        raise AppError(ErrorCode.NOT_FOUND, "成员不存在")
    old_role = member.role
    if old_role == body.role:
        return member
    if old_role == ROLE_ADMIN and not member.disabled:
        if sum(1 for row in active_users if row.role == ROLE_ADMIN) <= 1:
            raise AppError(ErrorCode.VALIDATION, "不可降级最后一名管理员")
    member.role = body.role
    member.auth_version += 1
    notify_role_changed(
        db,
        user_id=member.id,
        old_role=old_role,
        new_role=body.role,
        event_version=member.auth_version,
    )
    db.add(
        AuditLog(
            user_id=user.id,
            action="role_change",
            target_type="user",
            target_id=member.id,
            detail={
                "actor_id": user.id,
                "actor_role": role_of(user),
                "target_id": member.id,
                "old_role": old_role,
                "new_role": body.role,
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(member)
    SESSION_CONNECTION_HUB.revoke_user(member.id)
    return member


@router.put("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """更新成员展示资料（不提供角色修改入口）；Owner 仅可修改 member 账号。"""
    member = db.query(User).filter(User.id == user_id).first()
    if not member:
        raise AppError(ErrorCode.NOT_FOUND, "成员不存在")
    _assert_account_manageable(user, member)
    if body.display_name is not None:
        member.display_name = body.display_name.strip() or None
    if body.email is not None:
        member.email = body.email.strip().lower() or None
    db.add(
        AuditLog(
            user_id=user.id,
            action="user_update",
            target_type="user",
            target_id=member.id,
            detail={"actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(ErrorCode.VALIDATION, "邮箱已存在") from None
    db.refresh(member)
    return member


@router.put("/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: str,
    body: UserStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """启停成员，确保系统始终保留至少一个正常账号；Owner 仅可启停 member。"""
    member = db.query(User).filter(User.id == user_id).first()
    if not member:
        raise AppError(ErrorCode.NOT_FOUND, "成员不存在")
    _assert_account_manageable(user, member)
    if body.disabled and not member.disabled:
        # 先锁定全部活跃账号，再计数与停用：并发停用两个账号时第二个请求会
        # 在锁上等待并重新判断，避免把系统停成 0 个正常账号。另要求至少保留
        # 一名活跃 admin，防止最后一个管理员把自己停用后管理端永久锁死。
        active_users = (
            db.query(User)
            .filter(User.disabled.is_(False))
            .order_by(User.id)
            .populate_existing()
            .with_for_update()
            .all()
        )
        if len(active_users) <= 1:
            raise AppError(ErrorCode.VALIDATION, "不可停用系统中最后一名正常账号")
        if member.role == ROLE_ADMIN and sum(
            1 for row in active_users if row.role == ROLE_ADMIN
        ) <= 1:
            raise AppError(ErrorCode.VALIDATION, "不可停用最后一名管理员")
        member.auth_version += 1
    member.disabled = body.disabled
    db.add(
        AuditLog(
            user_id=user.id,
            action="user_status_change",
            target_type="user",
            target_id=member.id,
            detail={"disabled": body.disabled, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(member)
    # 停用后立即关闭该成员的旧协议长连接，避免仅靠下行推送继续收到会话数据。
    if member.disabled:
        SESSION_CONNECTION_HUB.revoke_user(member.id)
    return member


@router.post("/{user_id}/reset-password")
def reset_password(
    user_id: str,
    body: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
):
    """重置成员密码并失效该成员所有既有浏览器会话；Owner 仅可重置 member。"""
    _validate_password(body.password)
    member = db.query(User).filter(User.id == user_id).first()
    if not member:
        raise AppError(ErrorCode.NOT_FOUND, "成员不存在")
    _assert_account_manageable(user, member)
    is_self = member.id == user.id
    if not is_self:
        # 接管他人账号前要求重新验证请求者本人密码：即使调用者已是 Admin/Owner，
        # 也不允许仅凭一个未过期会话即可重置他人密码并把对方踢下线。
        if not body.current_password or not verify_password(
            body.current_password, user.password_hash
        ):
            raise AppError(
                ErrorCode.VALIDATION, "重置他人密码需输入你本人的登录密码确认"
            )
    member.password_hash = hash_password(body.password)
    member.auth_version += 1
    db.add(
        AuditLog(
            user_id=user.id,
            action="password_reset",
            target_type="user",
            target_id=member.id,
            detail={"self": is_self, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    # 重置口令使旧登录态失效，同时关闭该成员当前在线连接。
    SESSION_CONNECTION_HUB.revoke_user(member.id)
    return {"ok": True}
