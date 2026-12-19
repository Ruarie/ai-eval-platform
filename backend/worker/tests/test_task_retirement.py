"""平台转为用例生成后的旧任务取消和领取门禁。"""

from contextlib import contextmanager
from datetime import timedelta

import pytest

from app import main, task_state
from app.models import Task, TaskEvent, utcnow


def _task(task_id, kind, status):
    """构造待切换的历史任务，运行态携带有效租约。"""
    return Task(
        id=task_id,
        kind=kind,
        status=status,
        created_by="owner",
        config={},
        progress={},
        result={},
        claimed_by_worker_id="old-worker" if status == "running" else None,
        claim_expires_at=utcnow() + timedelta(minutes=5) if status == "running" else None,
    )


def test_cancel_non_testcase_tasks_is_idempotent(worker_db_factory):
    """只取消未结束的旧任务；testcase 与已结束任务不受影响，重复扫描无副作用。"""
    with worker_db_factory() as db:
        db.add_all([
            _task("benchmark-queued", "benchmark", "queued"),
            _task("rag-running", "rag", "running"),
            _task("stress-running", "stress", "running"),
            _task("stress-queued", "stress", "queued"),
            _task("testcase-queued", "testcase", "queued"),
            _task("testcase-running", "testcase", "running"),
            _task("benchmark-done", "benchmark", "succeeded"),
        ])
        db.commit()
    with worker_db_factory() as db:
        assert task_state.cancel_non_testcase_tasks(db) == 4
        assert task_state.cancel_non_testcase_tasks(db) == 0
        assert db.query(TaskEvent).filter(TaskEvent.event == "cancelled").count() == 4
        for task_id in ("benchmark-queued", "rag-running", "stress-running", "stress-queued"):
            task = db.get(Task, task_id)
            assert task.status == "cancelled"
            assert task.cancel_requested_at and task.finished_at
            assert task.claimed_by_worker_id is None and task.claim_expires_at is None
            # 压测引擎已下线，不再登记待停止标记，也不会反复重试网络停止请求。
            assert "stress_stop_pending" not in (task.result or {})
        assert db.get(Task, "testcase-queued").status == "queued"
        assert db.get(Task, "testcase-running").status == "running"
        assert db.get(Task, "benchmark-done").status == "succeeded"


def test_worker_only_claims_testcase_even_before_legacy_cleanup(worker_db_factory, monkeypatch):
    """领取条件独立于清理器，防止旧任务在切换窗口被再次执行。"""
    with worker_db_factory() as db:
        db.add_all([
            _task("legacy-first", "benchmark", "queued"),
            _task("testcase-second", "testcase", "queued"),
        ])
        db.commit()
    monkeypatch.setattr(main, "cancel_non_testcase_tasks", lambda _db: 0)
    monkeypatch.setattr(main, "recover_expired_task_leases", lambda _db: 0)
    monkeypatch.setattr(main, "recover_expired_dataset_import_leases", lambda _db: 0)
    monkeypatch.setattr(main, "claim_next_dataset_import", lambda _db: None)
    monkeypatch.setattr(main, "_expire_stale_case_confirmations", lambda _db: 0)

    @contextmanager
    def active_lease(_task_id, _worker_id):
        """只验证领取选择，不启动真实续租线程。"""
        yield True

    executed = []
    monkeypatch.setattr(main, "task_lease_heartbeat", active_lease)
    monkeypatch.setattr(main, "_run_task", executed.append)
    def _stop_loop(_seconds: float) -> None:
        raise StopIteration

    monkeypatch.setattr(main, "wait_for_next_round", _stop_loop)
    with pytest.raises(StopIteration):
        main.loop()
    assert executed == ["testcase-second"]
    with worker_db_factory() as db:
        assert db.get(Task, "legacy-first").status == "queued"
        assert db.get(Task, "testcase-second").status == "running"


def test_idle_poll_backs_off_and_resets_on_work():
    """空闲时轮询间隔逐步拉长到上限，领到工作立即回到下限，避免空转查询。"""
    interval = main.IDLE_POLL_MIN_S
    seen = []
    for _ in range(8):
        interval = main.next_idle_interval(interval, worked=False)
        seen.append(interval)
    assert seen == sorted(seen)
    assert seen[-1] == main.IDLE_POLL_MAX_S
    assert main.next_idle_interval(interval, worked=True) == main.IDLE_POLL_MIN_S


def test_idle_loop_sleeps_longer_between_empty_rounds(worker_db_factory, monkeypatch):
    """真实主循环：没有任务时第二轮起的等待变长，而不是固定 1 秒。"""
    monkeypatch.setattr(main, "cancel_non_testcase_tasks", lambda _db: 0)
    monkeypatch.setattr(main, "recover_expired_task_leases", lambda _db: 0)
    monkeypatch.setattr(main, "recover_expired_case_ai_jobs", lambda _db: 0)
    monkeypatch.setattr(main, "recover_expired_dataset_import_leases", lambda _db: 0)
    monkeypatch.setattr(main, "claim_next_dataset_import", lambda _db: None)
    monkeypatch.setattr(main, "_expire_stale_case_confirmations", lambda _db: 0)
    monkeypatch.setattr(main.Presence, "start", lambda self: None)
    monkeypatch.setattr(main.Presence, "allows_claim", lambda self: True)
    monkeypatch.setattr(main.Presence, "take_idle_restart", lambda self: False)
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) >= 4:
            raise StopIteration

    monkeypatch.setattr(main, "wait_for_next_round", fake_sleep)
    with pytest.raises(StopIteration):
        main.loop()
    assert sleeps[0] > main.IDLE_POLL_MIN_S
    assert sleeps == sorted(sleeps) and sleeps[-1] <= main.IDLE_POLL_MAX_S
