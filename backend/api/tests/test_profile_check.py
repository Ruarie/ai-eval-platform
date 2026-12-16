"""协议档连接探活的超时契约测试。"""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.adapters import DEFAULT_TIMEOUT_S
from app.errors import AppError, ErrorCode
from app.routers import profiles

# 探活路由仅允许管理端或个人模型属主；本模块使用管理员查看者覆盖探活本身。
_ADMIN = SimpleNamespace(id="unit-admin", role="admin")


class _ProfileQuery:
    """提供探活路由所需的最小查询链，避免测试依赖真实数据库。"""

    def __init__(self, profile: object):
        self.profile = profile

    def filter(self, *_args: object) -> "_ProfileQuery":
        """保持 SQLAlchemy 的链式筛选外形。"""
        return self

    def first(self) -> object:
        """返回预置协议档。"""
        return self.profile


class _ProfileDb:
    """提供探活路由所需的最小数据库对象。"""

    def __init__(self, profile: object):
        self.profile = profile

    def query(self, *_args: object) -> _ProfileQuery:
        """返回可继续筛选的单条协议档查询。"""
        return _ProfileQuery(self.profile)


def test_profile_check_uses_shared_protocol_timeout(monkeypatch):
    """冷启动模型的页面探活必须沿用协议调用的 30 秒默认超时。"""
    profile = SimpleNamespace(id="profile-id", protocol="openai_chat", anthropic_version=None)
    captured: dict[str, object] = {}

    def fake_connection(*_args: object, **_kwargs: object) -> tuple[str, str, str]:
        """返回脱敏的固定测试连接配置。"""
        return ("https://example.test/v1", "example-model", "test-key")

    def fake_check(config) -> dict:
        """记录超时参数，并模拟成功的最小上游响应。"""
        captured.update(timeout_s=config.timeout_s, max_tokens=config.max_tokens, reasoning_enabled=config.reasoning_enabled)
        return {"ok": True, "latency_ms": 12, "model": "example-model"}

    monkeypatch.setattr(profiles, "_profile_connection", fake_connection)
    monkeypatch.setattr(profiles, "check_model_connection", fake_check)
    # 单元测试不需要真实查库读取并发上限，替换为无副作用的空上下文。
    monkeypatch.setattr(profiles, "_model_call_slot", nullcontext)

    response = profiles.check_profile("profile-id", _ProfileDb(profile), _ADMIN)

    assert response == {"ok": True, "latency_ms": 12, "model": "example-model"}
    assert captured["timeout_s"] == DEFAULT_TIMEOUT_S == 30.0

    assert captured["max_tokens"] == 8192


def test_member_cannot_check_platform_profile(monkeypatch):
    """普通成员不能对平台模型发起真实探活，拒绝发生在读取连接与占用名额之前。"""
    profile = SimpleNamespace(
        id="profile-id", protocol="openai_chat", anthropic_version=None,
        visibility="platform", owner_id=None,
    )
    monkeypatch.setattr(profiles, "_profile_connection", lambda *a, **k: pytest.fail("越权探活不应读取连接"))
    monkeypatch.setattr(profiles, "_model_call_slot", lambda: pytest.fail("越权探活不应占用模型名额"))

    with pytest.raises(AppError) as caught:
        profiles.check_profile("profile-id", _ProfileDb(profile), SimpleNamespace(id="u-member", role="member"))
    assert caught.value.code == ErrorCode.DENIED
