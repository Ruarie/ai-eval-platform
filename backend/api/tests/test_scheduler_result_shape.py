"""工具调度落库形状回归：持久事实只存规范 content，避免重复正文放大存储。"""

import pytest

from app.harness.execution.loop_tools import ToolExecutionResult
from app.harness.execution.scheduler import ToolScheduler
from app.harness.memory.agent_messages import derive_messages


class MemoryLog:
    """记录调度事实的内存日志，覆盖真实执行链路但不依赖数据库。"""

    def __init__(self, session_id: str = "test-session"):
        self.session_id = session_id
        self.events: list[dict] = []

    def append(self, kind: str, data: dict) -> dict:
        """与正式 SessionLog 保持相同的返回形状。"""
        event = {"seq": len(self.events), "ts": 0, "type": kind, "data": data}
        self.events.append(event)
        return event


class DuckTool:
    """返回固定正文的最小可执行工具。"""

    schema = {"type": "object", "properties": {}}

    def __init__(self, name: str, body):
        self.name = name
        self.ainvoke = body
        self.metadata = {"dsh_execution_mode": "parallel", "dsh_access": "read"}


class Settings:
    """只提供调度器读取的运行参数。"""

    dsh_require_approval = False
    dsh_max_parallel_tool_calls = 2
    dsh_approval_timeout_seconds = 0.1


@pytest.mark.asyncio
async def test_tool_result_persists_content_once_and_keeps_live_emit_output():
    """持久 tool/result 只写 content，实时观察帧保留 output 且历史推导一致。"""
    payload = "读取结果-" + "x" * 10000
    emitted: list[dict] = []

    async def body(_args):
        """返回大正文，模拟长文件读取结果。"""
        return ToolExecutionResult(content=payload, status="succeeded")

    scheduler = ToolScheduler(Settings(), [DuckTool("read", body)])
    log = MemoryLog()
    calls = [{"id": "call-1", "name": "read", "args": {}}]
    messages = await scheduler.execute(
        session_id=log.session_id,
        log=log,
        turn=1,
        step=1,
        attempt_id="a1",
        calls=calls,
        emit=emitted.append,
        allow_dispatch=True,
    )

    persisted = [event for event in log.events if event["type"] == "tool/result"]
    assert len(persisted) == 1
    data = persisted[0]["data"]
    # 持久事实只保留规范 content，禁止再写入内容相同的 output 字段。
    assert data["content"] == payload
    assert "output" not in data
    # 实时观察帧仍携带 output，不改变既有观察者与测试契约。
    live = [frame for frame in emitted if frame["kind"] == "tool_result"]
    assert len(live) == 1
    assert live[0]["output"] == payload
    assert messages[0]["content"] == payload

    # 使用持久事实重建模型历史，工具消息正文与本次执行结果完全一致。
    assistant = {
        "seq": -2,
        "ts": 0,
        "type": "assistant/message",
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "call-1", "name": "read", "args": {}}],
            },
        },
    }
    projected = derive_messages([assistant, persisted[0]])
    assert projected[-1] == {
        "role": "tool",
        "tool_call_id": "call-1",
        "name": "read",
        "content": payload,
        "is_error": False,
    }


def test_derive_messages_falls_back_to_legacy_output_field():
    """仅含 output 的历史 tool/result 仍可回退推导，不回写也不丢弃旧日志。"""
    events = [
        {
            "seq": 1,
            "ts": 0,
            "type": "assistant/message",
            "data": {
                "turn": 1,
                "step": 1,
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"id": "call-old", "name": "read", "args": {}}],
                },
            },
        },
        {
            "seq": 2,
            "ts": 0,
            "type": "tool/result",
            "data": {
                "turn": 1,
                "step": 1,
                "call_id": "call-old",
                "name": "read",
                "output": "旧格式工具正文",
                "status": "succeeded",
            },
        },
    ]

    messages = derive_messages(events)
    assert messages[-1]["role"] == "tool"
    assert messages[-1]["content"] == "旧格式工具正文"
    assert messages[-1]["is_error"] is False
