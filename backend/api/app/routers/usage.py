"""Token 用量中心（N-10 MVP）。

用量依据是每次模型回复里上游返回的 token 数字：
- 已写入 ``messages.turn_stats.usage`` 的 assistant 消息直接聚合；
- 当前 Agent 回合把同一份数字放在 ``assistant/message`` 事实的 ``data.usage``。
  历史消息若还没带 ``turn_stats``，从事实里只抽出 usage，不读正文；
- 同一条事实已经投影进消息时只计一次；
- 参考费用只使用 models.dev 与当前协议档端点匹配的公开单价（USD / 百万 token）；
  未同步、未命中或没有公开单价时保持空值，不用原厂或其它网关价格代替。
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..model_catalog import (
    ModelCatalogError,
    estimate_cost_usd,
    get_cached_catalog,
    resolve_models_dev_pricing,
    sync_catalog,
)
from ..models import AgentEvent, Message, ProtocolProfile, User
from ..models import Session as AgentSession
from ..permissions import ROLE_MEMBER, is_admin, is_owner, role_of
from ..schemas import (
    UsageModelOut,
    UsageRecentOut,
    UsageSeriesOut,
    UsageSummaryOut,
    UsageUserOut,
)
from ..usage_facts import assistant_meter, token_counts

router = APIRouter(prefix="/api/usage", tags=["usage"])

MAX_MESSAGES = 5000


def _usage(row: Any) -> tuple[int, int, int]:
    """从 turn_stats.usage 提取 token；字段缺失时按 prompt+completion 兜底。"""
    stats = row.turn_stats if isinstance(row.turn_stats, dict) else {}
    return token_counts(stats.get("usage"))


def _parse_usage(value: Any) -> dict[str, Any]:
    """把 JSON 文本或对象收成 usage 字典；坏数据当成没有用量。"""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _day(value: datetime | None) -> str:
    """统一 YYYY-MM-DD；缺失时间不参与趋势。"""
    return value.date().isoformat() if value else ""


def _recent_visible(meta: tuple[Any, ...], user: User) -> bool:
    """最近记录只返回当前成员可见且未删除的会话；Admin 不获得他人私有会话例外。"""
    _title, owner_id, visibility, deleted_at = meta
    if deleted_at is not None:
        return False
    return owner_id == user.id or visibility == "team"


def _usage_scope(user: User) -> str:
    """按角色确定用量可见范围；未知角色 fail-closed 为 none。"""
    if is_admin(user):
        return "all"
    if is_owner(user):
        return "team"
    if role_of(user) == ROLE_MEMBER:
        return "self"
    return "none"


def _scope_query(query, session_column, scope: str, user: User, db: Session):
    """在聚合查询层按范围收口，避免未授权会话只计入总数。"""
    from sqlalchemy import false

    if scope == "none":
        return query.filter(false())
    if scope == "self":
        return query.join(AgentSession, AgentSession.id == session_column).filter(
            AgentSession.user_id == user.id
        )
    if scope == "team":
        return (
            query.join(AgentSession, AgentSession.id == session_column)
            .join(User, User.id == AgentSession.user_id)
            .filter(User.disabled.is_(False))
        )
    return query


@router.post("/pricing/sync")
def sync_model_pricing(user: User = Depends(get_current_user)):
    """手动同步 models.dev 公共价格目录；不读取任何用户凭据。"""
    del user
    try:
        snapshot = sync_catalog(force=True)
    except ModelCatalogError as exc:
        raise AppError(ErrorCode.UPSTREAM, "价格目录同步失败，请稍后重试") from exc
    return {
        "ok": True,
        "provider_count": len(snapshot.providers),
        "model_count": snapshot.model_count,
        "synced_at": snapshot.synced_at.isoformat(),
    }


@router.get("/summary", response_model=UsageSummaryOut, summary="Token 用量汇总")
def usage_summary(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> UsageSummaryOut:
    """按指定时间窗聚合 assistant 消息的 token 用量，按角色裁剪范围。"""
    scope = _usage_scope(user)
    now = datetime.now(UTC)
    start_day = (now - timedelta(days=days - 1)).date()
    start_at = datetime.combine(start_day, datetime.min.time(), tzinfo=UTC)

    base_query = db.query(Message).filter(
        Message.role == "assistant",
        Message.created_at >= start_at,
        Message.turn_stats.isnot(None),
    )
    base_query = _scope_query(base_query, Message.session_id, scope, user, db)
    # 先取匹配总数：超过聚合上限时必须告知前端只统计了最近一段，
    # 不能让截断后的样本看起来像全量用量。
    # 只数主键。Query.count() 会把 content 放进子查询，计数本身就把正文读出来。
    matched = base_query.with_entities(func.count(Message.id)).scalar() or 0
    # 聚合只用用量与归属字段。content / attachments 可能很大，不能随 5000 行一起读入。
    rows = (
        base_query.with_entities(
            Message.session_id,
            Message.created_at,
            Message.turn_stats,
            Message.model_name,
            Message.profile_id,
            Message.source_id,
        )
        .order_by(Message.created_at.desc())
        .limit(MAX_MESSAGES)
        .all()
    )
    covered = {row.source_id for row in rows if row.source_id}
    event_query = db.query(AgentEvent).filter(
        AgentEvent.type == "assistant/message",
        AgentEvent.created_at >= start_at,
    )
    event_query = _scope_query(event_query, AgentEvent.session_id, scope, user, db)
    event_matched = event_query.with_entities(func.count(AgentEvent.id)).scalar() or 0
    # 只抽出 usage / 模型名 / 事件号。事实正文留在 envelope 里，不进这次查询。
    event_id = AgentEvent.envelope["event_id"].as_string()
    usage_text = AgentEvent.envelope["data"]["usage"].as_string()
    model_text = AgentEvent.envelope["data"]["message"]["source"]["model"].as_string()
    event_rows = (
        event_query.with_entities(
            AgentEvent.session_id,
            AgentEvent.created_at,
            event_id,
            usage_text,
            model_text,
        )
        .order_by(AgentEvent.created_at.desc())
        .limit(MAX_MESSAGES)
        .all()
    )
    facts: list[Any] = list(rows)
    for session_id, created_at, event_key, raw_usage, model_name in event_rows:
        if event_key and event_key in covered:
            continue
        meter = assistant_meter({"usage": _parse_usage(raw_usage), "message": {"source": {"model": model_name}}})
        if not meter["turn_stats"]:
            continue
        facts.append(
            SimpleNamespace(
                session_id=session_id,
                created_at=created_at,
                turn_stats=meter["turn_stats"],
                model_name=meter["model_name"],
                profile_id=None,
            )
        )
    facts.sort(key=lambda item: item.created_at.timestamp() if item.created_at else 0, reverse=True)
    truncated = matched > MAX_MESSAGES or event_matched > MAX_MESSAGES
    session_ids = {row.session_id for row in facts}
    sessions = (
        db.query(
            AgentSession.id,
            AgentSession.title,
            AgentSession.user_id,
            AgentSession.visibility,
            AgentSession.deleted_at,
        )
        .filter(AgentSession.id.in_(session_ids))
        .all()
        if session_ids
        else []
    )
    session_meta = {
        row[0]: (row[1], row[2], row[3], row[4]) for row in sessions
    }
    user_ids = {row[2] for row in sessions if row[2]}
    users = (
        db.query(User.id, User.username).filter(User.id.in_(user_ids)).all() if user_ids else []
    )
    user_names = {row[0]: row[1] for row in users}

    total_prompt = total_completion = total_tokens = 0
    series_map: dict[str, dict[str, int]] = defaultdict(
        lambda: {"calls": 0, "prompt": 0, "completion": 0, "total": 0}
    )
    model_map: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"calls": 0, "sessions": set(), "prompt": 0, "completion": 0, "total": 0}
    )
    user_map: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "total": 0})
    recent: list[UsageRecentOut] = []
    recent_sessions: set[str] = set()
    calls = 0

    for row in facts:
        prompt, completion, total = _usage(row)
        if not total and not prompt and not completion:
            continue
        calls += 1
        total_prompt += prompt
        total_completion += completion
        total_tokens += total
        day = _day(row.created_at)
        if day:
            bucket = series_map[day]
            bucket["calls"] += 1
            bucket["prompt"] += prompt
            bucket["completion"] += completion
            bucket["total"] += total

        model_name = (row.model_name or "").strip() or "未记录"
        profile_id = row.profile_id or ""
        model_bucket = model_map[(profile_id, model_name)]
        model_bucket["calls"] += 1
        model_bucket["sessions"].add(row.session_id)
        model_bucket["prompt"] += prompt
        model_bucket["completion"] += completion
        model_bucket["total"] += total

        owner_id = session_meta.get(row.session_id, ("", "", "", None))[1] or ""
        owner_name = user_names.get(owner_id, "未记录") if owner_id else "未记录"
        user_bucket = user_map[owner_id or "unknown"]
        user_bucket["calls"] += 1
        user_bucket["total"] += total
        user_bucket["username"] = owner_name

        meta = session_meta.get(row.session_id)
        if (
            len(recent) < 50
            and row.session_id not in recent_sessions
            and meta is not None
            and _recent_visible(meta, user)
        ):
            recent_sessions.add(row.session_id)
            recent.append(
                UsageRecentOut(
                    created_at=row.created_at,
                    session_id=row.session_id,
                    session_title=meta[0] or "未命名会话",
                    model_name=model_name,
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    total_tokens=total,
                )
            )

    series: list[UsageSeriesOut] = []
    for offset in range(days):
        day = (start_day + timedelta(days=offset)).isoformat()
        bucket = series_map.get(day, {"calls": 0, "prompt": 0, "completion": 0, "total": 0})
        series.append(
            UsageSeriesOut(
                day=day,
                calls=int(bucket["calls"]),
                prompt_tokens=int(bucket["prompt"]),
                completion_tokens=int(bucket["completion"]),
                total_tokens=int(bucket["total"]),
            )
        )

    snapshot = get_cached_catalog()
    profile_ids = {key[0] for key in model_map if key[0]}
    profile_rows = (
        db.query(ProtocolProfile.id, ProtocolProfile.base_url, ProtocolProfile.protocol)
        .filter(ProtocolProfile.id.in_(profile_ids))
        .all()
        if profile_ids
        else []
    )
    profile_endpoints = {row[0]: str(row[1] or "") for row in profile_rows}
    cost_map: dict[tuple[str, str], dict[str, object] | None] = {}
    for key in model_map:
        endpoint = profile_endpoints.get(key[0])
        if not endpoint or snapshot is None:
            cost_map[key] = None
            continue
        meta = resolve_models_dev_pricing(key[1], endpoint, snapshot=snapshot)
        raw_cost = meta.get("cost") if isinstance(meta, dict) else None
        cost_map[key] = raw_cost if isinstance(raw_cost, dict) else None

    estimated_total = 0.0
    priced_tokens = 0
    unpriced_tokens = 0
    has_priced = False
    by_model: list[UsageModelOut] = []
    for key, value in model_map.items():
        estimated = estimate_cost_usd(
            cost_map.get(key), int(value["prompt"]), int(value["completion"])
        )
        if estimated is not None:
            has_priced = True
            estimated_total += estimated
            priced_tokens += int(value["total"])
        else:
            unpriced_tokens += int(value["total"])
        by_model.append(
            UsageModelOut(
                profile_id=key[0],
                model_name=key[1],
                calls=value["calls"],
                sessions=len(value["sessions"]),
                prompt_tokens=value["prompt"],
                completion_tokens=value["completion"],
                total_tokens=value["total"],
                estimated_cost_usd=estimated,
            )
        )
    by_model.sort(key=lambda item: (item.total_tokens, item.calls), reverse=True)

    by_user = []
    visible_members = scope in {"team", "all"}
    for owner_id, value in (user_map.items() if visible_members else []):
        by_user.append(
            UsageUserOut(
                user_id=owner_id,
                username=str(value.get("username", "未记录")),
                calls=int(value["calls"]),
                total_tokens=int(value["total"]),
            )
        )
    by_user.sort(key=lambda item: item.total_tokens, reverse=True)

    return UsageSummaryOut(
        days=days,
        scope=scope,
        generated_at=now,
        calls=calls,
        sessions=len(session_ids),
        users=len(user_ids),
        prompt_tokens=total_prompt,
        completion_tokens=total_completion,
        total_tokens=total_tokens,
        estimated_cost_usd=round(estimated_total, 6) if has_priced else None,
        priced_tokens=priced_tokens,
        unpriced_tokens=unpriced_tokens,
        pricing_source="models.dev" if snapshot is not None else None,
        pricing_synced_at=snapshot.synced_at if snapshot is not None else None,
        truncated=truncated,
        scanned_messages=len(facts),
        sample_limit=MAX_MESSAGES,
        series=series,
        by_model=by_model,
        by_user=by_user,
        recent=recent,
    )
