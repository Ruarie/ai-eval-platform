"""用例任务进度文案。

生成完成时写入的「等待确认入库」只描述当时的草稿。用例集后来确认或废弃后，
任务状态会变成 succeeded / cancelled，但这句进度说明和生成事件不会跟着改。
展示层只改写这一句固定文案，其它进度（排队、执行、超时取消、任务取消）保持原样。
"""

from __future__ import annotations

# 与 Worker 落库、推送进度使用同一句，避免展示改写匹配不到。
AWAITING_CONFIRM_MESSAGE = "用例已生成，等待确认入库"
CONFIRMED_MESSAGE = "用例已确认入库"
DISCARDED_MESSAGE = "用例已废弃"

_EVENT_PREFIX = "已生成 "
_EVENT_SUFFIX = " 条用例，等待确认入库（72h 内有效）"


def generated_case_event_message(count: int) -> str:
    """生成完成时写入任务时间线的句子，条数来自实际保留的用例。"""
    return f"{_EVENT_PREFIX}{count}{_EVENT_SUFFIX}"


def project_case_progress_message(message: str | None, case_set_status: str | None) -> str | None:
    """按用例集当前状态改写仍停留在等待入库的说明。

    ``generated`` 或没有关联用例集时原样返回，不能把未入库草稿说成已入库。
    超时取消、手动取消任务等其它句子不是这句固定文案，不改写。
    """
    if not isinstance(message, str):
        return message
    if case_set_status == "confirmed":
        if message == AWAITING_CONFIRM_MESSAGE:
            return CONFIRMED_MESSAGE
        count = _generated_count(message)
        if count is not None:
            return f"已生成 {count} 条用例，并已确认入库"
        return message
    if case_set_status == "cancelled":
        if message == AWAITING_CONFIRM_MESSAGE:
            return DISCARDED_MESSAGE
        count = _generated_count(message)
        if count is not None:
            return f"已生成 {count} 条用例；草稿已废弃，不再等待入库"
        return message
    return message


def project_case_progress(progress: dict | None, case_set_status: str | None) -> dict:
    """返回进度副本。只在固定等待句需要改写时替换 message，保留条数和百分比。"""
    current = dict(progress or {})
    message = current.get("message")
    projected = project_case_progress_message(message if isinstance(message, str) else None, case_set_status)
    if isinstance(message, str) and projected != message:
        current["message"] = projected
    return current


def _generated_count(message: str) -> str | None:
    """只认 Worker 写入的整句，避免把其它含「已生成」的说明误改。"""
    if not message.startswith(_EVENT_PREFIX) or not message.endswith(_EVENT_SUFFIX):
        return None
    count = message[len(_EVENT_PREFIX):-len(_EVENT_SUFFIX)]
    if not count.isdigit():
        return None
    return count
