"""Worker 双模型消费权限与原文快照，仅使用临时 SQLite 和内存模型替身。"""

import json

import pytest
from shared.case_compare_workbench import prepare_source, source_digest

from app import case_ai
from app.models import CaseAiJob, ProtocolProfile, User


def _setup(factory, user_id="owner", **payload_overrides):
    """构造对比作业，复用夹具默认种入的 owner/other/admin 活跃成员。"""
    source = "FR-101 非属主不能审批订单"
    prepared = prepare_source(source)
    with factory() as db:
        db.add_all([
            ProtocolProfile(id="a", name="平台样例", model="configured-a", protocol="openai_chat",
                            base_url="https://unit.invalid", usages=["agent"], visibility="platform"),
            ProtocolProfile(id="b", name="个人样例", model="configured-b", protocol="openai_chat",
                            base_url="https://unit.invalid", usages=["agent"], visibility="personal", owner_id="owner"),
            CaseAiJob(id="compare", user_id=user_id, kind="compare", status="running", payload={
                "source_text": source, "source_sha256": prepared["source_sha256"],
                "confirmed_requirements": prepared["requirements"], "profile_ids": ["a", "b"],
                "max_count": 1, "strategy_weights": {"negative": 100}, "source_truncated": True,
                **payload_overrides,
            }),
        ])
        db.commit()
    return prepared


@pytest.mark.parametrize("mutation", ["disabled", "missing-user", "foreign-owner", "missing-profile", "usage-removed"])
def test_consume_rechecks_current_user_and_profile_before_model(worker_db_factory, monkeypatch, mutation):
    """入队后账号/模型权限被收回，不能凭旧授权继续调用或借用平台凭据。"""
    _setup(worker_db_factory)
    with worker_db_factory() as db:
        if mutation == "disabled":
            db.get(User, "owner").disabled = True
        elif mutation == "missing-user":
            db.delete(db.get(User, "owner"))
        elif mutation == "foreign-owner":
            db.get(ProtocolProfile, "b").owner_id = "other"
        elif mutation == "missing-profile":
            db.delete(db.get(ProtocolProfile, "b"))
        else:
            db.get(ProtocolProfile, "b").usages = []
        db.commit()
    monkeypatch.setattr(case_ai, "_caller", lambda *_args: pytest.fail("不可用账号/模型不得调用"))
    case_ai.run_case_ai_job("compare")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "compare")
        assert job.status == "failed" and job.error_code in {"NOT_FOUND", "VALIDATION"}
        assert not job.result


@pytest.mark.parametrize("overrides,code", [
    ({"source_sha256": source_digest("被更改的原文")}, "CONCURRENCY"),
    ({"confirmed_requirements": False}, "VALIDATION"),
    ({"confirmed_requirements": [{"id": "R", "title": "摘要", "evidence": "不在正文", "start": 0, "end": 4}]}, "VALIDATION"),
    ({"profile_ids": ["a", "a"]}, "VALIDATION"),
])
def test_bad_snapshot_or_same_profile_fails_before_caller(worker_db_factory, monkeypatch, overrides, code):
    """Worker 不接受坏证据、漂移指纹或重复模型，即使历史队列被破坏。"""
    _setup(worker_db_factory, **overrides)
    monkeypatch.setattr(case_ai, "_caller", lambda *_args: pytest.fail("坏快照不得调用"))
    case_ai.run_case_ai_job("compare")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "compare")
        assert job.status == "failed" and job.error_code == code


@pytest.mark.parametrize("user_id", ["owner"])
def test_success_preserves_evidence_actual_model_and_private_connection_in_memory(worker_db_factory, monkeypatch, user_id):
    """个人模型属主按归属规则生成，真实连接只留在模型调用内存，不持久化回显。"""
    prepared = _setup(worker_db_factory, user_id=user_id)
    calls = []

    def caller(profile):
        """替身模拟本档环境解析的实际 Model ID，全程不发请求。"""
        profile.model = "resolved-" + profile.id
        profile.base_url = "https://PRIVATE_SENTINEL.invalid"

        def call(system, user, **kwargs):
            """一次模型返回可执行 JSON 与规范化的供应商实测用量。"""
            calls.append((profile.id, system, user, kwargs))
            case = {"module": "订单", "submodule": "审批", "name": "非属主拒绝审批", "feature_point": "REQ-001 FR-101 属主",
                    "strategy": "反向", "priority": "HX", "precondition": "不是订单属主",
                    "steps": "1. 打开他人订单\n2. 点击审批", "expected": "HTTP 403 且状态不变", "test_type": "权限"}
            from types import SimpleNamespace
            return SimpleNamespace(text=json.dumps([case], ensure_ascii=False), finish_reason="stop",
                                   usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30})

        return call

    monkeypatch.setattr(case_ai, "_caller", caller)
    case_ai.run_case_ai_job("compare")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "compare")
        assert job.status == "succeeded"
        assert job.result["snapshot"]["confirmed_requirements"] == prepared["requirements"]
        assert job.result["source_truncated"] is True
        assert job.result["snapshot"]["source_truncated"] is True
        assert [row["model"] for row in job.result["runs"]] == ["resolved-a", "resolved-b"]
        assert "PRIVATE_SENTINEL" not in str(job.result)
        assert db.get(ProtocolProfile, "a").model == "configured-a"
        assert db.get(ProtocolProfile, "b").base_url == "https://unit.invalid"
    assert len(calls) == 2 and calls[0][1:3] == calls[1][1:3]


def test_admin_cannot_borrow_other_personal_profile_in_compare(worker_db_factory, monkeypatch):
    """Q-T：Admin 仅可看他人个人模型元数据，不能用于对比或借用其凭据。"""
    _setup(worker_db_factory, user_id="admin")
    monkeypatch.setattr(case_ai, "_caller", lambda *_args: pytest.fail("不可借用他人个人模型"))
    case_ai.run_case_ai_job("compare")
    with worker_db_factory() as db:
        job = db.get(CaseAiJob, "compare")
        assert job.status == "failed"
        assert job.error_code == "NOT_FOUND"
        assert not job.result
