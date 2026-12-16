"""PostgreSQL 子 Agent 事实日志：每个 run 独立排序，不写主会话历史。"""

from __future__ import annotations

import json
import time
from copy import deepcopy
from typing import Any

from sqlalchemy import select, text

from app.errors import AppError, ErrorCode
from app.harness.memory.agent_events import SessionLog, canonical_scope, scopes_overlap
from app.models import AgentRun, AgentRunEvent, WorkspaceExecutionGuard

_GUARD_LOCK_SQL = "SELECT pg_advisory_xact_lock(721904)"
_RESULT_STATUSES = {"succeeded", "failed", "denied", "cancelled", "not_started", "outcome_unknown"}


class SubagentLog:
    """实现 ``RuntimeLog`` 的最小持久端口，序号由 AgentRun 行锁分配。"""

    def __init__(self, session_id: str, run_id: str, session_factory, *, actor_id: str):
        """身份均由协调器创建；run 必须已经持久化且属于当前会话协作。"""
        if not session_id or not run_id or not actor_id:
            raise ValueError("子运行日志身份不能为空")
        self.session_id = session_id
        self.run_id = run_id
        self.session_factory = session_factory
        self.actor_id: str | None = actor_id
        self.command_context: dict[str, Any] = {}

    @property
    def next_seq(self) -> int:
        """读取子运行下一事实序号，使调用方无需全量回读即可得到历史高水位。"""
        with self.session_factory() as db:
            value = db.execute(
                select(AgentRun.next_seq).where(AgentRun.id == self.run_id)
            ).scalar_one_or_none()
            return int(value or 0)

    def append(self, kind: str, data: dict[str, Any], **metadata: Any) -> dict[str, Any]:
        """在同一事务内分配 seq 并提交事实，logical_key 重放必须内容一致。"""
        value = json.loads(json.dumps(data, ensure_ascii=False, allow_nan=False))
        logical_key = metadata.get("logical_key")
        with self.session_factory() as db:
            # 与主 Agent 的 guard 注册/结算共用同一把事务咨询锁，避免父子执行
            # 同时检查并插入重叠 scope；SQLite 单写事务本身已串行化。
            guard_kind = kind in {"tool/dispatch", "tool/result"}
            if guard_kind and db.get_bind().dialect.name == "postgresql":
                db.execute(text(_GUARD_LOCK_SQL))
            run = db.execute(
                select(AgentRun).where(AgentRun.id == self.run_id).with_for_update()
            ).scalar_one_or_none()
            if run is None:
                raise AppError(ErrorCode.NOT_FOUND, "专家运行不存在")
            if logical_key:
                previous = db.execute(
                    select(AgentRunEvent).where(
                        AgentRunEvent.run_id == self.run_id,
                        AgentRunEvent.logical_key == logical_key,
                    )
                ).scalar_one_or_none()
                if previous is not None:
                    if previous.envelope.get("data") != value:
                        raise AppError(ErrorCode.CONCURRENCY, "同一子运行事件身份对应不同数据")
                    return deepcopy(previous.envelope)
            seq = int(run.next_seq or 0)
            if kind == "tool/dispatch":
                self._guard_dispatch(db, value)
            elif kind == "tool/result":
                self._guard_result(db, value, seq)
            event = {
                "schema_version": 2,
                "event_version": 1,
                "event_id": f"subevt-{self.run_id}-{seq}",
                "session_id": self.session_id,
                "run_id": self.run_id,
                "seq": seq,
                "ts": time.time(),
                "type": kind,
                "durability": "committed",
                "correlation": {
                    key: value[key]
                    for key in ("turn", "step", "attempt_id", "call_id")
                    if key in value
                },
                "data": value,
                "extensions": {},
            }
            if "turn" in value:
                event["correlation"]["turn_id"] = f"{self.session_id}:{self.run_id}:{value['turn']}"
            run.next_seq = seq + 1
            db.add(
                AgentRunEvent(
                    run_id=self.run_id,
                    seq=seq,
                    type=kind,
                    logical_key=logical_key,
                    envelope=event,
                )
            )
            db.commit()
            return deepcopy(event)

    def _guard_dispatch(self, db, data: dict[str, Any]) -> None:
        """子运行派发与工作区 guard 同事务登记，与父执行及其他子运行互斥。"""
        scope = data.get("scope_path")
        if not scope:
            return
        scope = canonical_scope(scope)
        access = data.get("access", "write")
        if access not in {"read", "write"} or not all(
            data.get(key) for key in ("execution_id", "attempt_id", "call_id")
        ):
            raise AppError(ErrorCode.VALIDATION, "派发缺少合法执行身份或访问模式")
        rows = db.execute(
            select(WorkspaceExecutionGuard).where(WorkspaceExecutionGuard.status != "released")
        ).scalars()
        for current in rows:
            if scopes_overlap(scope, current.scope_path) and (
                current.status == "quarantined" or access != "read" or current.access != "read"
            ):
                raise AppError(ErrorCode.CONCURRENCY, "工作区存在运行中或结果未知的冲突执行")
        if not self.actor_id:
            raise AppError(ErrorCode.VALIDATION, "执行缺少已认证成员身份")
        evidence = {
            key: data[key]
            for key in (
                "turn", "step", "call_seq", "runner_instance_id",
                "request_fingerprint", "runner_request_payload",
            )
            if key in data
        }
        evidence.update(engine="subagent", run_id=self.run_id)
        db.add(
            WorkspaceExecutionGuard(
                execution_id=data["execution_id"],
                session_id=self.session_id,
                scope_path=scope,
                access=access,
                status="active",
                attempt_id=data["attempt_id"],
                call_id=data["call_id"],
                owner_id=self.actor_id,
                evidence=evidence,
            )
        )

    def _guard_result(self, db, data: dict[str, Any], seq: int) -> None:
        """按派发调用身份结算子运行 guard；结果未知保持隔离待人工核对。"""
        status = data.get("status")
        if status not in _RESULT_STATUSES:
            raise AppError(ErrorCode.VALIDATION, "非法工具结果状态")
        if "is_error" in data and data["is_error"] != (status != "succeeded"):
            raise AppError(ErrorCode.VALIDATION, "工具结果状态与 is_error 不一致")
        rows = db.execute(
            select(WorkspaceExecutionGuard).where(
                WorkspaceExecutionGuard.session_id == self.session_id,
                WorkspaceExecutionGuard.attempt_id == data.get("attempt_id"),
                WorkspaceExecutionGuard.call_id == data.get("call_id"),
            )
        ).scalars()
        for guard in rows:
            if guard.evidence.get("engine") != "subagent" or guard.evidence.get("run_id") != self.run_id:
                continue
            if guard.evidence.get("turn") != data.get("turn"):
                continue
            if guard.evidence.get("call_seq") != data.get("call_seq"):
                raise AppError(ErrorCode.VALIDATION, "结果缺少原始派发调用序号")
            if guard.status == "released":
                continue
            if guard.evidence.get("runner_instance_id") and status != "outcome_unknown":
                SessionLog._validate_evidence(guard, {**data.get("metadata", {}), "status": status})
            guard.status = "quarantined" if status == "outcome_unknown" else "released"
            guard.evidence = {
                **guard.evidence,
                "source_seq": seq,
                "status": status,
                "result_metadata": data.get("metadata", {}),
            }

    def read(self) -> list[dict[str, Any]]:
        """按子运行序号返回独立历史。"""
        with self.session_factory() as db:
            rows = db.execute(
                select(AgentRunEvent.envelope)
                .where(AgentRunEvent.run_id == self.run_id)
                .order_by(AgentRunEvent.seq)
            ).scalars().all()
            return deepcopy(list(rows))
