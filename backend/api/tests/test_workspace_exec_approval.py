"""远程命令审批队列：归属校验、一次性消费、过期与容量上限。"""

import threading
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


def _confirm_env(monkeypatch, run_gate):
    """把远程执行确认路由的外部依赖换成可控替身，只保留名额与审批单逻辑。"""
    from types import SimpleNamespace

    from app.routers import user_workspaces as routes

    row = SimpleNamespace(kind="ssh", ssh_host="build-01", ssh_port=22, ssh_user="deploy",
                          ssh_key_name=None, remote_root="/srv/app", auth_type="key_file")
    monkeypatch.setattr(routes, "_owned_workspace", lambda *_a, **_k: row)
    monkeypatch.setattr(routes, "write_audit", lambda *_a, **_k: None)

    class _Db:
        def commit(self):
            pass

        def add(self, *_a):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(routes, "SessionLocal", _Db)

    def exec_command(*_args, **_kwargs):
        run_gate.wait(5)
        return {"exit_code": 0, "stdout": "ok", "stderr": "", "truncated": False, "host": "build-01"}

    monkeypatch.setattr(routes.remote_workspace, "exec_command", exec_command)
    user = SimpleNamespace(id="u-1")
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    return routes, user, request, _Db()


def test_remote_exec_concurrency_is_bounded_and_keeps_approval_when_full(monkeypatch):
    """执行名额满时返回 RATE_LIMITED 且不消费审批单；任一命令结束后可再次确认。"""
    from app.errors import AppError, ErrorCode

    gate = threading.Event()
    routes, user, request, db = _confirm_env(monkeypatch, gate)
    monkeypatch.setattr(routes, "_remote_exec_slots", threading.BoundedSemaphore(1))

    first = _create(user_id="u-1")
    second = _create(user_id="u-1")
    routes.confirm_remote_exec("ws-1", first.approval_id, request, db, None, user)
    with pytest.raises(AppError) as error:
        routes.confirm_remote_exec("ws-1", second.approval_id, request, db, None, user)
    assert error.value.code == ErrorCode.RATE_LIMITED
    # 审批单仍在，用户稍后可以再次确认。
    assert approval.get(second.approval_id, workspace_id="ws-1", user_id="u-1") is not None

    gate.set()
    for _ in range(100):
        record = approval.read_run(first.approval_id, workspace_id="ws-1", user_id="u-1")
        if record and record["status"] == "succeeded":
            break
        time.sleep(0.02)
    assert record["status"] == "succeeded"
    for _ in range(100):
        if routes._remote_exec_slots._value == 1:
            break
        time.sleep(0.01)
    routes.confirm_remote_exec("ws-1", second.approval_id, request, db, None, user)


def test_remote_exec_slot_is_released_when_confirmation_fails(monkeypatch):
    """审批单不存在等确认前失败必须归还名额，否则几次失败就会永久占满。"""
    from app.errors import AppError

    gate = threading.Event()
    gate.set()
    routes, user, request, db = _confirm_env(monkeypatch, gate)
    monkeypatch.setattr(routes, "_remote_exec_slots", threading.BoundedSemaphore(1))
    for _ in range(3):
        with pytest.raises(AppError):
            routes.confirm_remote_exec("ws-1", "missing", request, db, None, user)
    assert routes._remote_exec_slots._value == 1
