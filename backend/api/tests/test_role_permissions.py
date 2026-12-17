"""三端角色纯判定与 SSRF 地址校验回归（无数据库、无网络、无真实模型）。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.permissions import (
    PERMISSION_MIN_ROLE,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    can_decide_review,
    can_edit_case_set,
    can_manage_account,
    can_withdraw_review,
    has_permission,
    has_role,
    is_admin,
    is_owner_or_admin,
    role_of,
)
from shared.safe_http import assert_not_link_local, assert_not_private_or_link_local


def _user(role: str | None = "member", user_id: str = "u-1") -> SimpleNamespace:
    return SimpleNamespace(id=user_id, role=role)


def test_role_hierarchy_and_fail_closed():
    """Admin ⊇ Owner ⊇ User；未知/缺失/非字符串角色一律无权限。"""
    assert has_role(_user("member"), ROLE_MEMBER)
    assert not has_role(_user("member"), ROLE_OWNER)
    assert has_role(_user("owner"), ROLE_OWNER)
    assert not has_role(_user("owner"), ROLE_ADMIN)
    assert has_role(_user("admin"), ROLE_ADMIN)
    assert is_admin(_user("admin")) and not is_admin(_user("owner"))
    assert is_owner_or_admin(_user("owner")) and is_owner_or_admin(_user("admin"))
    for bad in (None, SimpleNamespace(), _user(None), _user("engineer"), _user("readonly"), _user("root")):
        assert role_of(bad) is None
        assert not has_role(bad, ROLE_MEMBER)
        assert not is_admin(bad)
        assert not is_owner_or_admin(bad)
    assert not has_role(_user("member"), "not-a-role")


def test_permission_code_mapping():
    """能力码表：User 仅只读/本人动作；Owner 含治理；Admin 含平台与调度写。"""
    assert PERMISSION_MIN_ROLE["case_set:create"] == ROLE_MEMBER
    assert PERMISSION_MIN_ROLE["case_set:confirm"] == ROLE_OWNER
    assert PERMISSION_MIN_ROLE["dispatch:write"] == ROLE_ADMIN
    assert has_permission(_user("member"), "case_set:create")
    assert not has_permission(_user("member"), "case_set:confirm")
    assert has_permission(_user("owner"), "case_set:confirm")
    assert not has_permission(_user("owner"), "dispatch:write")
    assert has_permission(_user("admin"), "dispatch:write")
    assert not has_permission(_user("member"), "unknown:permission")


def test_account_management_boundaries():
    admin, owner, member, other_owner = (
        _user("admin", "a"), _user("owner", "o"), _user("member", "m"), _user("owner", "o2")
    )
    assert can_manage_account(admin, owner) and can_manage_account(admin, admin)
    assert can_manage_account(owner, member)
    assert not can_manage_account(owner, admin)
    assert not can_manage_account(owner, other_owner)
    assert not can_manage_account(member, member)
    assert not can_manage_account(SimpleNamespace(id="x"), member)


def test_case_set_edit_boundaries():
    a, b, owner, admin = _user("member", "a"), _user("member", "b"), _user("owner", "o"), _user("admin", "ad")
    own_draft = SimpleNamespace(created_by="a", status="generated")
    own_done = SimpleNamespace(created_by="a", status="confirmed")
    unowned = SimpleNamespace(created_by=None, status="generated")
    other_draft = SimpleNamespace(created_by="b", status="generated")
    assert can_edit_case_set(a, own_draft)
    assert not can_edit_case_set(a, own_done)
    assert not can_edit_case_set(a, unowned)
    assert not can_edit_case_set(a, other_draft)
    assert can_edit_case_set(owner, other_draft)
    assert can_edit_case_set(owner, own_done)
    assert can_edit_case_set(admin, unowned)
    assert not can_edit_case_set(_user(None, "a"), own_draft)


def test_review_decision_boundaries():
    a, b, c, owner, admin = (
        _user("member", "a"), _user("member", "b"), _user("member", "c"),
        _user("owner", "o"), _user("admin", "ad"),
    )
    pending = SimpleNamespace(status="pending", created_by="a", assignee_id="b")
    assert not can_decide_review(a, pending)   # 发起人不得自审，即使是 Owner 也一样
    assert can_decide_review(b, pending)
    assert not can_decide_review(c, pending)   # 未被指派
    assert can_decide_review(owner, pending)
    assert can_decide_review(admin, pending)
    assert not can_decide_review(owner, SimpleNamespace(status="pending", created_by="o", assignee_id="b"))
    unassigned = SimpleNamespace(status="pending", created_by="a", assignee_id=None)
    assert not can_decide_review(b, unassigned)
    assert can_decide_review(owner, unassigned)  # 待负责人处理
    assert not can_decide_review(_user(None, "x"), pending)


def test_review_withdraw_boundaries():
    requester, reviewer, third, owner = (
        _user("member", "a"), _user("member", "b"), _user("member", "c"), _user("owner", "o")
    )
    pending = SimpleNamespace(status="pending", created_by="a", decided_by=None)
    objection = SimpleNamespace(status="changes_requested", created_by="a", decided_by="b")
    assert can_withdraw_review(requester, pending)
    assert not can_withdraw_review(reviewer, pending)
    assert not can_withdraw_review(third, pending)
    assert can_withdraw_review(owner, pending)
    assert can_withdraw_review(reviewer, objection)      # 原评审人
    assert not can_withdraw_review(requester, objection)  # 发起人不得撤他人意见
    assert not can_withdraw_review(third, objection)
    assert can_withdraw_review(owner, objection)


def test_safe_http_address_guards():
    """链路本地无条件拒绝；严格模式拒绝回环/内网，但白名单可精确放行。"""
    with pytest.raises(ValueError):
        assert_not_link_local("169.254.169.254")
    with pytest.raises(ValueError):
        assert_not_link_local("::ffff:169.254.169.254")
    assert_not_link_local("8.8.8.8")
    assert_not_link_local("127.0.0.1")  # 默认放行回环（兼容内网模型）

    for blocked in ("127.0.0.1", "10.0.0.8", "192.168.1.2", "::1", "::ffff:127.0.0.1"):
        with pytest.raises(ValueError):
            assert_not_private_or_link_local(blocked)
    with pytest.raises(ValueError):
        assert_not_private_or_link_local("169.254.169.254", allow_hosts={"169.254.169.254"})
    assert_not_private_or_link_local("127.0.0.1", allow_hosts={"127.0.0.1"})
    assert_not_private_or_link_local("8.8.8.8")
