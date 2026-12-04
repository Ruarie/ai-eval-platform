"""AI 评审只批准被评审的修订，使用真实隔离 ORM 测试编辑竞态。"""

import json
from types import SimpleNamespace

import pytest

from app import case_ai
from app.models import CaseAiJob, CaseItem, CaseReviewRun, CaseSet, ProtocolProfile, Setting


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
            CaseAiJob(id="job", user_id="owner", kind="review", status="running", payload={"case_set_id": "set",
                      "revision": queued_revision, "source_text": "FR-301 非属主不能审批 P0", "strategy_weights": {"negative": 100}}),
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
