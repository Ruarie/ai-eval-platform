"""远程命令审批队列：归属校验、一次性消费、过期与容量上限。"""

import time

import pytest

from app import workspace_exec_approval as approval


@pytest.fixture(autouse=True)
def _clean_queue():
    previous = approval.testing_use_memory(True)
    approval.clear()
    yield
    approval.clear()
    approval.testing_use_memory(previous)


def _create(**overrides):
    params = {
        "workspace_id": "ws-1",
        "user_id": "u-1",
        "command": "ls -la",
        "timeout_s": 30,
        "host": "build-01",
        "root": "/srv/app",
    }
    params.update(overrides)
    return approval.create(**params)


def test_create_returns_pending_preview():
    item = _create()

    assert item.approval_id
    assert item.host == "build-01"
    assert item.root == "/srv/app"
    assert 0 < item.expires_in_s <= approval.APPROVAL_TTL_S


def test_get_requires_same_workspace_and_user():
    item = _create()

    assert approval.get(item.approval_id, workspace_id="ws-1", user_id="u-1") is not None
    # 跨工作区/跨用户一律视为不存在，不泄露是否存在
    assert approval.get(item.approval_id, workspace_id="ws-2", user_id="u-1") is None
    assert approval.get(item.approval_id, workspace_id="ws-1", user_id="u-2") is None


def test_pop_is_one_shot():
    item = _create()

    assert approval.pop(item.approval_id, workspace_id="ws-1", user_id="u-1") is not None
    # 第二次消费必须失败：确认/拒绝后不允许重复执行
    assert approval.pop(item.approval_id, workspace_id="ws-1", user_id="u-1") is None


def test_expired_item_is_not_returned(monkeypatch):
    item = _create()
    item.created_at = time.monotonic() - approval.APPROVAL_TTL_S - 1

    assert approval.get(item.approval_id, workspace_id="ws-1", user_id="u-1") is None


def test_run_result_is_scoped_to_the_same_user(monkeypatch):
    """确认后的执行结果只给申请人自己看。"""
    approval.begin_run("ap-1", workspace_id="ws-1", user_id="u-1", timeout_s=30)
    assert approval.read_run("ap-1", workspace_id="ws-1", user_id="u-1")["status"] == "running"
    approval.finish_run(
        "ap-1",
        workspace_id="ws-1",
        user_id="u-1",
        payload={"status": "succeeded", "exit_code": 0, "stdout": "ok", "stderr": "", "truncated": False},
    )
    done = approval.read_run("ap-1", workspace_id="ws-1", user_id="u-1")
    assert done["exit_code"] == 0
    assert approval.read_run("ap-1", workspace_id="ws-1", user_id="u-2") is None


def test_queue_evicts_oldest_when_full(monkeypatch):
    monkeypatch.setattr(approval, "MAX_PENDING", 2)
    first = _create(command="echo 1")
    second = _create(command="echo 2")
    third = _create(command="echo 3")

    assert approval.get(first.approval_id, workspace_id="ws-1", user_id="u-1") is None
    assert approval.get(second.approval_id, workspace_id="ws-1", user_id="u-1") is not None
    assert approval.get(third.approval_id, workspace_id="ws-1", user_id="u-1") is not None


def test_memory_run_results_expire_and_are_bounded(monkeypatch):
    """内存回退的执行结果与 Redis 路径一样会过期，且条数有上限，不随命令次数无界增长。"""
    approval.finish_run("ap-old", workspace_id="ws-1", user_id="u-1", payload={"status": "succeeded"})
    real_now = time.monotonic()
    monkeypatch.setattr(approval.time, "monotonic", lambda: real_now + approval.RUN_RESULT_TTL_S + 1)
    assert approval.read_run("ap-old", workspace_id="ws-1", user_id="u-1") is None

    monkeypatch.setattr(approval, "MAX_RUNS", 3)
    for index in range(5):
        approval.finish_run(f"ap-{index}", workspace_id="ws-1", user_id="u-1", payload={"status": "succeeded"})
    assert len(approval._runs) == 3
    assert approval.read_run("ap-4", workspace_id="ws-1", user_id="u-1") is not None
