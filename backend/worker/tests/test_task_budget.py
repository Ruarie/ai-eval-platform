"""用例任务按管理设置里的美元上限记账，超限后停止且不落用例草稿。"""

from datetime import timedelta
from types import SimpleNamespace

from app import testcase
from app.models import CaseItem, CaseSet, ProtocolProfile, Setting, Task, UsageLedger, utcnow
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
