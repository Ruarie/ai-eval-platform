"""AI 评审只批准被评审的修订，使用真实隔离 ORM 测试编辑竞态。"""

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app import case_ai
from app.models import CaseAiJob, CaseItem, CaseReviewRun, CaseSet, ProtocolProfile, Setting, utcnow


def prepare(factory, *, queued_revision=3):
    """构造一份完整草稿和运行中评审，数据仅落在测试夹具数据库。"""
    with factory() as db:
        db.add_all([
            CaseSet(id="set", name="权限草稿", created_by="owner", revision=3,
                    checks=[{"level": "warning", "code": "prior", "message": "保留提示"}]),
            CaseItem(id="case", case_set_id="set", name="FR-301 拒绝他人审批", module="工单", submodule="部门审批", priority="HX", strategy="反向",
                     feature_point="FR-301 属主权限", precondition="普通成员非工单属主",
                     steps="1. 打开工单\n" + "操作说明" * 40 + "\n2. 发起审批", expected="HTTP 403 且工单状态不变",
                     test_type="权限回归", extras={"审批角色": "部门负责人", "允许跨部门": False}),
            ProtocolProfile(id="profile", name="评审模型", protocol="openai_chat", model="unit", base_url="https://unit.invalid", usages=["agent"]),
            Setting(key="agent_profile_id", value="profile"),
            CaseAiJob(id="job", user_id="owner", kind="review", status="running",
                      required_capability="case_set:review", payload={"case_set_id": "set",
                      "revision": queued_revision, "source_text": "FR-301 非属主不能审批 P0", "strategy_weights": {"negative": 100}},
                      claim_expires_at=utcnow() + timedelta(minutes=5)),
        ])
        db.commit()


@pytest.mark.parametrize("queued_revision", [None, 2, "3"])
def test_stale_or_missing_revision_fails_before_model(worker_db_factory, monkeypatch, queued_revision):
    """旧队列及过期任务不能以当前修订替换曾经入队的评审目标。"""
    prepare(worker_db_factory, queued_revision=queued_revision)

    def reject_model(*_args, **_kwargs):
        """失效修订不得继续消耗模型调用。"""
        pytest.fail("失效修订不得调用模型")

    monkeypatch.setattr(case_ai, "_invoke", reject_model)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed" and job.error_code == "CONCURRENCY"
        assert db.query(CaseReviewRun).count() == 0
        assert not any(check.get("kind") == "ai_review" for check in db.get(CaseSet, "set").checks)


@pytest.mark.parametrize("edited", [False, True])
def test_review_checks_revision_after_wait_and_keeps_full_input(worker_db_factory, monkeypatch, edited):
    """模型等待期间另事务编辑时丢弃旧评分；未编辑时保留原提示并写当前修订。"""
    prepare(worker_db_factory)
    captured = []

    def complete_review(_profile, system, user, **_kwargs):
        """模拟模型返回前另一事务保存，检查前置及后半段步骤进了评审。"""
        captured.append((system, user))
        if edited:
            with worker_db_factory() as db:
                case_set = db.get(CaseSet, "set")
                case_set.revision += 1
                db.get(CaseItem, "case").steps = "1. 用户修改后的步骤"
                db.commit()
        return SimpleNamespace(text=json.dumps({"score": 85, "verdict": "pass", "summary": "通过", "issues": []}))

    monkeypatch.setattr(case_ai, "_invoke", complete_review)
    case_ai.run_case_ai_job("job")
    assert "普通成员非工单属主" in captured[0][1] and "2. 发起审批" in captured[0][1]
    assert "FR-301 属主权限" in captured[0][1] and "反向 100%" in captured[0][1]
    assert "部门审批" in captured[0][1] and "权限回归" in captured[0][1]
    assert "用例分类:HX" in captured[0][1] and "部门负责人" in captured[0][1]
    assert '"允许跨部门":false' in captured[0][1]
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        case_set = db.get(CaseSet, "set")
        assert any(check.get("code") == "prior" for check in case_set.checks)
        if edited:
            assert job.status == "failed" and job.error_code == "CONCURRENCY"
            assert case_set.revision == 4 and db.query(CaseReviewRun).count() == 0
            assert not any(check.get("kind") == "ai_review" for check in case_set.checks)
        else:
            assert job.status == "succeeded" and job.result["revision"] == 3
            assert db.query(CaseReviewRun).one().case_count == 1
            check = next(check for check in case_set.checks if check.get("kind") == "ai_review")
            assert check["revision"] == 3 and check["score"] == 85


def test_late_review_does_not_apply_after_lease_recovery(worker_db_factory, monkeypatch):
    """评审超时被回收后，迟到模型结果不能写入检查项或评审历史。"""
    prepare(worker_db_factory)

    def late_review(*_args, **_kwargs):
        """模型调用途中由另一个数据库会话回收过期租约。"""
        with worker_db_factory() as db:
            db.get(CaseAiJob, "job").claim_expires_at = None
            db.commit()
            assert case_ai.recover_expired_case_ai_jobs(db) == 1
        return SimpleNamespace(text=json.dumps({"score": 88, "verdict": "pass", "summary": "迟到", "issues": []}))

    monkeypatch.setattr(case_ai, "_invoke", late_review)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed" and job.error_code == "TIMEOUT"
        assert db.query(CaseReviewRun).count() == 0
        assert not any(check.get("kind") == "ai_review" for check in db.get(CaseSet, "set").checks)


