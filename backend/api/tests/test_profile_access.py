"""协议档归属与账号隔离的最小单元回归（不依赖数据库）。"""

from types import SimpleNamespace

import pytest
from shared.profile_env import PLATFORM_MODEL_PROFILE_ID

from app.agent import loop_wiring
from app.errors import AppError, ErrorCode
from app.models import ProtocolProfile, User
from app.profile_access import (
    assert_create_scope,
    can_check_profile,
    can_manage_profile,
    can_use_profile,
    can_view_profile,
    require_checkable_profile,
)
from app.routers import profiles as profiles_router


def _user(role: str = "member", user_id: str = "u1") -> SimpleNamespace:
    return SimpleNamespace(id=user_id, role=role, disabled=False)


def _profile(visibility: str, owner_id: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(id="p1", visibility=visibility, owner_id=owner_id)


def test_platform_profile_visible_to_all_but_managed_by_admin_only() -> None:
    """平台模型全员可用；普通成员不能改删管理端维护的模型。"""
    profile = _profile("platform")
    member = _user()
    admin = _user("admin", "u-admin")

    assert can_view_profile(profile, member)
    assert not can_manage_profile(profile, member)
    assert can_manage_profile(profile, admin)


def test_personal_profile_is_owner_scoped() -> None:
    """个人模型仅属主可用/管理；Admin 可读元数据但不能使用、探活或改删。"""
    profile = _profile("personal", owner_id="u1")
    owner = _user("member", "u1")
    other = _user("member", "u2")
    admin = _user("admin", "u-admin")

    assert can_view_profile(profile, owner)
    assert can_manage_profile(profile, owner)
    assert not can_view_profile(profile, other)
    assert not can_manage_profile(profile, other)
    assert can_view_profile(profile, admin)
    assert not can_manage_profile(profile, admin)
    assert not can_use_profile(profile, admin)
    assert can_use_profile(profile, owner)


def test_create_scope_defaults_and_denies_member_platform_request() -> None:
    """默认均为个人模型；管理员显式建旧平台模型仍兼容，成员请求则拒绝。"""
    assert assert_create_scope(_user("admin"), None) == "personal"
    assert assert_create_scope(_user("admin"), "platform") == "platform"
    assert assert_create_scope(_user(), None) == "personal"
    assert assert_create_scope(_user(), "personal") == "personal"
    with pytest.raises(AppError) as caught:
        assert_create_scope(_user(), "platform")
    assert caught.value.code == ErrorCode.DENIED


@pytest.mark.parametrize("visibility,owner_id,role,user_id,expected", [
    # 普通成员可查看平台模型但不能探活/拉目录；管理员可以。
    ("platform", None, "member", "u1", False),
    ("platform", None, "admin", "u-admin", True),
    # 个人模型仅属主可探活；Admin 只能看元数据，不能借用凭据检测。
    ("personal", "u1", "member", "u1", True),
    ("personal", "u1", "admin", "u-admin", False),
    ("personal", "u1", "member", "u2", False),
    # 角色缺失按非管理员 fail-closed。
    (None, None, None, "u1", False),
])
def test_can_check_profile_matrix(visibility, owner_id, role, user_id, expected) -> None:
    """探活/目录权限只授予管理端与个人模型属主，平台模型不向普通成员开放。"""
    profile = _profile(visibility, owner_id) if visibility else SimpleNamespace(id="p1", owner_id=None)
    viewer = SimpleNamespace(id=user_id, role=role, disabled=False)
    assert can_check_profile(profile, viewer) is expected


def test_builtin_platform_profile_checkable_by_admin_but_not_manageable() -> None:
    """内置平台档对管理员不可改删，但仍允许管理端探活与拉取模型目录。"""
    builtin = SimpleNamespace(id=PLATFORM_MODEL_PROFILE_ID, visibility="platform", owner_id=None)
    admin = _user("admin", "u-admin")
    member = _user("member", "u1")

    assert can_check_profile(builtin, admin)
    assert not can_manage_profile(builtin, admin)
    assert can_view_profile(builtin, member)
    assert not can_check_profile(builtin, member)


class _SingleProfileDb:
    """只实现 get 的最小数据库替身，供权限守卫单测使用。"""

    def __init__(self, profile: object):
        self.profile = profile

    def get(self, *_args: object) -> object:
        """按主键返回预置协议档。"""
        return self.profile


def test_require_checkable_profile_enforces_visibility_then_check_rights() -> None:
    """他人个人模型仍按不存在处理；可见但无诊断权的平台模型返回 DENIED。"""
    platform_profile = _profile("platform")
    personal_profile = _profile("personal", owner_id="u1")
    member = _user("member", "u1")
    other = _user("member", "u2")
    admin = _user("admin", "u-admin")

    assert require_checkable_profile(_SingleProfileDb(personal_profile), "p1", member) is personal_profile
    assert require_checkable_profile(_SingleProfileDb(platform_profile), "p1", admin) is platform_profile
    with pytest.raises(AppError) as denied:
        require_checkable_profile(_SingleProfileDb(platform_profile), "p1", member)
    assert denied.value.code == ErrorCode.DENIED
    with pytest.raises(AppError) as hidden:
        require_checkable_profile(_SingleProfileDb(personal_profile), "p1", other)
    assert hidden.value.code == ErrorCode.NOT_FOUND


def test_agent_profile_rejects_other_personal_model_before_reading_credentials(monkeypatch):
    """Admin 指定他人个人模型时，归属复核必须先于连接/密钥环境读取。"""
    profile = SimpleNamespace(
        id="p1",
        name="他人私有模型",
        protocol="openai_chat",
        base_url="https://private.invalid/v1",
        model="unit",
        usages=["agent"],
        visibility="personal",
        owner_id="owner",
        encrypted_key=None,
    )
    admin = SimpleNamespace(id="admin", role="admin", disabled=False)

    class _Db:
        def get(self, model, key):
            if model is ProtocolProfile:
                return profile
            if model is User:
                return admin
            return None

    def _must_not_read(*_args, **_kwargs):
        raise AssertionError("归属复核失败前不得读取模型连接凭据")

    monkeypatch.setattr(profiles_router, "_profile_connection", _must_not_read)
    with pytest.raises(AppError) as caught:
        loop_wiring.authorized_profile(_Db(), {"profile_id": "p1"}, actor_id="admin")
    assert caught.value.code == ErrorCode.DENIED
