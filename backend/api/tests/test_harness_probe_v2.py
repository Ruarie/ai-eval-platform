"""AgentLoop v2 抓包脱敏与恢复一致性契约测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROBE_ROOT = Path(__file__).resolve().parents[3] / "tools" / "harness-ws-probe"
sys.path.insert(0, str(PROBE_ROOT))

from harness_ws_probe.expect import ProbeAssertion  # noqa: E402
from harness_ws_probe.v2 import (  # noqa: E402
    V2Trace,
    assert_cancelled_recovery,
    assert_recovery_matches,
    assert_turn_contract,
    assistant_text,
    final_assistant_text,
    run_scripted_v2,
)


def _frame(kind: str, data: dict, *, cursor: int | None = None) -> dict:
    """构造最小 v2 信封，聚焦抓包内容而无需启动服务。"""
    return {
        "protocol_version": 2,
        "type": kind,
        "durability": "persistent" if cursor is not None else "control",
        **({"cursor": cursor} if cursor is not None else {}),
        "session_id": "s-probe",
        "request_id": "r-1",
        "correlation": {"turn": 1, "turn_id": "s-probe:1", "step": 1},
        "data": data,
    }


def _recorded(raw_frames: list[dict]) -> V2Trace:
    """经正式录制路径构造脱敏后的 trace。"""
    trace = V2Trace()
    for item in raw_frames:
        trace.record_down(item)
    return trace


def test_v2_redacts_prompt_and_reasoning_but_keeps_public_reply(tmp_path: Path) -> None:
    """JSONL 不落用户提示词、短票和思考，但保留助手公开回复供恢复断言。"""
    prompt = "请记住暗号蓝鲸七号，这是用户输入的完整提示词"
    thinking = "这是不应写入抓包证据的内部思考"
    preview = "这是不应写入抓包证据的思考预览"
    reply = "公开助手回复：蓝鲸七号"

    trace = V2Trace()
    uplink = {
        "protocol_version": 2,
        "type": "turn.submit",
        "session_id": "s-probe",
        "request_id": "r-submit",
        "ticket": "one-time-ticket-secret",
        "data": {
            "content": prompt,
            "client_message_id": "m-1",
            "attachment_refs": [],
        },
    }
    recorded_up = trace.record_up(uplink)
    assert recorded_up.request_id == "r-submit"
    assert recorded_up.raw["ticket"] == "<redacted>"
    assert recorded_up.raw["data"]["content"] == "<redacted>"
    assert recorded_up.raw["data"]["client_message_id"] == "m-1"
    assert uplink["data"]["content"] == prompt

    trace.record_down(_frame("user.message", {"content": prompt}, cursor=1))
    reasoning = trace.record_down(
        _frame("assistant.reasoning.delta", {"text": thinking, "delta": thinking, "content": thinking})
    )
    assert reasoning.data == {
        "text": "<redacted>",
        "delta": "<redacted>",
        "content": "<redacted>",
    }

    message = trace.record_down(
        _frame(
            "assistant.message",
            {
                "content": reply,
                "reasoning_preview": preview,
                "finish_reason": "stop",
                "usage": {"input_tokens": 12, "output_tokens": 4},
            },
            cursor=2,
        )
    )
    assert message.data["content"] == reply
    assert message.data["reasoning_preview"] == "<redacted>"
    assert message.data["finish_reason"] == "stop"
    assert assistant_text(message) == reply
    assert final_assistant_text(trace.downlink()) == reply

    trace.record_down(
        _frame(
            "resync.required",
            {
                "snapshot": {
                    "timeline": [
                        _frame("user.message", {"content": prompt}, cursor=1),
                        _frame("assistant.message", {"content": reply, "reasoning_preview": preview}, cursor=2),
                    ],
                    "assistants": [{"reasoning_preview": preview, "content": reply}],
                }
            },
        )
    )

    output = tmp_path / "trace.jsonl"
    trace.write_jsonl(output)
    raw = output.read_text(encoding="utf-8")
    rows = [json.loads(line) for line in raw.splitlines()]

    assert prompt not in raw
    assert thinking not in raw
    assert preview not in raw
    assert "one-time-ticket-secret" not in raw
    assert reply in raw
    snapshot = rows[-1]["raw"]["data"]["snapshot"]
    assert snapshot["timeline"][0]["data"]["content"] == "<redacted>"
    assert snapshot["timeline"][1]["data"]["content"] == reply
    assert snapshot["timeline"][1]["data"]["reasoning_preview"] == "<redacted>"
    assert snapshot["assistants"][0]["reasoning_preview"] == "<redacted>"
    assert snapshot["assistants"][0]["content"] == reply


def test_v2_scripted_contract_keeps_public_reply_after_redaction() -> None:
    """正常、恢复、多轮与取消断言在脱敏后的 trace 上仍全部通过。"""
    assert run_scripted_v2() == {
        "handshake": "PASS",
        "normal": "PASS",
        "recovery": "PASS",
        "multi_turn": "PASS",
        "cancel": "PASS",
    }


def test_v2_early_cancel_without_assistant_message_matches_recovery() -> None:
    """真实早取消可能尚无 assistant.message，不能伪造正文才能通过断言。"""
    live = [
        _frame("turn.start", {}, cursor=1),
        _frame("user.message", {"content": "请写一段长文"}, cursor=2),
        _frame("step.start", {}, cursor=3),
        _frame("step.end", {"reason": "cancelled"}, cursor=4),
        _frame("turn.end", {"reason": "cancelled"}, cursor=5),
    ]
    trace = _recorded(live)
    replay = _recorded(live).downlink()

    assert_turn_contract(trace.downlink(), terminal_reason="cancelled")
    assert_cancelled_recovery(trace.downlink(), replay)


def test_v2_completed_recovery_requires_real_assistant_message() -> None:
    """完成回合缺少持久助手正文时，恢复断言必须失败而不是静默通过。"""
    live = [
        _frame("turn.start", {}, cursor=1),
        _frame("user.message", {"content": "问题"}, cursor=2),
        _frame("turn.end", {"reason": "completed"}, cursor=3),
    ]
    trace = _recorded(live)
    with pytest.raises(ProbeAssertion, match="缺少实时 assistant.message"):
        assert_recovery_matches(trace.downlink(), trace.downlink())


def test_v2_recovery_rejects_missing_middle_event_at_same_terminal_and_cursor() -> None:
    """中间持久事件缺失但正文、最大游标与终态相同时，恢复断言仍必须失败。"""
    live = [
        _frame("turn.start", {}, cursor=1),
        _frame("user.message", {"content": "问题"}, cursor=2),
        _frame("assistant.start", {}, cursor=3),
        _frame("assistant.message", {"content": "答复"}, cursor=4),
        _frame("assistant.end", {}, cursor=5),
        _frame("turn.end", {"reason": "completed"}, cursor=6),
    ]
    replay = [live[0], live[1], live[3], live[4], live[5]]
    live_trace = _recorded(live)
    replay_trace = _recorded(replay)

    with pytest.raises(ProbeAssertion, match="恢复持久事件序列不一致"):
        assert_recovery_matches(live_trace.downlink(), replay_trace.downlink())
