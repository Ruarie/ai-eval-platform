"""生成记录采用真实内存 ORM，验证分页、个人作业隔离、重试与采纳事务。"""

from copy import deepcopy
from datetime import timedelta

import pytest

from app.errors import AppError, ErrorCode
from app.models import CaseAiJob, CaseSet, Task, utcnow
from app.routers import cases as routes
from app.schemas import CaseSetFromCandidatesIn, CasesPayload
from app.services.generation_records import (
    list_generation_records,
    public_job_request,
    public_progress,
)
from tests import test_cases_audit as case_fixtures
from tests.test_cases_audit import (
    _actor,
    _add_case,
    _request,
)

# 复用仅含内存数据的 ORM 夹具，不另造生产数据库连接或第二套表结构。
cases_db = case_fixtures.cases_db


def _job(db, job_id="job", **overrides):
    """建立已裁剪来源的作业，所有敏感哨兵仅存在测试内存。"""
    row = CaseAiJob(**{
        "id": job_id, "user_id": "owner", "kind": "generate", "status": "succeeded",
        "payload": {"source_text": "FR-101 登录后可查询订单", "max_count": 10,
                    "strategy_weights": {"positive": 100}},
        "result": {"items": [{"name": "候选正文哨兵"}]}, **overrides,
    })
    db.add(row)
    db.commit()
    return row


def test_records_union_paginates_after_stable_sort_and_keeps_private_jobs(cases_db):
    """两种来源统一排序分页；其他成员的页面作业即便管理员也不扩大可读范围。"""
    now = utcnow()
    cases_db.add_all([
        Task(id="task", kind="testcase", status="running", created_by="other", created_at=now,
             config={"secret": "凭据哨兵"}, progress={"done": 1, "total": 3, "message": "第一批完成"}),
        Task(id="legacy", kind="benchmark", status="succeeded", created_by="owner", created_at=now),
    ])
    _job(cases_db, "new", created_at=now + timedelta(seconds=1))
    _job(cases_db, "same-time", created_at=now)
    _job(cases_db, "private", user_id="other", created_at=now + timedelta(seconds=2))
    first = list_generation_records(cases_db, "owner", limit=2)
    second = list_generation_records(cases_db, "owner", offset=2, limit=2)
    assert first["total"] == second["total"] == 3
    assert [row["id"] for row in first["items"] + second["items"]] == ["new", "same-time", "task"]
    task = second["items"][0]
    assert task["can_cancel"] is False
    assert task["creator_name"] == "other"
    assert task["progress"] == {"done": 1, "total": 3, "message": "第一批完成"}
    assert first["items"][0]["progress"] is None
    assert "凭据哨兵" not in str(first) + str(second)
    assert "候选正文哨兵" not in str(first) + str(second)


@pytest.mark.parametrize("query,expected", [
    ({"kind": "compare"}, ["cmp"]), ({"status": "failed"}, ["cmp"]),
    ({"q": "需求用例"}, ["cmp"]), ({"q": "own"}, ["gen", "cmp"]),
    ({"q": "%"}, []), ({"q": "_"}, []),
])
def test_records_filters_before_count_and_page(cases_db, query, expected):
    """计数与列表使用相同服务端条件，关键词中的通配符只按字面处理。"""
    now = utcnow()
    _job(cases_db, "gen", created_at=now + timedelta(seconds=1))
    _job(cases_db, "cmp", kind="compare", status="failed", created_at=now,
         result={"saved_case_set_id": "set"}, error_code="TIMEOUT", error_message="模型请求超时")
    result = list_generation_records(cases_db, "owner", **query)
    assert result["total"] == len(expected)
    assert [row["id"] for row in result["items"]] == expected


@pytest.mark.parametrize("query", [{"kind": "stress"}, {"status": "fake"}, {"limit": 101},
                                   {"limit": 0}, {"offset": -1}, {"q": "字" * 101}])
def test_records_rejects_invalid_filters(cases_db, query):
    """无效筛选不退化为无界全表读取。"""
    with pytest.raises(AppError) as caught:
        list_generation_records(cases_db, "owner", **query)
    assert caught.value.code == ErrorCode.VALIDATION


def test_deleted_result_set_has_no_link_and_task_is_not_duplicated(cases_db):
    """同任务多个历史集合最多一行，已删除结果不给可用链接。"""
    cases_db.add(Task(id="task", kind="testcase", status="succeeded", created_by="owner"))
    cases_db.add_all([
        CaseSet(id="old-set", name="旧集合", created_by="owner", task_id="task", created_at=utcnow() - timedelta(days=1)),
        CaseSet(id="deleted-set", name="已删除", created_by="owner", task_id="task", deleted_at=utcnow()),
    ])
    cases_db.commit()
    result = list_generation_records(cases_db, "owner")
    assert result["total"] == 1
    assert result["items"][0]["case_set_id"] is None
    assert result["items"][0]["has_result"] is False


