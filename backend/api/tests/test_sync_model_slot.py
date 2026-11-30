"""同步模型调用并发闸门：名额耗尽快速返回 429，不让模型等待占满请求线程池。"""

import threading

import pytest

from app import llm_client
from app.errors import AppError, ErrorCode


def test_slots_reject_when_exhausted_and_release_on_exit(monkeypatch):
    """占满名额后新调用在短等待后得到 RATE_LIMITED；任一调用结束后名额恢复。"""
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_SLOTS", threading.BoundedSemaphore(2))
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_WAIT_S", 0.05)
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


def test_slot_is_released_when_model_call_fails(monkeypatch):
    """模型调用抛错也必须归还名额，否则几次失败就会永久锁死。"""
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_SLOTS", threading.BoundedSemaphore(1))
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_WAIT_S", 0.05)
    for _ in range(3):
        with pytest.raises(AppError):
            with llm_client.sync_model_slot():
                raise AppError(ErrorCode.UPSTREAM, "上游失败")
    with llm_client.sync_model_slot():
        pass


def test_sync_ai_routes_hold_a_slot_only_around_the_model_call(monkeypatch):
    """覆盖检查路由在调用模型时占用名额，返回后释放；名额耗尽时得到 429 而不是挂起。"""
    from app.routers import cases as routes
    from app.schemas import CaseCoverageIn

    monkeypatch.setattr(llm_client, "_SYNC_MODEL_SLOTS", threading.BoundedSemaphore(1))
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_WAIT_S", 0.05)
    observed = []

    def fake_model(*_args, **_kwargs):
        observed.append(llm_client._SYNC_MODEL_SLOTS._value)
        from types import SimpleNamespace
        return SimpleNamespace(text='{"uncovered":[],"notes":"ok"}')

    monkeypatch.setattr(routes, "call_agent_model", fake_model)
    body = CaseCoverageIn(source_text="需求", cases=[{"name": "登录"}])
    assert routes.check_case_coverage(body, None, None)["notes"] == "ok"
    assert observed == [0]
    assert llm_client._SYNC_MODEL_SLOTS._value == 1

    holder = llm_client.sync_model_slot()
    holder.__enter__()
    try:
        with pytest.raises(AppError) as error:
            routes.check_case_coverage(body, None, None)
        assert error.value.code == ErrorCode.RATE_LIMITED
    finally:
        holder.__exit__(None, None, None)
