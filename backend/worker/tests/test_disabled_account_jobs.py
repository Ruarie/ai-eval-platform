"""停用或缺失发起账号的排队任务与页面 AI 作业不得继续调用模型。

覆盖 Worker 消费前复查：页面生成/评审与用例生成任务在账号不可用时以 NOT_FOUND
收束、零模型调用；缺失用户行时不写失败通知（避免用户外键失败回滚终态）。
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app import case_ai, testcase
from app.models import (
    CaseAiJob,
    CaseItem,
    CaseReviewRun,
    CaseSet,
    Notification,
    ProtocolProfile,
    Setting,
    Task,
    TaskEvent,
    User,
    utcnow,
)


def _sever_account(factory, mutation):
    """按场景停用或删除夹具默认种入的 owner 账号。"""
    with factory() as db:
        if mutation == "disabled":
            db.get(User, "owner").disabled = True
        else:
            db.delete(db.get(User, "owner"))
        db.commit()


def _prepare_job(factory, kind):
    """构造已领取的页面生成或评审作业；模型替身由各用例注入。"""
    with factory() as db:
        db.add(ProtocolProfile(
            id="profile", name="样例", model="unit", protocol="openai_chat",
            base_url="https://unit.invalid", usages=["agent"],
        ))
        db.add(Setting(key="agent_profile_id", value="profile"))
        if kind == "generate":
            db.add(CaseAiJob(
                id="job", user_id="owner", kind="generate", status="running",
                payload={
                    "source_text": "登录需求", "max_count": 1,
                    "strategy_weights": {"positive": 100},
                },
                claim_expires_at=utcnow() + timedelta(minutes=5),
            ))
        else:
            db.add(CaseSet(id="set", name="评审草稿", created_by="owner", revision=1))
            db.add(CaseItem(
                id="case", case_set_id="set", name="FR-001 登录成功",
                module="登录", priority="HX", strategy="正向",
                feature_point="FR-001 登录", steps="1. 打开登录页\n2. 提交正确账号",
                expected="进入工作台",
            ))
            db.add(CaseAiJob(
                id="job", user_id="owner", kind="review", status="running",
                required_capability="case_set:review",
                payload={
                    "case_set_id": "set", "revision": 1,
                    "source_text": "FR-001 登录成功 P0",
                },
                claim_expires_at=utcnow() + timedelta(minutes=5),
            ))
        db.commit()


@pytest.mark.parametrize("mutation", ["disabled", "missing-user"])
@pytest.mark.parametrize("kind", ["generate", "review"])
def test_unavailable_owner_job_fails_before_model(worker_db_factory, monkeypatch, kind, mutation):
    """停用或已删除账号的排队生成/评审直接以 NOT_FOUND 收束，不写结果或评审历史。"""
    _prepare_job(worker_db_factory, kind)
    _sever_account(worker_db_factory, mutation)
    monkeypatch.setattr(
        case_ai, "_run_generate", lambda *_a, **_k: pytest.fail("不可用账号不得继续生成"),
    )
    monkeypatch.setattr(
        case_ai, "_caller", lambda *_a, **_k: pytest.fail("不可用账号不得调用模型"),
    )
    monkeypatch.setattr(
        case_ai, "_invoke", lambda *_a, **_k: pytest.fail("不可用账号不得调用模型"),
    )
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == "NOT_FOUND"
        assert job.error_message == "发起账号不可用，作业未执行"
        assert db.query(CaseReviewRun).count() == 0
        if kind == "generate":
            assert db.query(CaseSet).count() == 0
        else:
            assert not any(
                check.get("kind") == "ai_review"
                for check in (db.get(CaseSet, "set").checks or [])
            )
        # 评审失败仍保留安全诊断，但不能留下任何模型尝试。
        diagnostics = (job.result or {}).get("diagnostics")
        if kind == "review":
            assert diagnostics is not None and diagnostics["attempts"] == []


def test_review_job_rejects_wrong_capability_snapshot_before_model(worker_db_factory, monkeypatch):
    """活跃账号的评审作业若能力码快照不匹配，必须在调用模型前以 DENIED 收束。"""
    _prepare_job(worker_db_factory, "review")
    with worker_db_factory.begin() as db:
        db.get(CaseAiJob, "job").required_capability = "account:active"
    monkeypatch.setattr(
        case_ai, "_invoke", lambda *_a, **_k: pytest.fail("能力码不匹配不得调用模型")
    )
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == "DENIED"
        assert db.query(CaseReviewRun).count() == 0


def test_active_owner_generate_job_still_succeeds(worker_db_factory, monkeypatch):
    """对照：活跃账号的页面生成作业仍正常调用模型并成功返回候选。"""
    _prepare_job(worker_db_factory, "generate")
    monkeypatch.setattr(
        case_ai, "_caller",
        lambda _profile: lambda system, user, **kwargs: SimpleNamespace(
            text='[{"name":"登录成功","strategy":"正向","priority":"HX","expected":"进入工作台"}]',
            finish_reason="stop",
        ),
    )
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "succeeded"
        assert len(job.result["items"]) == 1
        assert job.result["items"][0]["name"] == "登录成功"


def _prepare_task(factory):
    """放入一条已领取的用例生成任务，模型替身由用例注入。"""
    with factory() as db:
        db.add(ProtocolProfile(
            id="profile", name="样例", model="unit", protocol="openai_chat",
            base_url="https://unit.invalid", usages=["agent"],
        ))
        db.add(Setting(key="agent_profile_id", value="profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={"case_source": {"text": "登录需求"}, "max_count": 1},
        ))
        db.commit()


@pytest.mark.parametrize("mutation", ["disabled", "missing-user"])
def test_testcase_task_stops_when_owner_unavailable(worker_db_factory, monkeypatch, mutation):
    """停用/缺失账号的排队用例任务不调用模型；缺失用户时不写失败通知。"""
    _prepare_task(worker_db_factory)
    _sever_account(worker_db_factory, mutation)
    monkeypatch.setattr(
        testcase, "call_protocol", lambda *_a, **_k: pytest.fail("不可用账号不得调用模型"),
    )
    monkeypatch.setattr(
        testcase, "profile_connection",
        lambda *_a, **_k: pytest.fail("不可用账号不得读取模型凭据"),
    )
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed"
        assert task.result["error_code"] == "NOT_FOUND"
        assert task.result["error_message"] == "任务发起账号不可用，任务未执行"
        assert db.query(CaseSet).count() == 0
        assert db.query(CaseItem).count() == 0
        notifications = db.query(Notification).all()
        if mutation == "missing-user":
            # 用户行不存在时写通知会触发用户外键失败，终态不能依赖它提交。
            assert notifications == []
        else:
            assert len(notifications) == 1 and notifications[0].user_id == "owner"


@pytest.mark.parametrize("mutation", ["disabled", "missing-user", "active"])
def test_testcase_task_rechecks_owner_after_model_call(worker_db_factory, monkeypatch, mutation):
    """生成期间账号失效要按真实错误收尾，不能因缺失通知外键回滚或写出草稿。"""
    _prepare_task(worker_db_factory)
    monkeypatch.setattr(
        testcase, "profile_connection", lambda *_a, **_k: ("https://unit.invalid", "unit", "test")
    )
    monkeypatch.setattr(testcase, "read_profile_env", lambda *_: SimpleNamespace(full_url=False))

    def generate(**_kwargs):
        """在模型响应返回前提交另一个事务中的账号变更。"""
        if mutation != "active":
            _sever_account(worker_db_factory, mutation)
        return SimpleNamespace(
            text='[{"name":"登录成功","strategy":"正向","priority":"HX",'
                 '"steps":"输入账号后提交登录","expected":"进入工作台"}]',
            finish_reason="stop",
        )

    monkeypatch.setattr(testcase, "call_protocol", generate)
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        if mutation == "active":
            assert task.status == "awaiting_case_confirm"
            assert db.query(CaseSet).filter_by(task_id="task").count() == 1
            return
        assert task.status == "failed" and task.result["error_code"] == "NOT_FOUND"
        event = db.query(TaskEvent).filter_by(task_id="task", event="error").one()
        assert event.payload["code"] == "NOT_FOUND"
        assert db.query(CaseSet).count() == db.query(CaseItem).count() == 0
        notices = db.query(Notification).all()
        expected = [] if mutation == "missing-user" else [("owner", "task_failed")]
        assert [(row.user_id, row.type) for row in notices] == expected


def test_generate_job_rechecks_actor_after_model_call(worker_db_factory, monkeypatch):
    """模型调用期间账号被停用：生成结果不落库，作业以 NOT_FOUND 失败收尾。"""
    _prepare_job(worker_db_factory, "generate")

    def generate_and_disable(*_args, **_kwargs):
        _sever_account(worker_db_factory, "disabled")
        return {"items": [{"name": "不应落库", "strategy": "正向"}], "dropped": {}, "parse_stats": {}}

    monkeypatch.setattr(case_ai, "_run_generate", generate_and_disable)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == "NOT_FOUND"
        assert not (job.result or {}).get("items")


def test_generate_job_rechecks_actor_under_final_lock(worker_db_factory, monkeypatch):
    """模型返回后的预检查与最终持锁提交之间发生停用，仍不得写入成功结果。"""
    _prepare_job(worker_db_factory, "generate")
    monkeypatch.setattr(
        case_ai,
        "_run_generate",
        lambda *_a, **_k: {
            "items": [{"name": "不应提交", "strategy": "正向"}],
            "dropped": {},
            "parse_stats": {},
        },
    )
    real_lock = case_ai._lock_running

    def lock_and_disable(db, job_id, *, allow_expired=False):
        job = real_lock(db, job_id, allow_expired=allow_expired)
        if job is not None and not allow_expired:
            actor = db.get(User, "owner")
            if actor is not None:
                actor.disabled = True
                db.commit()
        return job

    monkeypatch.setattr(case_ai, "_lock_running", lock_and_disable)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == "NOT_FOUND"
        assert not (job.result or {}).get("items")


def test_review_job_rechecks_actor_before_writing_shared_results(worker_db_factory, monkeypatch):
    """模型调用期间账号被停用：AI 评审分数/历史不得写入共享用例集检查项。"""
    import json

    _prepare_job(worker_db_factory, "review")

    def invoke_and_disable(*_args, **_kwargs):
        _sever_account(worker_db_factory, "disabled")
        return SimpleNamespace(text=json.dumps({
            "score": 95, "verdict": "pass", "summary": "不应落库",
            "dimensions": {}, "issues": [],
        }))

    monkeypatch.setattr(case_ai, "_invoke", invoke_and_disable)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == "NOT_FOUND"
        case_set = db.get(CaseSet, "set")
        assert not any(
            isinstance(check, dict) and check.get("kind") == "ai_review"
            for check in (case_set.checks or [])
        )
        assert db.query(CaseReviewRun).count() == 0
