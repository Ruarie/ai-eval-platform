"""页面用例 AI 作业租约与过期结果边界回归。"""

from datetime import UTC, datetime, timedelta

from app import case_ai
from app.models import CaseAiJob


def test_expired_generate_job_skips_model(worker_db_factory, monkeypatch):
    """领取后已过期的生成作业不得继续调用模型。"""
    with worker_db_factory() as db:
        db.add(CaseAiJob(
            id="expired", user_id="owner", kind="generate", status="running",
            payload={"source_text": "登录需求", "max_count": 1},
            claim_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        ))
        db.commit()
    called = []
    monkeypatch.setattr(case_ai, "_run_generate", lambda *_args, **_kwargs: called.append(1) or {})
    case_ai.run_case_ai_job("expired")
    assert called == []
    with worker_db_factory() as db:
        assert db.get(CaseAiJob, "expired").status == "running"


def test_succeed_refuses_job_with_expired_lease(worker_db_factory):
    """模型返回时租约已过期，迟到结果不能覆盖回收语义写入成功。"""
    with worker_db_factory() as db:
        db.add(CaseAiJob(
            id="late", user_id="owner", kind="generate", status="running",
            payload={}, claim_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        ))
        db.commit()
    with worker_db_factory() as db:
        case_ai._succeed(db, "late", {"items": []})
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "late")
        assert job.status == "running"
        assert case_ai.recover_expired_case_ai_jobs(db) == 1
        db.refresh(job)
        assert job.status == "failed" and job.error_code == "TIMEOUT"


def test_recover_expired_jobs_handles_sqlite_naive_timestamp(worker_db_factory):
    """SQLite 读回的 naive 时间不能与 aware now 比较抛 TypeError 卡死 Worker。"""
    with worker_db_factory() as db:
        db.add(CaseAiJob(
            id="naive", user_id="owner", kind="review", status="running", payload={},
            claim_expires_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
        ))
        db.commit()
    with worker_db_factory() as db:
        assert case_ai.recover_expired_case_ai_jobs(db) == 1
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "naive")
        assert job.status == "failed" and job.error_code == "TIMEOUT"
        assert job.claim_expires_at is None
