"""用例进度文案投影：只改写生成当时的等待入库句。"""

from shared.case_task_progress import (
    AWAITING_CONFIRM_MESSAGE,
    attach_saved_generation_scope,
    generated_case_event_message,
    project_case_progress,
    project_case_progress_message,
    public_generation_scope,
)


def test_projection_covers_pending_confirmed_and_discarded_states():
    """草稿保持等待；已确认和已废弃改写固定句；其它说明不动。"""
    waiting = AWAITING_CONFIRM_MESSAGE
    event = generated_case_event_message(80)
    assert project_case_progress_message(waiting, "generated") == waiting
    assert project_case_progress_message(waiting, None) == waiting
    assert project_case_progress_message(waiting, "confirmed") == "用例已确认入库"
    assert project_case_progress_message(waiting, "cancelled") == "用例已废弃"
    assert project_case_progress_message(event, "generated") == event
    assert project_case_progress_message(event, "confirmed") == "已生成 80 条用例，并已确认入库"
    assert project_case_progress_message(event, "cancelled") == "已生成 80 条用例；草稿已废弃，不再等待入库"
    timeout = "用例确认超时，任务已自动取消"
    assert project_case_progress_message(timeout, "cancelled") == timeout
    assert project_case_progress_message("正在执行第 42 项", "confirmed") == "正在执行第 42 项"
    progress = project_case_progress({"percent": 100, "done": 80, "total": 80, "message": waiting}, "confirmed")
    assert progress == {"percent": 100, "done": 80, "total": 80, "message": "用例已确认入库"}


def test_public_scope_keeps_truncation_and_batches_and_drops_source_text():
    """已保存范围只留裁剪和批次计数，标题和正文不能当成未处理段落展示。"""
    scope = public_generation_scope({
        "source_truncated": True,
        "batches": [
            {"status": "completed", "candidate_count": 40, "title": "敏感段落"},
            {"status": "failed", "candidate_count": 0, "source_text": "未处理的秘密段落"},
        ],
    })
    assert scope == {
        "source_truncated": True,
        "batches": [
            {"status": "completed", "candidate_count": 40},
            {"status": "failed", "candidate_count": 0},
        ],
    }
    assert public_generation_scope({"batches": [{"status": "completed", "candidate_count": 1}]}) is None
    assert public_generation_scope({"source_truncated": True, "batches": []}) is None
    assert public_generation_scope({"source_truncated": True, "batches": [{"status": "invented", "candidate_count": 1}]}) is None


def test_snapshot_copy_receives_saved_scope_without_rewriting_the_event_body():
    """历史进度事件没有范围时，只给这份快照副本补上已保存事实。"""
    stored = {
        "type": "task.progress",
        "correlation": {"task_id": "task-1"},
        "data": {"status": "awaiting_case_confirm", "progress": {"message": "用例已生成，等待确认入库"}},
    }
    scope = public_generation_scope({
        "source_truncated": False,
        "batches": [{"status": "completed", "candidate_count": 80, "title": "不要带出"}],
    })
    attach_saved_generation_scope(stored, {"task-1": scope})
    assert stored["data"]["display"]["generation_scope"] == {
        "source_truncated": False,
        "batches": [{"status": "completed", "candidate_count": 80}],
    }
    assert stored["data"]["progress"]["message"] == "用例已生成，等待确认入库"
    already = {
        "type": "task.progress",
        "correlation": {"task_id": "task-1"},
        "data": {"display": {"generation_scope": scope, "note": "保留"}},
    }
    attach_saved_generation_scope(already, {"task-1": {
        "source_truncated": True,
        "batches": [{"status": "failed", "candidate_count": 1}],
    }})
    assert already["data"]["display"]["generation_scope"] == scope
    assert already["data"]["display"]["note"] == "保留"
    absent = {"type": "task.end", "correlation": {"task_id": "old"}, "data": {"status": "succeeded"}}
    attach_saved_generation_scope(absent, {})
    assert "display" not in absent["data"]
