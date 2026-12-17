"""用例任务按管理设置里的美元上限记账，超限后停止且不落用例草稿。"""

from datetime import timedelta
from threading import Event, Lock, current_thread
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from app import task_budget, testcase
from app.models import CaseItem, CaseSet, ProtocolProfile, Setting, Task, UsageLedger, utcnow
from app.protocol import ProtocolCallError
from app.task_budget import budget_exceeded, record_model_usage


def _prepare(db, *, max_usd=5, price=0.002, max_count=2):
    """放入一条正在执行的用例任务，以及预算和协议档设置。"""
    db.add(ProtocolProfile(
        id="profile", name="local", protocol="openai_chat",
        base_url="https://example.test", model="local",
    ))
    db.add(Setting(key="agent_profile_id", value="profile"))
    db.add(Setting(key="default_max_usd", value=max_usd))
    db.add(Setting(key="stress", value={"price_per_1k_tokens": price}))
    db.add(Task(
        id="task", kind="testcase", status="running", created_by="owner",
        claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
        config={"case_source": {"text": "登录需求"}, "max_count": max_count},
    ))
    db.commit()


def _patch_model(monkeypatch, calls, usage):
    """不访问网络。usage 为 None 时表示上游没有返回用量。"""
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    monkeypatch.setattr(testcase, "BATCH_PARALLELISM", 1)

    def model(**_kwargs):
        calls.append(1)
        payload = {
            "text": (
                '[{"name":"登录成功","strategy":"正向","priority":"HX",'
                '"steps":"1.填写账号；2.提交登录","expected":"进入工作台"}]'
            ),
        }
        if usage is not None:
            payload["usage"] = usage
        return SimpleNamespace(**payload)

    monkeypatch.setattr(testcase, "call_protocol", model)


def test_real_usage_under_the_limit_is_written_and_generation_continues(worker_db_factory, monkeypatch):
    """有实测 token 且未超限时写入台账，任务仍进入待确认。"""
    calls = []
    with worker_db_factory() as db:
        _prepare(db)
    _patch_model(monkeypatch, calls, {"prompt_tokens": 30, "completion_tokens": 70, "total_tokens": 100})
    testcase.run_testcase("task")
    assert calls == [1]
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        row = db.query(UsageLedger).one()
        assert row.task_id == "task" and row.profile_id == "profile"
        assert (row.prompt_tokens, row.completion_tokens, row.total_tokens) == (30, 70, 100)
        assert row.est_cost_usd == 100 / 1000 * 0.002
        assert db.query(CaseSet).count() == 1


def test_usage_over_the_configured_limit_stops_the_task(worker_db_factory, monkeypatch):
    """超过 default_max_usd 后不再调下一批，任务失败为 BUDGET_EXCEEDED，不落草稿。"""
    calls = []
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.5, price=1, max_count=16)
    _patch_model(
        monkeypatch, calls,
        {"prompt_tokens": 400, "completion_tokens": 600, "total_tokens": 1000},
    )
    testcase.run_testcase("task")
    assert calls == [1]
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed"
        assert task.result["error_code"] == "BUDGET_EXCEEDED"
        assert "0.5" in task.result["error_message"]
        assert db.query(CaseSet).count() == 0
        assert db.query(CaseItem).count() == 0
        row = db.query(UsageLedger).one()
        assert row.total_tokens == 1000
        assert row.est_cost_usd == 1


def test_missing_usage_does_not_invent_a_ledger_row(worker_db_factory, monkeypatch):
    """上游没给用量时不记 0，也不因此熔断。"""
    calls = []
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.01, price=1)
    _patch_model(monkeypatch, calls, None)
    testcase.run_testcase("task")
    assert calls == [1]
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        assert db.query(UsageLedger).count() == 0


def test_budget_comparison_allows_the_exact_limit(worker_db_factory):
    """刚好等于上限不停；大于上限才停。布尔 token 不记账。"""
    assert budget_exceeded(5, 5) is False
    assert budget_exceeded(5.01, 5) is True
    with worker_db_factory() as db:
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            config={}, progress={}, result={},
        ))
        db.add(Setting(key="default_max_usd", value=1))
        db.add(Setting(key="stress", value={"price_per_1k_tokens": 1}))
        db.commit()
        assert record_model_usage(
            db, "task", "profile",
            {"prompt_tokens": True, "completion_tokens": 1, "total_tokens": 1},
            available=True,
        ) is None
        assert db.query(UsageLedger).count() == 0
        cost, limit = record_model_usage(
            db, "task", "profile",
            {"prompt_tokens": 1000, "completion_tokens": 0, "total_tokens": 0},
            available=True,
        )
        assert (cost, limit) == (1, 1)
        assert budget_exceeded(cost, limit) is False


