"""同步模型调用并发闸门：名额来自管理设置，耗尽时快速返回 429。"""

from types import SimpleNamespace

import pytest

from app import llm_client
from app.config import settings
from app.errors import AppError, ErrorCode


class _SettingDb:
    """只回答 max_inflight_model_calls 那一行，避免连到真实数据库。"""

    def __init__(self, value):
        self.value = value
        self.closed = False

    def query(self, _model):
        return self

    def filter(self, *_args, **_kwargs):
        return self

    def first(self):
        if self.value is None:
            return None
        return SimpleNamespace(value=self.value)

    def close(self):
        self.closed = True


@pytest.fixture
def reset_slots(monkeypatch):
    """每个用例从零个在途调用开始，并缩短等名额的时间。"""
    monkeypatch.setattr(llm_client, "_sync_inflight", 0)
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_WAIT_S", 0.05)
    monkeypatch.setattr(llm_client, "inflight_model_call_limit", lambda: 1)


def test_slots_reject_when_exhausted_and_release_on_exit(reset_slots, monkeypatch):
    """占满名额后新调用在短等待后得到 RATE_LIMITED；任一调用结束后名额恢复。"""
    monkeypatch.setattr(llm_client, "inflight_model_call_limit", lambda: 2)
    first, second = llm_client.sync_model_slot(), llm_client.sync_model_slot()
    first.__enter__()
    second.__enter__()
    with pytest.raises(AppError) as error:
        with llm_client.sync_model_slot():
            pass
    assert error.value.code == ErrorCode.RATE_LIMITED
    first.__exit__(None, None, None)
    with llm_client.sync_model_slot():
        pass
    second.__exit__(None, None, None)
    assert llm_client._sync_inflight == 0


def test_slot_is_released_when_model_call_fails(reset_slots):
    """模型调用抛错也必须归还名额，否则几次失败就会永久锁死。"""
    for _ in range(3):
        with pytest.raises(AppError):
            with llm_client.sync_model_slot():
                raise AppError(ErrorCode.UPSTREAM, "上游失败")
    with llm_client.sync_model_slot():
        pass
    assert llm_client._sync_inflight == 0


def test_sync_ai_routes_hold_a_slot_only_around_the_model_call(reset_slots, monkeypatch):
    """覆盖检查路由在调用模型时占用名额，返回后释放；名额耗尽时得到 429 而不是挂起。"""
    from app.routers import cases as routes
    from app.schemas import CaseCoverageIn

    observed = []

    def fake_model(*_args, **_kwargs):
        observed.append(llm_client._sync_inflight)
        return SimpleNamespace(text='{"uncovered":[],"notes":"ok"}')

    monkeypatch.setattr(routes, "call_agent_model", fake_model)
    body = CaseCoverageIn(source_text="需求", cases=[{"name": "登录"}])
    assert routes.check_case_coverage(body, None, None)["notes"] == "ok"
    assert observed == [1]
    assert llm_client._sync_inflight == 0

    holder = llm_client.sync_model_slot()
    holder.__enter__()
    try:
        with pytest.raises(AppError) as error:
            routes.check_case_coverage(body, None, None)
        assert error.value.code == ErrorCode.RATE_LIMITED
    finally:
        holder.__exit__(None, None, None)


def test_inflight_limit_reads_admin_setting_not_only_the_constant(monkeypatch):
    """页面保存的 max_inflight_model_calls 覆盖代码常量；缺失时才回退常量，默认仍是 8。"""
    assert settings.sync_model_concurrency == 8
    stored = _SettingDb(2)
    monkeypatch.setattr(settings, "sync_model_concurrency", 8)
    monkeypatch.setattr("app.db.SessionLocal", lambda: stored)
    assert llm_client.inflight_model_call_limit() == 2
    assert stored.closed is True

    missing = _SettingDb(None)
    monkeypatch.setattr(settings, "sync_model_concurrency", 4)
    monkeypatch.setattr("app.db.SessionLocal", lambda: missing)
    assert llm_client.inflight_model_call_limit() == 4

    invalid = _SettingDb(True)
    monkeypatch.setattr("app.db.SessionLocal", lambda: invalid)
    assert llm_client.inflight_model_call_limit() == 4
