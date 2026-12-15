"""Cookie 鉴权路由契约与密码策略单测（不依赖数据库连接）。

未登录请求在依赖注入阶段即被 401 拒绝，不会触达数据库查询；
登录失败路径用最小 DB 替身验证审计写入；密码策略为纯函数单测。
"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.errors import AppError, ErrorCode
from app.main import app
from app.routers import auth as auth_routes
from app.routers.auth import (
    COOKIE_NAME,
    _reset_login_rate_limits,
    _validate_password,
)
from app.security import hash_password


@pytest.fixture(autouse=True)
def _clear_login_limits():
    """每个用例前后清空登录限流状态，避免用例之间相互锁定。"""
    _reset_login_rate_limits()
    yield
    _reset_login_rate_limits()


class _FakeDb:
    """最小 DB 替身：支撑登录失败路径的查询、审计写入与提交。"""
    def __init__(self, user=None) -> None:
        self.user = user
        self.added: list = []

    def query(self, *args, **kwargs):
        return self

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self.user

    def add(self, row) -> None:
        self.added.append(row)

    def commit(self) -> None:
        pass

    def refresh(self, row) -> None:
        pass


def _fake_user(**overrides):
    """构造登录判定所需字段的账号替身（不落库）。"""
    from types import SimpleNamespace

    values = {
        "id": "u-1",
        "username": "alice",
        "display_name": "alice",
        "email": None,
        "password_hash": hash_password("abcd1234"),
        "auth_version": 1,
        "role": "member",
        "disabled": False,
        "must_change_password": False,
        "last_login_at": None,
        "last_login_ip": None,
        # 成功登录路径要经过 UserOut 序列化，created_at 为必填字段
        "created_at": datetime.now(UTC),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _login_with(user, **extra) -> tuple:
    """用替身 DB 发起登录，返回（响应, 替身 DB）。extra 合并进请求体。"""
    fake = _FakeDb(user)
    payload = {"username": "alice", "password": "abcd1234"}
    payload.update(extra)
    app.dependency_overrides[get_db] = lambda: fake
    try:
        client = TestClient(app)
        resp = client.post("/api/auth/login", json=payload)
    finally:
        app.dependency_overrides.clear()
    return resp, fake


def _set_cookie_header(resp) -> str:
    """取出登录响应的 Set-Cookie，供断言持久或会话 Cookie。"""
    return resp.headers.get("set-cookie", "")


class TestPasswordPolicy:
    """密码策略：至少 8 位且同时包含字母与数字。"""

    def test_accepts_letter_digit_combo(self) -> None:
        """合法密码不抛异常。"""
        _validate_password("abcd1234")
        _validate_password("A1" + "x" * 6)

    @pytest.mark.parametrize("bad", ["a1b2c3", "", "abcdefgh", "12345678"])
    def test_rejects_invalid_password(self, bad: str) -> None:
        """过短 / 纯字母 / 纯数字一律 VALIDATION。"""
        with pytest.raises(AppError) as error:
            _validate_password(bad)
        assert error.value.code == ErrorCode.VALIDATION


class TestLoginFailurePaths:
    """登录失败：一律 401 UNAUTHORIZED 并落 login_failed 审计。"""

    def test_unknown_user_rejected(self) -> None:
        resp, fake = _login_with(None)
        assert resp.status_code == 401
        assert resp.json()["code"] == "UNAUTHORIZED"
        assert fake.added and fake.added[0].action == "login_failed"

    def test_disabled_user_rejected(self) -> None:
        resp, fake = _login_with(_fake_user(disabled=True))
        assert resp.status_code == 401
        assert fake.added and fake.added[0].action == "login_failed"

    def test_wrong_password_rejected(self) -> None:
        resp, fake = _login_with(_fake_user(password_hash=hash_password("other-999")))
        assert resp.status_code == 401
        assert fake.added and fake.added[0].action == "login_failed"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/auth/me", None),
        ("POST", "/api/auth/change-password", {"old_password": "abcd1234", "new_password": "abcd5678"}),
        ("POST", "/api/auth/ws-ticket", None),
    ],
)
def test_auth_endpoints_require_login(method: str, path: str, body) -> None:
    """受保护接口未登录一律 401 UNAUTHORIZED。"""
    client = TestClient(app)
    resp = client.request(method, path, json=body)
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHORIZED"


def test_logout_clears_cookie() -> None:
    """注销清空 Cookie（无需登录，幂等返回 ok）。"""
    client = TestClient(app)
    resp = client.post("/api/auth/logout")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert COOKIE_NAME in resp.headers.get("set-cookie", "")


class TestLoginRateLimit:
    """登录失败限流：同账号 + 同 IP 连续失败达阈值后锁定。"""

    def test_locks_after_repeated_failures(self) -> None:
        """第 6 次即使密码正确也返回 429，且不写入登录审计。"""
        for _ in range(5):
            resp, _ = _login_with(None)
            assert resp.status_code == 401
        resp, fake = _login_with(_fake_user())
        assert resp.status_code == 429
        assert resp.json()["code"] == "RATE_LIMITED"
        assert fake.added == []

    def test_success_clears_failure_window(self) -> None:
        """成功登录后失败计数清零，不会把后续正常重试也锁死。"""
        for _ in range(4):
            _login_with(None)
        ok, _ = _login_with(_fake_user())
        assert ok.status_code == 200
        for _ in range(4):
            resp, _ = _login_with(None)
            assert resp.status_code == 401


def test_login_failure_tracker_stays_bounded(monkeypatch):
    """5 分钟内构造大量「账号|IP」组合也不能让限流字典无界增长。"""
    from app.routers import auth as auth_module

    _reset_login_rate_limits()
    monkeypatch.setattr(auth_module, "_MAX_TRACKED_IDENTITIES", 50)
    for index in range(200):
        auth_module._record_login_failure(f"user{index}|10.0.0.1")
    assert len(auth_module._login_failures) <= 50
    # 最近失败的身份仍在限流中，不会因为淘汰而误删。
    assert auth_module._recent_login_failures("user199|10.0.0.1")
    _reset_login_rate_limits()


class TestRememberMeCookie:
    """「记住我」只决定 Cookie 是否跨浏览器重启保留，不改变令牌有效期。"""

    def test_omitted_remember_keeps_persistent_cookie(self) -> None:
        """旧客户端不传 remember 时仍写 Max-Age，避免升级后全部变成关浏览器即掉线。"""
        resp, _ = _login_with(_fake_user())
        assert resp.status_code == 200
        header = _set_cookie_header(resp)
        assert "Max-Age=" in header
        assert COOKIE_NAME in header

    def test_remember_false_is_session_cookie(self) -> None:
        """取消记住我时不写 Max-Age，关闭浏览器后 Cookie 消失。"""
        resp, _ = _login_with(_fake_user(), remember=False)
        assert resp.status_code == 200
        header = _set_cookie_header(resp)
        assert "Max-Age" not in header
        assert "Expires=" not in header
        assert COOKIE_NAME in header

    def test_remember_true_sets_max_age(self) -> None:
        """显式记住我时 Max-Age 等于访问令牌分钟数换算的秒数。"""
        from app.config import settings

        resp, _ = _login_with(_fake_user(), remember=True)
        assert resp.status_code == 200
        header = _set_cookie_header(resp)
        assert f"Max-Age={settings.access_token_expire_minutes * 60}" in header


def test_token_without_subject_is_401_not_500():
    """签名合法但缺 sub 的令牌按未登录处理；旧实现直接取 payload['sub'] 抛 KeyError → 500。"""
    import jwt

    from app.config import settings
    from app.security import TOKEN_TYPE_ACCESS

    token = jwt.encode({"type": TOKEN_TYPE_ACCESS}, settings.secret_key, algorithm="HS256")
    client = TestClient(app)
    client.cookies.set(COOKIE_NAME, token)
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_locked_identity_is_not_evicted_by_identity_flood():
    """字典满额淘汰不能把已锁定的目标挤出去，否则可绕过登录锁定。"""
    auth_routes._reset_login_rate_limits()
    try:
        victim = auth_routes._login_identity("victim", "203.0.113.7")
        for _ in range(auth_routes.LOGIN_MAX_FAILURES):
            auth_routes._record_login_failure(victim)
        for index in range(auth_routes._MAX_TRACKED_IDENTITIES + 20):
            auth_routes._record_login_failure(
                auth_routes._login_identity(f"user{index}", "198.51.100.8")
            )
        assert len(auth_routes._recent_login_failures(victim)) >= auth_routes.LOGIN_MAX_FAILURES
    finally:
        auth_routes._reset_login_rate_limits()


def test_new_target_is_tracked_when_cache_is_full_of_locked_bait(monkeypatch):
    """全部容量被诱饵锁定身份占满时，新目标计数不被淘汰，且早期锁定目标保留。"""
    auth_routes._reset_login_rate_limits()
    monkeypatch.setattr(auth_routes, "_MAX_TRACKED_IDENTITIES", 5)
    try:
        victim = auth_routes._login_identity("victim", "198.51.100.7")
        for _ in range(auth_routes.LOGIN_MAX_FAILURES):
            auth_routes._record_login_failure(victim)
        for index in range(4):
            bait = auth_routes._login_identity(f"bait{index}", "203.0.113.9")
            for _ in range(auth_routes.LOGIN_MAX_FAILURES):
                auth_routes._record_login_failure(bait)
        target = auth_routes._login_identity("attacker-target", "192.0.2.44")
        for expected in range(1, auth_routes.LOGIN_MAX_FAILURES + 1):
            auth_routes._record_login_failure(target)
            assert len(auth_routes._recent_login_failures(target)) == expected
        assert len(auth_routes._recent_login_failures(target)) >= auth_routes.LOGIN_MAX_FAILURES
        assert len(auth_routes._recent_login_failures(victim)) >= auth_routes.LOGIN_MAX_FAILURES
    finally:
        auth_routes._reset_login_rate_limits()