@pytest.mark.parametrize("change", ["expired", "confirmed", "cancelled"])
def test_late_review_rechecks_lease_and_set_status(worker_db_factory, monkeypatch, change):
    """租约过期或集合先结束时，即使回收尚未运行也不能写入分数。"""
    prepare(worker_db_factory)

    def complete_after_change(*_args, **_kwargs):
        with worker_db_factory() as db:
            if change == "expired":
                db.get(CaseAiJob, "job").claim_expires_at = utcnow() - timedelta(seconds=1)
            else:
                db.get(CaseSet, "set").status = change
            db.commit()
        return SimpleNamespace(text=json.dumps({"score": 88, "verdict": "pass", "issues": []}))

    monkeypatch.setattr(case_ai, "_invoke", complete_after_change)
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "failed"
        assert job.error_code == ("TIMEOUT" if change == "expired" else "CONCURRENCY")
        assert db.query(CaseReviewRun).count() == 0
        assert not any(check.get("kind") == "ai_review" for check in db.get(CaseSet, "set").checks)


def test_review_commit_failure_rolls_back_history_checks_and_success(worker_db_factory, monkeypatch):
    """评分、历史与作业终态任一提交失败都不会留下半成功。"""
    prepare(worker_db_factory)
    monkeypatch.setattr(case_ai, "_invoke", lambda *_args, **_kwargs: SimpleNamespace(
        text=json.dumps({"score": 88, "verdict": "pass", "issues": []})
    ))

    def fail_review_commit(session):
        if any(isinstance(item, CaseReviewRun) for item in session.new):
            raise RuntimeError("测试事务中断")

    event.listen(Session, "before_commit", fail_review_commit)
    try:
        case_ai.run_case_ai_job("job")
    finally:
        event.remove(Session, "before_commit", fail_review_commit)
    with worker_db_factory() as db:
        assert db.get(CaseAiJob, "job").status == "failed"
        assert db.query(CaseReviewRun).count() == 0
        assert not any(check.get("kind") == "ai_review" for check in db.get(CaseSet, "set").checks)


def test_repeated_consumption_does_not_duplicate_review(worker_db_factory, monkeypatch):
    """同一个已完成作业再次消费不能再调用模型或新增历史。"""
    prepare(worker_db_factory)
    calls = []
    def complete(*_args, **_kwargs):
        calls.append(1)
        return SimpleNamespace(text=json.dumps({"score": 88, "verdict": "pass", "issues": []}))
    monkeypatch.setattr(case_ai, "_invoke", complete)
    case_ai.run_case_ai_job("job")
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        assert len(calls) == 1
        assert db.get(CaseAiJob, "job").status == "succeeded"
        assert db.query(CaseReviewRun).count() == 1


def test_review_retains_actual_usage_for_each_model_attempt(worker_db_factory, monkeypatch):
    """重试前后的实测用量分别保留，缺失的用量不伪造为零。"""
    prepare(worker_db_factory)
    responses = iter([
        SimpleNamespace(text="截断", finish_reason="length", raw={"usage": {"prompt_tokens": 10, "completion_tokens": 4}}),
        SimpleNamespace(text=json.dumps({"score": 88, "verdict": "pass", "issues": []}), finish_reason="stop", raw={}),
    ])
    monkeypatch.setattr(case_ai, "_caller", lambda _profile: lambda *_args, **_kwargs: next(responses))
    case_ai.run_case_ai_job("job")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        assert job.status == "succeeded"
        diagnostics = job.result["diagnostics"]
        assert diagnostics["elapsed_ms"] >= 0
        assert diagnostics["attempts"][0]["usage"] == {
            "prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14,
        }
        assert diagnostics["attempts"][1]["usage"] is None
        assert diagnostics["total_usage"] is None


@pytest.mark.parametrize("stage", ["expired", "boundary", "during", "retry", "updated", "valid", "unlimited"])
def test_review_checks_confirmation_clock_independently_of_job_lease(
    worker_db_factory, monkeypatch, stage,
):
    """用可控时钟覆盖入队后到期、首调跨过期限、截断重试及写回前期限变化。"""
    prepare(worker_db_factory)
    now = utcnow()
    deadline = now + timedelta(seconds=30)
    with worker_db_factory.begin() as db:
        draft = db.get(CaseSet, "set")
        original_checks = draft.checks
        draft.expires_at = {
            "expired": now - timedelta(seconds=1), "boundary": now, "unlimited": None,
        }.get(stage, deadline)
    monkeypatch.setattr(case_ai, "utcnow", lambda: now)
    calls = []

    def model(*_args, **_kwargs):
        """只推进草稿时钟，模拟调用期间过期，保留已产生的真实格式用量。"""
        nonlocal now
        calls.append(1)
        if stage in ("during", "retry"):
            now = deadline
        elif stage == "updated":
            with worker_db_factory.begin() as writer:
                writer.get(CaseSet, "set").expires_at = now - timedelta(seconds=1)
        return SimpleNamespace(
            text=json.dumps({"score": 87, "verdict": "pass", "summary": "测试", "issues": []}),
            finish_reason="length" if stage == "retry" else "stop",
            raw={"usage": {"prompt_tokens": 9, "completion_tokens": 2}},
        )

    monkeypatch.setattr(case_ai, "_caller", lambda _profile: model)
    case_ai.run_case_ai_job("job")
    assert len(calls) == (0 if stage in ("expired", "boundary") else 1)
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "job")
        if stage in ("valid", "unlimited"):
            assert job.status == "succeeded"
            assert db.query(CaseReviewRun).count() == 1
            return
        assert job.status == "failed" and job.error_code == "TIMEOUT"
        assert "确认" in job.error_message
        assert db.query(CaseReviewRun).count() == 0
        assert db.get(CaseSet, "set").checks == original_checks
        diagnostics = job.result["diagnostics"]
        assert len(diagnostics["attempts"]) == len(calls)
        if calls:
            assert diagnostics["total_usage"]["total_tokens"] == 11
        else:
            assert diagnostics["total_usage"] is None