def test_budget_limits_rereads_changed_settings_in_same_session(worker_db_factory):
    """任务运行中修改上限/单价后，同一 Session 下一批必须按新值估算。"""
    from app.task_budget import budget_limits

    with worker_db_factory() as db:
        _prepare(db, max_usd=5, price=0.002)
    with worker_db_factory() as reader, worker_db_factory() as writer:
        assert budget_limits(reader) == (5.0, 0.002)
        db_reader = reader.query(Setting).filter(Setting.key == "default_max_usd").one()
        assert db_reader.value == 5
        db_writer = writer.query(Setting).filter(Setting.key == "default_max_usd").one()
        db_writer.value = 1.5
        stress = writer.query(Setting).filter(Setting.key == "stress").one()
        stress.value = {"price_per_1k_tokens": 0.5}
        writer.commit()
        assert budget_limits(reader) == (1.5, 0.5)


def _reply(tokens, *, truncated=False):
    """模拟带完整可恢复行的模型响应，缺失用量时协议层会补零。"""
    text = '[{"name":"登录成功","strategy":"正向","priority":"HX","steps":"提交","expected":"进入工作台"}]'
    n = tokens or 0
    usage = {"prompt_tokens": n // 2, "completion_tokens": n - n // 2, "total_tokens": n}
    return SimpleNamespace(
        text=text[:-1] + ',{"name":"未完' if truncated else text,
        finish_reason="length" if truncated else "stop",
        usage=usage, raw={} if tokens is None else {"usage": usage},
    )


@pytest.mark.parametrize(("first", "retry", "expected_calls", "total", "failed"), [
    (1000, "timeout", 1, 1000, True),
    (1000, None, 1, 1000, True),
    (1000, 20, 1, 1000, True),
    (200, "timeout", 2, 200, False),
    (200, None, 2, 200, False),
    (None, 600, 2, 600, True),
    (None, None, 2, None, False),
    (200, 300, 2, 500, False),
    (200, 301, 2, 501, True),
])
def test_retry_accounts_each_known_attempt(
    worker_db_factory, monkeypatch, first, retry, expected_calls, total, failed,
):
    """重试前就能拦截超限，失败或未返回用量只影响本次请求，正常重试不能双记。"""
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.5, price=1)
    calls = []
    _patch_model(monkeypatch, calls, None)

    def model(**_kwargs):
        """第二次调用时检查首轮已知用量已独立落库。"""
        calls.append(1)
        if len(calls) == 1:
            return _reply(first, truncated=True)
        with worker_db_factory() as db:
            assert db.query(UsageLedger.total_tokens).scalar() == first
        if retry == "timeout":
            raise ProtocolCallError("TIMEOUT", "模拟重试超时")
        return _reply(retry)

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")
    assert len(calls) == expected_calls
    with worker_db_factory() as db:
        assert db.query(UsageLedger.total_tokens).scalar() == total
        assert db.query(CaseSet).count() == (0 if failed else 1)
        task = db.get(Task, "task")
        assert task.status == ("failed" if failed else "awaiting_case_confirm")
        if failed:
            assert task.result["error_code"] == "BUDGET_EXCEEDED"


def test_inflight_usage_after_budget_stop_never_retries_or_changes_terminal(worker_db_factory, monkeypatch):
    """同一任务两批在途，主循环停止后返回的第二批仍应记账，不能触发截断重试。"""
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.5, price=1, max_count=16)
    calls = []
    _patch_model(monkeypatch, calls, None)
    monkeypatch.setattr(testcase, "BATCH_PARALLELISM", 2)
    ready, resume, lock = Event(), Event(), Lock()

    def model(**_kwargs):
        """按事件控制顺序，不依赖固定的调度延迟。"""
        with lock:
            ordinal = len(calls)
            calls.append(current_thread())
        if ordinal == 0:
            assert ready.wait(10)
            return _reply(1000)
        ready.set()
        assert resume.wait(10)
        return _reply(250, truncated=True)

    monkeypatch.setattr(testcase, "call_protocol", model)
    try:
        testcase.run_testcase("task")
        with worker_db_factory() as db:
            assert db.get(Task, "task").result["error_code"] == "BUDGET_EXCEEDED"
            assert db.query(UsageLedger.total_tokens).scalar() == 1000
    finally:
        resume.set()
        for thread in calls:
            thread.join(10)
            assert not thread.is_alive()
    assert len(calls) == 2
    with worker_db_factory() as db:
        assert db.get(Task, "task").result["error_code"] == "BUDGET_EXCEEDED"
        assert db.query(CaseSet).count() == 0
        row = db.query(UsageLedger).one()
        assert (row.total_tokens, row.est_cost_usd) == (1250, 1.25)


