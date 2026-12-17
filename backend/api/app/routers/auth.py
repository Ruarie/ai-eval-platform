"""Cookie 鉴权、改密和 WebSocket 短票接口。"""

import re
import threading
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..models import AuditLog, User
from ..role_guard import enforcement_mode
from ..schemas import ChangePasswordRequest, LoginRequest, MeOut, UserOut
from ..security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_WS,
    create_token,
    hash_password,
    verify_password,
)
from ..session_connections import SESSION_CONNECTION_HUB
from ._common import client_ip

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE_NAME = "aieval_session"

# 登录失败限流：账号 + 来源 IP 维度滑动窗口。内存实现只能约束单副本，
# 多副本部署需换成 Redis 计数器（键结构保持不变即可平滑迁移）。
LOGIN_FAILURE_WINDOW_S = 300
LOGIN_MAX_FAILURES = 5
_MAX_TRACKED_IDENTITIES = 1000
_login_failures: dict[str, list[float]] = {}
_login_failures_lock = threading.Lock()
# 每 IP 每个窗口最多写多少条 login_failed 审计，避免未认证请求把审计表刷爆。
_MAX_FAILURE_AUDITS_PER_IP = 100
_failure_audits: dict[str, list[float]] = {}
_DUMMY_HASH: str | None = None


def _dummy_password_hash() -> str:
    """为不存在/停用账号准备一次真实 bcrypt 校验，降低用户名枚举时间侧信道。"""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("dummy-password-1")
    return _DUMMY_HASH


def _login_identity(username: str, ip: str) -> str:
    """限流键：账号 + 来源 IP，避免单账号被多 IP 撞库或单 IP 遍历账号。"""
    return f"{(username or '').strip().lower()}|{ip}"


def _prune_login_failures(now: float, protect: str | None = None) -> None:
    """清理窗口外记录；仍超上限时淘汰旧身份，保证内存有界。

    只删窗口外记录时，5 分钟内构造上千个「账号|IP」组合即可让字典持续增长。
    正常优先淘汰未锁定身份；当全部容量已被已锁定诱饵占满时，淘汰最近锁定的
    旧身份为新目标腾位（LIFO 保护更早锁定的目标），且不淘汰本次刚写入的受保护
    身份，避免目标计数刚记录就被挤出而绕过限流。
    """
    expired = [key for key, stamps in _login_failures.items() if not stamps or now - stamps[-1] > LOGIN_FAILURE_WINDOW_S]
    for key in expired:
        _login_failures.pop(key, None)
    overflow = len(_login_failures) - _MAX_TRACKED_IDENTITIES
    if overflow > 0:
        # 已锁定（窗口内达到阈值）的身份优先不参与容量淘汰：否则攻击者先锁定
        # 目标，再轮换上千个新用户名就能把目标挤出字典并继续猜测。
        positions = {key: index for index, key in enumerate(_login_failures)}
        evictable = [
            key for key, stamps in _login_failures.items()
            if key != protect and len(stamps) < LOGIN_MAX_FAILURES
        ]
        victims = sorted(
            evictable, key=lambda item: (_login_failures[item][-1], positions[item])
        )[:overflow]
        remaining = overflow - len(victims)
        if remaining > 0:
            # 所有槽位都是已锁定身份时，仍须为新身份腾位，否则新目标永远记不上失败。
            # 按最近失败时间与写入顺序淘汰较新的诱饵，保护更早锁定的目标不被挤出。
            chosen = set(victims)
            locked = [
                (key, _login_failures[key][-1], positions[key])
                for key in _login_failures
                if key != protect and key not in chosen
            ]
            locked.sort(key=lambda item: (item[1], item[2]), reverse=True)
            victims.extend(key for key, _, _ in locked[:remaining])
        for key in victims:
            _login_failures.pop(key, None)


def _recent_login_failures(key: str) -> list[float]:
    now = time.monotonic()
    with _login_failures_lock:
        if len(_login_failures) > _MAX_TRACKED_IDENTITIES:
            _prune_login_failures(now)
        stamps = [stamp for stamp in _login_failures.get(key, []) if now - stamp < LOGIN_FAILURE_WINDOW_S]
        if stamps:
            _login_failures[key] = stamps
        else:
            _login_failures.pop(key, None)
        return stamps


def _record_login_failure(key: str) -> None:
    now = time.monotonic()
    with _login_failures_lock:
        stamps = [stamp for stamp in _login_failures.get(key, []) if now - stamp < LOGIN_FAILURE_WINDOW_S]
        stamps.append(now)
        _login_failures[key] = stamps
        if len(_login_failures) > _MAX_TRACKED_IDENTITIES:
            _prune_login_failures(now, protect=key)


def _clear_login_failures(key: str) -> None:
    with _login_failures_lock:
        _login_failures.pop(key, None)


def _should_audit_login_failure(ip: str, now: float) -> bool:
    """限制单 IP 登录失败审计写入频率；限流与锁定逻辑不受影响。"""
    with _login_failures_lock:
        stamps = [
            stamp for stamp in _failure_audits.get(ip, [])
            if now - stamp < LOGIN_FAILURE_WINDOW_S
        ]
        if len(stamps) >= _MAX_FAILURE_AUDITS_PER_IP:
            _failure_audits[ip] = stamps
            return False
        stamps.append(now)
        _failure_audits[ip] = stamps
        if len(_failure_audits) > _MAX_TRACKED_IDENTITIES:
            oldest = min(_failure_audits, key=lambda key: _failure_audits[key][-1])
            _failure_audits.pop(oldest, None)
        return True


