"""用例并发上限：计数和领取在同一轮里完成，满员时不再领 testcase 或页面 AI。"""

from datetime import UTC, datetime, timedelta

from app import main
from app.models import CaseAiJob, Setting, Task


def _queued_task(task_id, *, created_at):
    """排队中的用例任务。created_at 用来固定领取顺序。"""
    return Task(
        id=task_id, kind="testcase", status="queued", created_by="owner",
        config={}, progress={}, result={}, created_at=created_at,
    )


def test_lock_is_taken_before_count_and_full_queue_claims_nothing(worker_db_factory, monkeypatch):
    """已有一条运行中的任务时，上限 1 不再领页面 AI 或下一条 testcase。锁先于计数。"""
    now = datetime.now(UTC)
    with worker_db_factory() as db:
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(Task(
            id="running", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="other", claim_expires_at=now + timedelta(minutes=1),
            created_at=now,
        ))
        db.add(_queued_task("queued-task", created_at=now + timedelta(seconds=1)))
        db.add(CaseAiJob(
            id="queued-job", user_id="owner", kind="generate", status="queued",
            created_at=now + timedelta(seconds=2),
        ))
        db.commit()
    seen = []
    real_lock = main.lock_claim_capacity
    real_count = main.running_workload_count

    def lock(db):
        seen.append("lock")
        return real_lock(db)

    def count(db):
        seen.append("count")
        return real_count(db)

    monkeypatch.setattr(main, "lock_claim_capacity", lock)
    monkeypatch.setattr(main, "running_workload_count", count)
    monkeypatch.setattr(main, "claim_next_case_ai_job", lambda _db: (_ for _ in ()).throw(AssertionError("满员不应领取")))
    with worker_db_factory() as db:
        assert main.claim_bounded_work(db, "worker") == (None, None)
    assert seen[0] == "lock" and "count" in seen
    with worker_db_factory() as db:
        assert db.get(Task, "queued-task").status == "queued"
        assert db.get(CaseAiJob, "queued-job").status == "queued"


def test_page_ai_is_claimed_before_testcase_when_a_slot_is_free(worker_db_factory):
    """首轮受限队列优先页面 AI，后续由轮转选择优先级。"""
    now = datetime.now(UTC)
    with worker_db_factory() as db:
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(CaseAiJob(id="job", user_id="owner", kind="review", status="queued", created_at=now))
        db.add(_queued_task("task", created_at=now))
        db.commit()
        assert main.claim_bounded_work(db, "worker") == (None, "job")
        assert db.get(CaseAiJob, "job").status == "running"
        assert db.get(Task, "task").status == "queued"


def test_second_claim_stops_when_the_single_slot_is_taken(worker_db_factory):
    """同一进程连续领取：第一条占满上限后，第二条保持排队。"""
    now = datetime.now(UTC)
    with worker_db_factory() as db:
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(_queued_task("first", created_at=now))
        db.add(_queued_task("second", created_at=now + timedelta(seconds=1)))
        db.commit()
        assert main.claim_bounded_work(db, "worker-a")[0] == "first"
        assert main.claim_bounded_work(db, "worker-b") == (None, None)
        assert db.get(Task, "first").status == "running"
        assert db.get(Task, "second").status == "queued"
        assert db.get(Task, "first").claimed_by_worker_id == "worker-a"


def test_running_page_ai_counts_toward_the_same_limit(worker_db_factory):
    """页面 AI 的 running 和 testcase 的 running 加在一起，不能各自再领一条。"""
    now = datetime.now(UTC)
    with worker_db_factory() as db:
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(CaseAiJob(
            id="busy", user_id="owner", kind="generate", status="running", created_at=now,
        ))
        db.add(_queued_task("waiting", created_at=now))
        db.commit()
        assert main.claim_bounded_work(db, "worker") == (None, None)
        assert db.get(Task, "waiting").status == "queued"


def test_rotation_makes_progress_with_continuous_imports_and_both_model_queues(worker_db_factory, monkeypatch):
    """导入始终可领时，页面 AI 和 Agent 仍各自前进；受限队列满额后允许导入。"""
    monkeypatch.setattr(main, "claim_next_dataset_import", lambda _db: ("import", "lease"))
    rotation = main.ClaimRotation()
    now = datetime.now(UTC)
    with worker_db_factory() as db:
        db.add(Setting(key="max_running_tasks", value=1))
        db.add(CaseAiJob(id="job", user_id="owner", kind="review", status="queued", created_at=now))
        db.add(_queued_task("task", created_at=now))
        db.commit()
        assert rotation.claim(db, "worker") == (None, None, ("import", "lease"))
        assert rotation.claim(db, "worker") == (None, "job", None)
        assert rotation.claim(db, "worker") == (None, None, ("import", "lease"))
        assert rotation.claim(db, "worker") == (None, None, ("import", "lease"))
        assert db.get(Task, "task").status == "queued"
        db.get(CaseAiJob, "job").status = "succeeded"
        db.commit()
        assert rotation.claim(db, "worker") == ("task", None, None)