@pytest.mark.parametrize("change", ["cancelled", "expired", "reclaimed"])
def test_interrupted_task_records_usage_without_retry_or_new_result(worker_db_factory, monkeypatch, change):
    """首次请求在途时被取消、租约过期或接管，原执行者只能记录已发生的用量。"""
    with worker_db_factory() as db:
        _prepare(db)
    calls = []
    _patch_model(monkeypatch, calls, None)

    def model(**_kwargs):
        """模拟执行期间另一事务取消任务或更改租约。"""
        calls.append(1)
        with worker_db_factory.begin() as db:
            task = db.get(Task, "task")
            if change == "cancelled":
                task.status = "cancelled"
            elif change == "expired":
                task.claim_expires_at = utcnow() - timedelta(seconds=1)
            else:
                task.claimed_by_worker_id = "other-worker"
        return _reply(100, truncated=True)

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")
    assert len(calls) == 1
    with worker_db_factory() as db:
        assert db.query(UsageLedger.total_tokens).scalar() == 100
        assert db.get(Task, "task").status == ("cancelled" if change == "cancelled" else "running")
        assert db.query(CaseSet).count() == 0


def test_known_overage_blocks_resumed_task_before_first_call(worker_db_factory, monkeypatch):
    """不同协议档的历史台账也属于同一任务，接续执行不能先请求再判断。"""
    calls = []
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.5, price=1)
    with worker_db_factory.begin() as db:
        db.add(UsageLedger(task_id="task", profile_id="earlier", total_tokens=501))
    _patch_model(monkeypatch, calls, None)
    testcase.run_testcase("task")
    assert calls == []
    with worker_db_factory() as db:
        assert db.get(Task, "task").result["error_code"] == "BUDGET_EXCEEDED"
        assert db.query(UsageLedger.total_tokens).scalar() == 501
        assert db.query(CaseSet).count() == 0


def test_combined_cost_at_limit_avoids_rounding_overage(worker_db_factory):
    """多协议档累计 0.1 和 0.2 美元时，不因浮点加和误差超过 0.3。"""
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.3, price=1)
        for profile, tokens in (("one", 100), ("two", 200)):
            cost, limit = record_model_usage(
                db, "task", profile,
                {"prompt_tokens": tokens, "completion_tokens": 0, "total_tokens": tokens},
                available=True,
            )
        assert cost == limit == 0.3
        assert not budget_exceeded(cost, limit)


def test_retry_billing_error_cannot_salvage_a_draft(worker_db_factory, monkeypatch, caplog):
    """第二次记账失败时保留首轮已提交用量，整单失败，日志不带 SQL 或参数。"""
    calls = []
    with worker_db_factory() as db:
        _prepare(db)
    _patch_model(monkeypatch, calls, None)

    def model(**_kwargs):
        """首轮存在可抢救的完整行。"""
        calls.append(1)
        return _reply(100, truncated=len(calls) == 1)

    def write(*args, **kwargs):
        """模拟真实驱动异常，错误自带非平台 code。"""
        if len(calls) == 2:
            raise OperationalError("SQL_SENTINEL", {"key": "PARAM_SENTINEL"}, RuntimeError())
        return record_model_usage(*args, **kwargs)

    monkeypatch.setattr(testcase, "call_protocol", model)
    monkeypatch.setattr(task_budget, "record_model_usage", write)
    testcase.run_testcase("task")
    assert len(calls) == 2
    with worker_db_factory() as db:
        assert db.get(Task, "task").result["error_code"] == "INTERNAL"
        assert db.query(UsageLedger.total_tokens).scalar() == 100
        assert not db.query(CaseSet).count()
    assert "SQL_SENTINEL" not in caplog.text and "PARAM_SENTINEL" not in caplog.text


def test_reassignment_between_receipt_and_failure_preserves_new_owner(worker_db_factory, monkeypatch):
    """超限回执已提交、落失败前任务被接管，必须在行锁内再次核验归属。"""
    with worker_db_factory() as db:
        _prepare(db, max_usd=0.5, price=1)
    calls = []
    _patch_model(monkeypatch, calls, {
        "prompt_tokens": 300, "completion_tokens": 300, "total_tokens": 600,
    })
    lock_task = testcase.claim_running_task_for_terminal_write

    def reassign(db, task_id):
        """在旧执行者即将获取终态写锁前完成接管。"""
        with worker_db_factory.begin() as writer:
            writer.get(Task, task_id).claimed_by_worker_id = "new-worker"
        return lock_task(db, task_id)

    monkeypatch.setattr(testcase, "claim_running_task_for_terminal_write", reassign)
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "running" and task.claimed_by_worker_id == "new-worker"
        assert db.query(UsageLedger.total_tokens).scalar() == 600
        assert not db.query(CaseSet).count()
