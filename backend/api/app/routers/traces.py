"""历史轨迹查询（N-09 MVP）。

数据源是已持久化的 ``agent_events``；本接口只返回事件元数据，不返回消息正文、
工具结果、提示词或任何凭据。轨迹用于定位慢请求、工具失败与审批等待，不替代审计。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import islice
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import JSON, case, column, func, select, true, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import AgentEvent, User
from ..schemas import TraceEventOut, TraceTurnDetailOut, TraceTurnOut
from ..session_access import require_visible_session
from ..usage_facts import token_counts

router = APIRouter(prefix="/api/sessions/{session_id}/trace", tags=["traces"])

MAX_EVENTS = 5000
MAX_TURN_EVENTS = 500


def _turn_of(envelope: dict[str, Any]) -> int | None:
    """从 data 或 correlation 中取回合号；非整数不猜测。"""
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    correlation = envelope.get("correlation")
    fallback = correlation.get("turn") if isinstance(correlation, dict) else None
    return _turn_number(data.get("turn"), fallback)


def _turn_number(value: object, fallback: object) -> int | None:
    """主回合号为空时才读关联回合号，旧数字字符串按数值排序。"""
    if value is None:
        value = fallback
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdecimal():
        try:
            return int(value)
        except ValueError:
            # 超过解释器允许的十进制位数。
            return None
    return None


def _usage(data: dict[str, Any]) -> tuple[int, int, int]:
    """兼容历史 turn_stats 和当前事件的 usage，统一分项及合计口径。"""
    stats = data.get("turn_stats")
    usage = stats.get("usage") if isinstance(stats, dict) else None
    return token_counts(usage if isinstance(usage, dict) else data.get("usage"))


def _error_code(data: dict[str, Any]) -> str:
    """错误码只取短字符串，避免把上游原文带回浏览器。"""
    value = data.get("error_code") or data.get("code")
    if not value and isinstance(data.get("error"), dict):
        value = data["error"].get("code")
    return str(value or "")[:80]


def _event_name(kind: str, data: dict[str, Any]) -> str:
    """事件名称白名单式投影，不拼接任意 data。"""
    if kind.startswith("tool/"):
        return str(data.get("name") or data.get("tool_name") or data.get("tool") or "tool")[:80]
    if kind.startswith("assistant/"):
        return "model"
    if kind.startswith("approval/") or kind.startswith("question/"):
        return str(data.get("tool_name") or data.get("name") or kind.split("/", 1)[0])[:80]
    if kind.startswith("turn/"):
        return "turn"
    return kind.split("/", 1)[0][:40]


def _status(kind: str, data: dict[str, Any]) -> str:
    """只展示状态/原因等短字段。"""
    if kind == "turn/start":
        return "running"
    if kind == "turn/end":
        return str(data.get("reason") or "finished")[:40]
    if kind == "runtime/error":
        return "failed"
    if kind == "assistant/attempt":
        return str(data.get("finish_reason") or "finished")[:40]
    if kind == "tool/call":
        return "called"
    if kind == "tool/result":
        return str(data.get("status") or "finished")[:40]
    if kind == "approval/asked" or kind == "question/asked":
        return "waiting"
    if kind == "approval/decided" or kind == "question/answered":
        return "resolved"
    return ""


def _safe_event(envelope: dict[str, Any]) -> TraceEventOut | None:
    """把一条持久事件投影为无正文的轨迹行。"""
    kind = str(envelope.get("type") or "")
    if not kind:
        return None
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    prompt, completion, _total = _usage(data)
    duration = data.get("duration_ms")
    if not isinstance(duration, int | float) or isinstance(duration, bool):
        duration = None
    ts = envelope.get("ts")
    if not isinstance(ts, int | float) or isinstance(ts, bool):
        ts = None
    return TraceEventOut(
        seq=int(envelope.get("seq") or 0),
        type=kind[:80],
        ts=float(ts) if ts is not None else None,
        turn=_turn_of(envelope),
        name=_event_name(kind, data),
        status=_status(kind, data),
        duration_ms=int(duration) if duration is not None else None,
        error_code=_error_code(data),
        prompt_tokens=prompt,
        completion_tokens=completion,
    )


_SUMMARY_FIELDS = ("attempt_id", "reason", "usage")
_DETAIL_FIELDS = (
    "duration_ms", "error_code", "code", "name", "tool_name", "tool", "finish_reason", "status",
)


def _metadata_query(db: Session, session_id: str, fields: tuple[str, ...]):
    """数据库只返回白名单元数据，正文、提示词、工具参数和返回值不出库。"""
    envelope = AgentEvent.envelope
    base = (
        select(AgentEvent.seq, AgentEvent.type)
        .where(AgentEvent.session_id == session_id)
        .order_by(AgentEvent.seq.desc())
        .limit(MAX_EVENTS)
    )
    if db.get_bind().dialect.name == "sqlite":
        # 单次多路径抽取保留 JSON 数字、布尔值与缺失值的区别。
        paths = (
            "$.data.turn", "$.correlation.turn", "$.ts", "$.correlation.attempt_id",
            "$.data.turn_stats.usage", "$.data.error.code",
            *(f"$.data.{key}" for key in fields),
        )
        return base.add_columns(type_coerce(func.json_extract(envelope, *paths), JSON))

    # 先固定最近窗口，再一次展开顶层字段，减少长消息在库内的重复解压。
    # 非对象也占用原来的事件位置，传入 SQL NULL 避免坏记录中断整页查询。
    window = base.add_columns(envelope).subquery()
    source = window.c.envelope
    parts = (
        func.jsonb_to_record(case((func.jsonb_typeof(source) == "object", source)))
        .table_valued(column("ts", JSONB), column("correlation", JSONB), column("data", JSONB))
        .render_derived(with_types=True)
        .lateral()
    )
    data = parts.c.data
    metadata = func.json_build_array(
        data["turn"], parts.c.correlation["turn"], parts.c.ts, parts.c.correlation["attempt_id"],
        data[("turn_stats", "usage")], data[("error", "code")],
        *(data[key] for key in fields), type_=JSON,
    )
    return (
        select(window.c.seq, window.c.type, metadata)
        .select_from(window.join(parts, true()))
        .order_by(window.c.seq.desc())
    )


def _load_events(
    db: Session, session_id: str, *, detail_turn: int | None = None,
    turn_limit: int | None = None,
) -> list[dict[str, Any]]:
    """按回合号选页，保留所选回合在最近窗口内的全部事件及原有顺序。"""
    fields = _SUMMARY_FIELDS + (_DETAIL_FIELDS if detail_turn is not None else ())
    rows = db.execute(_metadata_query(db, session_id, fields)).all()
    # 事件可能跨回合交错。先用投影前两列确定回合，避免为未展示的回合构造字典和统计对象。
    turns = [_turn_number(values[0], values[1]) for _, _, values in rows]
    if detail_turn is not None:
        selected = {detail_turn}
    else:
        valid = {turn for turn in turns if turn is not None}
        selected = set(sorted(valid, reverse=True)[:turn_limit])
    events = []
    for (seq, kind, values), turn in zip(reversed(rows), reversed(turns), strict=True):
        if turn not in selected:
            continue
        _, _, ts, attempt_id, stats_usage, error_code, *items = values
        data = {k: v for k, v in zip(fields, items, strict=True) if v is not None}
        data["turn"] = turn
        data.setdefault("attempt_id", attempt_id)
        if isinstance(stats_usage, dict):
            data["usage"] = stats_usage
        if error_code and not (data.get("error_code") or data.get("code")):
            data["error_code"] = error_code
        events.append({"seq": seq, "type": kind, "ts": ts, "data": data})
    return events


@dataclass
class _Attempts:
    """按回合匹配尝试的开始和结束，兼容旧记录缺少 ID 及最近窗口只截到一端。"""

    starts: set[str] = field(default_factory=set)
    ends: set[str] = field(default_factory=set)
    unnamed_starts: int = 0
    unnamed_ends: int = 0

    def add(self, kind: str, attempt_id: object) -> None:
        """成功消息和失败记录都是一次请求的结束，不能与对应的开始重复相加。"""
        started = kind == "assistant/attempt_start"
        if isinstance(attempt_id, str) and attempt_id.strip():
            (self.starts if started else self.ends).add(attempt_id)
        elif started:
            self.unnamed_starts += 1
        else:
            self.unnamed_ends += 1

    def count(self) -> int:
        """明确的 ID 取并集，无 ID 时用开始数和结束数中较大的一方作为下界。"""
        return max(
            len(self.starts | self.ends),
            len(self.starts) + self.unnamed_starts,
            len(self.ends) + self.unnamed_ends,
        )


def _summaries(envelopes: list[dict[str, Any]]) -> list[TraceTurnOut]:
    """按回合聚合事件数量和用量，返回倒序摘要。"""
    buckets: dict[int, dict[str, Any]] = {}
    attempts: dict[int, _Attempts] = {}
    for envelope in envelopes:
        turn = _turn_of(envelope)
        if turn is None:
            continue
        bucket = buckets.setdefault(
            turn,
            {
                "started_at": None,
                "finished_at": None,
                "status": "running",
                "event_count": 0,
                "tool_calls": 0,
                "model_attempts": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            },
        )
        kind = str(envelope.get("type") or "")
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        ts = envelope.get("ts")
        if isinstance(ts, int | float) and not isinstance(ts, bool):
            if bucket["started_at"] is None:
                bucket["started_at"] = float(ts)
            bucket["finished_at"] = float(ts)
        bucket["event_count"] += 1
        if kind == "tool/call":
            bucket["tool_calls"] += 1
        if kind in {"assistant/attempt_start", "assistant/attempt", "assistant/message"}:
            if turn not in attempts:
                attempts[turn] = _Attempts()
            attempts[turn].add(kind, data.get("attempt_id"))
        if kind == "turn/end":
            bucket["status"] = str(data.get("reason") or "finished")[:40]
        elif kind == "runtime/error":
            bucket["status"] = "failed"
        if kind == "assistant/message":
            prompt, completion, total = _usage(data)
            bucket["prompt_tokens"] += prompt
            bucket["completion_tokens"] += completion
            bucket["total_tokens"] += total
    for turn, counts in attempts.items():
        buckets[turn]["model_attempts"] = counts.count()
    summaries = [
        TraceTurnOut(turn=turn, **values)
        for turn, values in sorted(buckets.items(), reverse=True)
    ]
    return summaries


@router.get("/turns", response_model=list[TraceTurnOut], summary="列出会话历史回合轨迹摘要")
def list_trace_turns(
    session_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[TraceTurnOut]:
    """只返回事件元数据与 token 汇总；私有会话仅属主，team 会话所有可见成员可读。"""
    require_visible_session(db, session_id, user.id)
    return _summaries(_load_events(db, session_id, turn_limit=limit))


@router.get("/turns/{turn}", response_model=TraceTurnDetailOut, summary="读取单个回合的轨迹事件")
def get_trace_turn(
    session_id: str,
    turn: int,
    limit: int = Query(default=MAX_TURN_EVENTS, ge=1, le=MAX_TURN_EVENTS),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TraceTurnDetailOut:
    """事件按 seq 正序返回；不返回正文/工具结果/提示词；私有会话仅属主，team 会话成员可读。"""
    require_visible_session(db, session_id, user.id)
    envelopes = _load_events(db, session_id, detail_turn=turn)
    summaries = _summaries(envelopes)
    safe = (_safe_event(envelope) for envelope in envelopes)
    events = list(islice((event for event in safe if event is not None), limit))
    summary = summaries[0] if summaries else TraceTurnOut(turn=turn, event_count=0)
    return TraceTurnDetailOut(turn=turn, summary=summary, events=events)
