"""用例生成记录的只读聚合与安全投影，不合并或迁移两条执行队列。"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any

from sqlalchemy import case, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from ..errors import AppError, ErrorCode
from ..models import CaseAiJob, CaseSet, Task, User

KINDS = {"generate", "compare", "review"}
STATUSES = {"queued", "running", "awaiting_case_confirm", "succeeded", "failed", "cancelled"}
TERMINAL = {"succeeded", "failed", "cancelled"}
STRATEGIES = {"positive", "negative", "boundary", "equivalence", "state", "scenario"}


def _number(value: Any) -> int | float | None:
    """只展示后台实际数值，布尔值、非有限值和负数不构成进度证据。"""
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    return value


def public_progress(value: Any) -> dict[str, Any] | None:
    """裁剪固定进度字段，未知进度不估算成零或成功百分比。"""
    if not isinstance(value, dict):
        return None
    result = {key: number for key in ("done", "total", "percent")
              if (number := _number(value.get(key))) is not None}
    if "percent" in result and result["percent"] > 100:
        result.pop("percent")
    if isinstance(value.get("message"), str):
        result["message"] = value["message"][:500]
    return result or None


def public_error(code: Any, message: Any) -> dict[str, str]:
    """保留已归一错误；历史诊断中的地址、凭据或堆栈不原样回传。"""
    known = {item.value for item in ErrorCode}
    safe_code = code if isinstance(code, str) and code in known else "INTERNAL"
    safe_message = message if isinstance(message, str) else "用例处理失败，请查看详情或重试"
    if re.search(r"https?://|sk-|bearer\s|api[_ -]?key|authorization|traceback|postgresql://|File \"", safe_message, re.I):
        safe_message = "用例处理失败，请检查模型配置或联系管理员"
    return {"code": safe_code, "message": safe_message[:500]}


def list_generation_records(
    db: Session, user_id: str, *, kind: str | None = None,
    status: str | None = None, q: str | None = None, offset: int = 0, limit: int = 50,
    can_cancel_any: bool = False,
) -> dict[str, Any]:
    """服务端 UNION 后筛选、计数和分页，保持全员任务与私有作业的既有边界。

    ``can_cancel_any`` 仅由路由按当前账号的 Owner/Admin 角色传入；页面 AI 作业
    仍只允许发起者本人读取与重试，不因角色扩大私有作业范围。
    """
    if kind is not None and kind not in KINDS or status is not None and status not in STATUSES:
        raise AppError(ErrorCode.VALIDATION, "生成记录筛选条件无效")
    if not 1 <= limit <= 100 or offset < 0 or q is not None and len(q) > 100:
        raise AppError(ErrorCode.VALIDATION, "生成记录分页或关键词无效")

    # 旧任务有时没有 result.case_set_id；只取最近一份集合，避免一对多 JOIN 重复任务。
    fallback_set = (select(CaseSet.id).where(CaseSet.task_id == Task.id)
                    .order_by(CaseSet.created_at.desc(), CaseSet.id).limit(1)
                    .correlate(Task).scalar_subquery())
    task_set_id = func.coalesce(Task.result["case_set_id"].as_string(), fallback_set)
    task_rows = (
        select(
            Task.id.label("id"), literal("task").label("source"), literal("generate").label("kind"),
            Task.status, Task.created_at, Task.started_at, Task.finished_at,
            Task.created_by.label("creator_id"), User.username.label("creator_name"),
            CaseSet.id.label("case_set_id"), CaseSet.name.label("case_set_name"),
            CaseSet.status.label("case_set_status"), Task.progress.label("progress"),
            Task.result["error_code"].as_string().label("error_code"),
            Task.result["error_message"].as_string().label("error_message"),
            CaseSet.id.is_not(None).label("has_result"),
        ).select_from(Task).outerjoin(User, User.id == Task.created_by)
        .outerjoin(CaseSet, (CaseSet.id == task_set_id) & CaseSet.deleted_at.is_(None))
        .where(Task.kind == "testcase")
    )
    job_set_id = case(
        (CaseAiJob.kind == "review", CaseAiJob.payload["case_set_id"].as_string()),
        else_=CaseAiJob.result["saved_case_set_id"].as_string(),
    )
    job_rows = (
        select(
            CaseAiJob.id.label("id"), literal("case_ai").label("source"), CaseAiJob.kind,
            CaseAiJob.status, CaseAiJob.created_at, CaseAiJob.started_at, CaseAiJob.finished_at,
            CaseAiJob.user_id.label("creator_id"), User.username.label("creator_name"),
            CaseSet.id.label("case_set_id"), CaseSet.name.label("case_set_name"),
            CaseSet.status.label("case_set_status"), literal(None, type_=Task.progress.type).label("progress"),
            CaseAiJob.error_code, CaseAiJob.error_message,
            ((CaseAiJob.status == "succeeded") & (CaseAiJob.result != {})).label("has_result"),
        ).select_from(CaseAiJob).outerjoin(User, User.id == CaseAiJob.user_id)
        .outerjoin(CaseSet, (CaseSet.id == job_set_id) & CaseSet.deleted_at.is_(None))
        .where(CaseAiJob.user_id == user_id)
    )
    records = union_all(task_rows, job_rows).subquery("generation_records")
    conditions = []
    if kind is not None:
        conditions.append(records.c.kind == kind)
    if status is not None:
        conditions.append(records.c.status == status)
    if q and q.strip():
        # 关键词按字面匹配，不能把 % 或 _ 当成通配符扩大结果集。
        needle = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conditions.append(or_(*(records.c[key].ilike(needle, escape="\\")
                                for key in ("id", "creator_name", "case_set_name"))))
    total = db.scalar(select(func.count()).select_from(records).where(*conditions)) or 0
    rows = db.execute(select(records).where(*conditions)
                      .order_by(records.c.created_at.desc(), records.c.source, records.c.id)
                      .offset(offset).limit(limit)).mappings().all()
    items = []
    for row in rows:
        item = dict(row)
        code, message = item.pop("error_code"), item.pop("error_message")
        item["error"] = public_error(code, message) if item["status"] == "failed" else None
        item["progress"] = public_progress(item["progress"])
        owner = item["creator_id"] == user_id
        item["can_cancel"] = (
            (owner or can_cancel_any)
            and item["source"] == "task"
            and item["status"] not in TERMINAL
        )
        item["can_retry"] = owner and item["status"] in TERMINAL and (
            item["kind"] != "review" or item["case_set_id"] is not None)
        items.append(item)
    return {"items": items, "total": total}


def public_job_request(payload: Any) -> dict[str, Any]:
    """详情仅投影恢复候选所需字段，拒绝任意嵌套配置或凭据透传。"""
    if not isinstance(payload, dict):
        return {}
    result: dict[str, Any] = {}
    if isinstance(payload.get("source_text"), str):
        result["source_text"] = payload["source_text"][:20_000]
    # 确认索引仅公开固定字段，禁止任意嵌套配置通过历史详情回显。
    if isinstance(payload.get("source_sha256"), str) and re.fullmatch(r"[a-f0-9]{64}", payload["source_sha256"]):
        result["source_sha256"] = payload["source_sha256"]
    rows = payload.get("confirmed_requirements")
    if isinstance(rows, list):
        projected: list[dict[str, Any]] = []
        seen: set[str] = set()
        evidence_size = 0
        source = result.get("source_text", "")
        # 坏历史不能扩大本轮范围；重复/超量条目直接剔除，不截短成虚假原文。
        for row in rows[:80]:
            if not (
                isinstance(row, dict) and all(isinstance(row.get(key), str) for key in ("id", "title", "evidence"))
                and type(row.get("start")) is int and type(row.get("end")) is int
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,39}", row["id"])
                and 0 < len(row["title"].strip()) <= 300 and len(row["title"]) <= 300
                and 0 < len(row["evidence"].strip()) <= 2000 and len(row["evidence"]) <= 2000
                and 0 <= row["start"] < row["end"] <= len(source)
                and source[row["start"]:row["end"]] == row["evidence"]
            ):
                continue
            if row["id"] in seen or evidence_size + len(row["evidence"]) > 20_000:
                continue
            projected.append({"id": row["id"], "title": row["title"], "evidence": row["evidence"],
                              "start": row["start"], "end": row["end"]})
            seen.add(row["id"])
            evidence_size += len(row["evidence"])
        result["confirmed_requirements"] = projected
    if type(payload.get("source_truncated")) is bool:
        result["source_truncated"] = payload["source_truncated"]
    if type(payload.get("max_count")) is int:
        result["max_count"] = payload["max_count"]
    if isinstance(payload.get("strategy_weights"), dict):
        result["strategy_weights"] = {key: value for key, value in payload["strategy_weights"].items()
                                      if key in STRATEGIES and type(value) is int}
    ids = payload.get("profile_ids")
    if isinstance(ids, list) and all(isinstance(value, str) and len(value) <= 64 for value in ids):
        result["profile_ids"] = ids[:2]
    if isinstance(payload.get("case_set_id"), str):
        result["case_set_id"] = payload["case_set_id"][:64]
    if type(payload.get("revision")) is int:
        result["revision"] = payload["revision"]
    return result


def lock_adoption_job(db: Session, job_id: str | None, user_id: str) -> CaseAiJob | None:
    """只允许本人已成功生成/对比作业关联人工采纳，保存失败时由同一事务回滚。"""
    if job_id is None:
        return None
    job = (db.query(CaseAiJob).filter(CaseAiJob.id == job_id, CaseAiJob.user_id == user_id)
           .populate_existing().with_for_update().first())
    if job is None:
        raise AppError(ErrorCode.NOT_FOUND, "AI 作业不存在")
    if job.status != "succeeded" or job.kind not in {"generate", "compare"}:
        raise AppError(ErrorCode.VALIDATION, "只能关联已成功的生成或对比作业")
    return job


def record_adoption(job: CaseAiJob | None, set_id: str) -> None:
    """记录最近一次人工采纳的结果入口，不改变任务状态或任何用例质量事实。"""
    if job is not None:
        result = deepcopy(job.result) if isinstance(job.result, dict) else {}
        job.result = {**result, "saved_case_set_id": set_id}
