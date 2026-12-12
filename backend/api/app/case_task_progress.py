"""把用例集当前状态投影到任务进度，不回写历史行。"""

from __future__ import annotations

from shared.case_task_progress import project_case_progress, public_generation_scope

from .models import CaseSet, Task, TaskEvent


def generation_scopes_by_task(db, session_id: str) -> dict[str, dict]:
    """读取本会话已保存的用例生成范围，只返回可展示的裁剪和批次事实。"""
    if not session_id:
        return {}
    rows = db.query(Task.id, Task.result).filter(
        Task.session_id == session_id, Task.kind == "testcase",
    ).all()
    scopes = {}
    for task_id, result in rows:
        raw = result.get("generation_scope") if isinstance(result, dict) else None
        scope = public_generation_scope(raw)
        if scope:
            scopes[task_id] = scope
    return scopes


def case_set_status_for_task(db, task: Task) -> str | None:
    """读取关联用例集状态。非用例任务、缺失或异常状态都不推断为已入库。"""
    if getattr(task, "kind", None) != "testcase":
        return None
    result = task.result if isinstance(task.result, dict) else {}
    set_id = result.get("case_set_id")
    case_set = None
    if isinstance(set_id, str) and set_id.strip():
        case_set = db.query(CaseSet).filter(CaseSet.id == set_id).first()
    if case_set is None and getattr(task, "id", None):
        case_set = db.query(CaseSet).filter(CaseSet.task_id == task.id).first()
    status = getattr(case_set, "status", None)
    return status if isinstance(status, str) else None


def project_task_progress(db, task: Task) -> dict:
    """详情和状态查询使用的进度副本，不修改任务行。"""
    progress = task.progress if isinstance(task.progress, dict) else {}
    return project_case_progress(progress, case_set_status_for_task(db, task))


def record_case_outcome(db, task: Task | None, case_set_status: str) -> None:
    """确认、废弃或删除草稿时，把仍写着等待入库的进度改成当前结果。

    只改这一句固定文案。超时取消等已写入的其它说明保持不变，也不追加重复事件。
    """
    if task is None:
        return
    progress = dict(task.progress or {})
    projected = project_case_progress(progress, case_set_status)
    if projected.get("message") == progress.get("message"):
        return
    task.progress = projected
    db.add(
        TaskEvent(
            task_id=task.id,
            event="case_confirmed" if case_set_status == "confirmed" else "case_cancelled",
            level="ok" if case_set_status == "confirmed" else "info",
            message=projected.get("message"),
            payload={"case_set_status": case_set_status},
        )
    )
