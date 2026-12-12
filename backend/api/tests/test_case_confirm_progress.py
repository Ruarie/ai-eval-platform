"""用例进度文案投影：只改写生成当时的等待入库句。"""

from shared.case_task_progress import (
    AWAITING_CONFIRM_MESSAGE,
    generated_case_event_message,
    project_case_progress,
    project_case_progress_message,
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