def test_safe_detail_and_failure_projection(cases_db):
    """详情只恢复已声明来源字段，列表拒绝历史异常原文中的连接和凭据。"""
    job = _job(cases_db, status="failed", error_code="UPSTREAM",
               error_message="https://private.test?api_key=凭据哨兵", payload={
                   "source_text": "正文", "api_key": "凭据哨兵", "headers": {"Authorization": "凭据哨兵"},
                   "strategy_weights": {"positive": 100, "private_key": "凭据哨兵"},
               })
    detail = routes.get_case_ai_job(job.id, cases_db, _actor())
    assert detail["request"] == {"source_text": "正文", "strategy_weights": {"positive": 100}}
    assert "凭据哨兵" not in str(detail["error"])
    public = list_generation_records(cases_db, "owner")["items"][0]
    assert public["error"]["code"] == "UPSTREAM"
    assert "凭据哨兵" not in str(public)
    with pytest.raises(AppError) as caught:
        routes.get_case_ai_job(job.id, cases_db, type("Actor", (), {"id": "other"})())
    assert caught.value.code == ErrorCode.NOT_FOUND


def test_public_request_cannot_smuggle_nested_secrets():
    """已声明键也校验类型，嵌套任意字典不能混进安全投影。"""
    assert public_job_request({"source_text": {"key": "secret"}, "revision": True,
                               "profile_ids": [{"key": "secret"}]}) == {}
    assert public_progress({"percent": True, "done": -1, "total": float("inf"), "key": "secret"}) is None


@pytest.mark.parametrize("status", ["queued", "running"])
def test_retry_rejects_active_and_foreign_jobs_without_enqueue(cases_db, status):
    """活动作业与越权重试不会创建任何新作业。"""
    job = _job(cases_db, status=status)
    with pytest.raises(AppError) as caught:
        routes.retry_case_ai_job(job.id, cases_db, _actor())
    assert caught.value.code == ErrorCode.VALIDATION
    with pytest.raises(AppError) as caught:
        routes.retry_case_ai_job(job.id, cases_db, type("Actor", (), {"id": "other"})())
    assert caught.value.code == ErrorCode.NOT_FOUND
    assert cases_db.query(CaseAiJob).count() == 1


def test_retry_copies_only_validated_source_and_preserves_old_result(cases_db):
    """重试保留裁剪来源、条数与策略，旧结果不可变且新行不自动采纳。"""
    job = _job(cases_db)
    job.payload = {**job.payload, "source_truncated": True, "unused_key": "凭据哨兵"}
    cases_db.commit()
    original = deepcopy(job.result)
    response = routes.retry_case_ai_job(job.id, cases_db, _actor())
    fresh = cases_db.get(CaseAiJob, response["job_id"])
    assert fresh.id != job.id and fresh.status == "queued"
    assert fresh.payload["source_truncated"] is True
    assert fresh.payload["max_count"] == 10 and fresh.payload["strategy_weights"] == {"positive": 100}
    assert "unused_key" not in fresh.payload
    assert fresh.result == {} and job.result == original and job.status == "succeeded"


@pytest.mark.parametrize("payload", [{"source_text": ""}, {"source_text": "需求", "max_count": 81},
                                    {"source_text": "需求", "strategy_weights": {"positive": 50}},
                                    {"source_text": "需求"}, {"source_text": "需求", "max_count": 10}])
def test_retry_invalid_original_input_leaves_no_new_job(cases_db, payload):
    """失效的原输入必须重新填写，不偷偷应用默认值或放宽门禁。"""
    job = _job(cases_db, payload=payload)
    with pytest.raises(AppError):
        routes.retry_case_ai_job(job.id, cases_db, _actor())
    assert cases_db.query(CaseAiJob).count() == 1


def test_review_retry_uses_current_revision_and_rechecks_deleted_set(cases_db):
    """评审重试不能复制历史修订的通过证据，删除后也不能继续入队。"""
    _add_case(cases_db)
    cases_db.get(CaseSet, "set").revision = 7
    job = _job(cases_db, kind="review", payload={"case_set_id": "set", "revision": 1,
               "source_text": "需求", "source_truncated": True})
    response = routes.retry_case_ai_job(job.id, cases_db, _actor())
    assert cases_db.get(CaseAiJob, response["job_id"]).payload["revision"] == 7
    assert cases_db.get(CaseAiJob, response["job_id"]).payload["source_truncated"] is True
    cases_db.get(CaseSet, "set").deleted_at = utcnow()
    cases_db.commit()
    with pytest.raises(AppError):
        routes.retry_case_ai_job(job.id, cases_db, _actor())
    assert cases_db.query(CaseAiJob).count() == 2


def test_compare_retry_rechecks_profile_authorization(cases_db, monkeypatch):
    """个人模型失效时不替换或借用其它模型，拒绝前不产生新行。"""
    job = _job(cases_db, kind="compare")
    job.payload = {**job.payload, "profile_ids": ["a", "b"]}
    cases_db.commit()
    def reject(*args):
        """用鉴权拒绝模拟已经失去访问的个人模型。"""
        raise AppError(ErrorCode.UNAUTHORIZED, "模型不可用")
    monkeypatch.setattr(routes, "_load_compare_profiles", reject)
    with pytest.raises(AppError) as caught:
        routes.retry_case_ai_job(job.id, cases_db, _actor())
    assert caught.value.code == ErrorCode.UNAUTHORIZED
    assert cases_db.query(CaseAiJob).count() == 1