def _reset_login_rate_limits() -> None:
    """清空限流状态（单测隔离用，不对外暴露）。"""
    with _login_failures_lock:
        _login_failures.clear()
        _failure_audits.clear()


def _validate_password(password: str) -> None:
    """执行密码长度、字母和数字组成的统一校验。"""
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AppError(ErrorCode.VALIDATION, "密码至少 8 位且包含字母和数字")


def _set_access_cookie(response: Response, user: User, *, remember: bool = True) -> None:
    """签发 HttpOnly 登录 Cookie。记住登录时带 Max-Age；否则为会话 Cookie。

    令牌有效期两种情况都是 ``access_token_expire_minutes``。取消记住只是不把
    Cookie 写入磁盘，浏览器保持打开时仍会在令牌到期后要求重新登录。
    """
    token = create_token(
        user.id,
        user.auth_version,
        TOKEN_TYPE_ACCESS,
        settings.access_token_expire_minutes,
    )
    cookie_kwargs = {
        "httponly": True,
        "samesite": "lax",
        "secure": settings.cookie_secure,
        "path": "/",
    }
    if remember:
        cookie_kwargs["max_age"] = settings.access_token_expire_minutes * 60
    response.set_cookie(COOKIE_NAME, token, **cookie_kwargs)


@router.post("/login", response_model=MeOut)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """验证账号后写入登录审计，并返回受 Cookie 保护的成员信息。"""
    ip = client_ip(request)
    identity = _login_identity(body.username, ip)
    # 锁定先于校验：命中阈值后即使密码正确也拒绝，避免限流被成功分支绕过。
    if len(_recent_login_failures(identity)) >= LOGIN_MAX_FAILURES:
        raise AppError(ErrorCode.RATE_LIMITED, "登录失败次数过多，请 5 分钟后再试")
    user = db.query(User).filter(User.username == body.username).first()
    if not user or user.disabled:
        # 账号不存在或已停用同样执行一次 bcrypt，避免通过响应时间枚举用户名。
        verify_password(body.password, _dummy_password_hash())
        invalid = True
    else:
        invalid = not verify_password(body.password, user.password_hash)
    if invalid:
        _record_login_failure(identity)
        if _should_audit_login_failure(ip, time.monotonic()):
            db.add(
                AuditLog(
                    action="login_failed",
                    detail={"username": body.username},
                    ip=ip,
                )
            )
            db.commit()
        raise AppError(ErrorCode.UNAUTHORIZED, "用户名或密码错误", status_code=401)

    _clear_login_failures(identity)
    user.last_login_at = datetime.now(UTC)
    user.last_login_ip = ip
    db.add(
        AuditLog(
            user_id=user.id,
            action="login",
            target_type="user",
            target_id=user.id,
            detail={},
            ip=user.last_login_ip,
        )
    )
    db.commit()
    db.refresh(user)
    _set_access_cookie(response, user, remember=body.remember)
    return _current_user_out(user)


@router.post("/logout")
def logout(response: Response):
    """清除浏览器 Cookie，不干预已经排队或运行的任务。"""
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


def _current_user_out(user: User) -> MeOut:
    """登录与 /me 共用的当前账号响应：附带归一后的角色收紧模式。"""
    return MeOut(
        **UserOut.model_validate(user).model_dump(),
        role_enforcement_mode=enforcement_mode(),
    )


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    """供 SPA 刷新后恢复身份的当前成员接口；附带当前角色收紧模式（off/audit/enforce）。"""
    return _current_user_out(user)


@router.post("/change-password")
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """校验旧密码后更新哈希并令旧登录 Cookie 立即失效。"""
    _validate_password(body.new_password)
    if not body.old_password or not verify_password(body.old_password, user.password_hash):
        raise AppError(ErrorCode.VALIDATION, "旧密码不正确", fields={"old_password": "旧密码不正确"})
    user.password_hash = hash_password(body.new_password)
    user.auth_version += 1
    db.add(
        AuditLog(
            user_id=user.id,
            action="password_change",
            target_type="user",
            target_id=user.id,
            detail={},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(user)
    # 改密使旧连接令牌失效，立即关闭该成员现有旧协议连接；新登录再建立新连接。
    SESSION_CONNECTION_HUB.revoke_user(user.id)
    # 改密后沿用持久 Cookie：请求里没有「记住我」，避免把已勾选记住的会话改成关浏览器即退出。
    _set_access_cookie(response, user, remember=True)
    return {"ok": True}


@router.post("/ws-ticket")
def ws_ticket(user: User = Depends(get_current_user)):
    """签发五分钟单次短票，长期浏览器 Cookie 不进入 WS query。

    每张票携带唯一 ``jti``，WebSocket 建连时消费一次即作废，
    防止同一票据在有效期内被重复用于建立多个连接。
    """
    ticket = create_token(
        user.id,
        user.auth_version,
        TOKEN_TYPE_WS,
        settings.ws_ticket_expire_minutes,
        jti=uuid4().hex,
    )
    return {"ticket": ticket, "expires_in": settings.ws_ticket_expire_minutes * 60}