@pytest.mark.parametrize("new_set", [True, False])
def test_candidate_adoption_links_only_after_successful_save(cases_db, new_set):
    """采纳关联与草稿保存原子完成；没有附加质量通过或自动入库状态。"""
    job = _job(cases_db)
    content = {"name": "订单查询成功", "strategy": "正向", "priority": "HX", "steps": "提交订单号", "expected": "返回订单详情"}
    if new_set:
        response = routes.create_case_set_from_candidates(
            CaseSetFromCandidatesIn(name="新草稿", cases=[content], source_job_id=job.id),
            _request(), cases_db, _actor())
        set_id = response.id
    else:
        routes.save_cases("set", CasesPayload(cases=[content], expected_revision=0,
                          source_job_id=job.id), cases_db, _actor())
        set_id = "set"
    assert job.result["saved_case_set_id"] == set_id
    assert cases_db.get(CaseSet, set_id).status == "generated"
    assert job.status == "succeeded"
    assert list_generation_records(cases_db, "owner")["items"][0]["case_set_id"] == set_id


@pytest.mark.parametrize("overrides", [{"status": "running"}, {"kind": "review"}, {"user_id": "other"}])
def test_invalid_candidate_origin_does_not_create_draft(cases_db, overrides):
    """无效或越权关联使整个采纳回滚，不留下空集合。"""
    job = _job(cases_db, **overrides)
    with pytest.raises(AppError):
        routes.create_case_set_from_candidates(CaseSetFromCandidatesIn(name="无效来源", cases=[
            {"name": "候选", "strategy": "正向", "priority": "HX", "steps": "操作", "expected": "结果"},
        ], source_job_id=job.id), _request(), cases_db, _actor())
    assert cases_db.query(CaseSet).count() == 1
    assert "saved_case_set_id" not in cases_db.get(CaseAiJob, job.id).result


def test_adoption_commit_failure_rolls_back_link_and_entire_draft(cases_db, monkeypatch):
    """关联已赋值但事务提交失败，集合、正文与作业 JSON 全部恢复原值。"""
    job = _job(cases_db)
    original = deepcopy(job.result)
    def fail_commit():
        """仅模拟测试事务的提交失败，不修改任何外部数据库。"""
        raise RuntimeError("隔离提交失败")
    monkeypatch.setattr(cases_db, "commit", fail_commit)
    with pytest.raises(RuntimeError):
        routes.create_case_set_from_candidates(CaseSetFromCandidatesIn(name="失败草稿", cases=[
            {"name": "候选", "strategy": "正向", "priority": "HX", "steps": "操作", "expected": "结果"},
        ], source_job_id=job.id), _request(), cases_db, _actor())
    assert cases_db.query(CaseSet).count() == 1
    assert cases_db.get(CaseAiJob, job.id).result == original


def test_conflicting_save_never_changes_adoption_link(cases_db):
    """保存修订冲突先拒绝，旧关联与用例原文保持不变。"""
    _add_case(cases_db)
    job = _job(cases_db, result={"saved_case_set_id": "old-result"})
    with pytest.raises(AppError) as caught:
        routes.save_cases("set", CasesPayload(cases=[
            {"name": "新正文", "strategy": "正向", "priority": "HX"},
        ], expected_revision=9, source_job_id=job.id), cases_db, _actor())
    assert caught.value.code == ErrorCode.CONCURRENCY
    assert job.result["saved_case_set_id"] == "old-result"
    assert cases_db.get(CaseSet, "set").revision == 0


def test_http_records_and_retry_are_serializable_and_enforce_owner(cases_db):
    """固定路由不会被集合路径吞掉；真实 HTTP 重试只入队且不暴露个人作业。"""
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.deps import get_current_user
    from app.main import app

    job = _job(cases_db)
    _job(cases_db, "foreign", user_id="other")
    app.dependency_overrides[get_db] = lambda: cases_db
    app.dependency_overrides[get_current_user] = _actor
    try:
        # 不进入应用生命周期：本项只使用覆写的内存 Session，不连接引导数据库。
        client = TestClient(app)
        response = client.get("/api/case-sets/generation-records?limit=1")
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 1
        assert response.json()["items"][0]["id"] == job.id
        for query in ("limit=101", "offset=-1", "kind=stress", "status=fake"):
            assert client.get(f"/api/case-sets/generation-records?{query}").status_code == 400
        assert client.get("/api/case-sets/ai-jobs/foreign").status_code == 404
        assert client.post("/api/case-sets/ai-jobs/foreign/retry").status_code == 404
        response = client.post(f"/api/case-sets/ai-jobs/{job.id}/retry")
        assert response.status_code == 202, response.text
        queued = response.json()
        assert queued["job_id"] != job.id and queued["status"] == "queued"
        assert cases_db.get(CaseAiJob, queued["job_id"]).result == {}
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
