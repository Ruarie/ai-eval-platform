"""页面用例生成、对比和评审的 Worker 执行器。

API 只把裁剪后的来源写入 ``case_ai_jobs``。这里领取后调用模型，
生成和对比不落用例，评审才写 ``case_sets.checks`` 与评审历史。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from shared.authz import ROLE_MEMBER, can_edit_case_set, case_set_is_editable, has_role
from shared.case_compare_workbench import source_digest, validate_evidence
from shared.case_preview import (
    DEADLINE_GRACE_S,
    GENERATION_TIMEOUT_S,
    PreviewError,
    generate_candidates,
    run_compare,
)
from shared.case_review_terminal import confirmation_expired
from shared.casegen import MAX_COUNT, build_review_prompt, parse_review
from shared.error_log import log_exception_safely
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import (
    CaseAiJob,
    CaseItem,
    CaseReviewRun,
    CaseSet,
    ProtocolProfile,
    Setting,
    User,
    utcnow,
)
from .profile_env import profile_connection, read_profile_env
from .protocol import ProtocolCallError, call_protocol

logger = logging.getLogger("worker.case_ai")

REVIEW_TIMEOUT_S = 150.0
REVIEW_MAX_TOKENS = 4096
TRUNCATION_RETRY_CEILING = 32768
# 租约必须覆盖最坏执行时长，否则多副本时健康任务会被别的节点判失联、结果被丢弃。
# 生成/对比由共享截止时间收束在 GENERATION_TIMEOUT_S 加宽限内（旧实现单次 280s
# 再叠加截断重试可达 560s，超过旧租约 420s）；评审最多两次调用。再留 60s 落库余量。
CASE_AI_LEASE_SECONDS = int(
    max(GENERATION_TIMEOUT_S + DEADLINE_GRACE_S, REVIEW_TIMEOUT_S * 2) + 60
)


def claim_next_case_ai_job(db: Session) -> str | None:
    """领取最早的排队任务。调用方负责把这次领取算进并发上限。"""
    job = (
        db.query(CaseAiJob)
        .filter(CaseAiJob.status == "queued")
        .order_by(CaseAiJob.created_at.asc(), CaseAiJob.id.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if job is None:
        return None
    now = datetime.now(UTC)
    job.status = "running"
    job.started_at = now
    job.claim_expires_at = now + timedelta(seconds=CASE_AI_LEASE_SECONDS)
    db.commit()
    return job.id


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite 丢失时区时按 UTC 补齐，避免 naive/aware 比较抛 TypeError。"""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _lease_expired(job: CaseAiJob, now: datetime | None = None) -> bool:
    """带租约的作业过期后不得继续调用模型或写入终态。"""
    expires = _as_utc(job.claim_expires_at)
    return expires is not None and expires <= (now or datetime.now(UTC))


def recover_expired_case_ai_jobs(db: Session) -> int:
    """租约过期的运行中任务记为失败，不自动再调一次模型。"""
    now = datetime.now(UTC)
    rows = (
        db.query(CaseAiJob)
        .filter(CaseAiJob.status == "running")
        .with_for_update(skip_locked=True)
        .all()
    )
    failed = 0
    for job in rows:
        expires = _as_utc(job.claim_expires_at)
        if expires is not None and expires > now:
            continue
        job.status = "failed"
        job.error_code = "TIMEOUT"
        job.error_message = "用例 AI 任务失联超时"
        job.finished_at = now
        job.claim_expires_at = None
        failed += 1
    if failed:
        db.commit()
    return failed


def _lock_running(db: Session, job_id: str, *, allow_expired: bool = False) -> CaseAiJob | None:
    """锁定仍持有有效租约的运行中作业；过期结果只能失败收束，不能写成功。"""
    job = (
        db.query(CaseAiJob)
        .populate_existing()
        .filter(CaseAiJob.id == job_id, CaseAiJob.status == "running")
        .with_for_update()
        .first()
    )
    if job is not None and not allow_expired and _lease_expired(job):
        db.rollback()
        return None
    return job


def _fail(db: Session, job_id: str, code: str, message: str, diagnostics: dict[str, Any] | None = None) -> None:
    # 失败/超时收束允许写回已过期但尚未被回收的运行中作业，避免评审只留在 running；
    # 成功结果仍必须持有效租约，见 `_succeed` 调用的默认严格模式。
    job = _lock_running(db, job_id, allow_expired=True)
    if job is None:
        # 其他进程已回收时，只补安全诊断，不改变其失败状态或写入评审结论。
        if diagnostics is not None:
            job = db.query(CaseAiJob).filter(CaseAiJob.id == job_id).populate_existing().with_for_update().first()
            if job is not None and job.kind == "review" and job.status == "failed":
                job.result = {**(job.result or {}), "diagnostics": diagnostics}
                db.commit()
        return
    job.status = "failed"
    job.error_code = code
    job.error_message = message[:500]
    job.finished_at = utcnow()
    job.claim_expires_at = None
    if diagnostics is not None:
        job.result = {**(job.result or {}), "diagnostics": diagnostics}
    db.commit()


def _succeed(
    db: Session, job_id: str, result: dict[str, Any], *, user_id: str | None = None
) -> None:
    job = _lock_running(db, job_id)
    if job is None:
        return
    if user_id is not None:
        # 最终持锁提交前再次读取当前账号与角色，避免停用/未知角色发生在模型返回后。
        actor = (
            db.query(User)
            .filter(User.id == user_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if actor is None or actor.disabled:
            raise PreviewError("NOT_FOUND", "发起账号不可用，作业未执行")
        if not has_role(actor, ROLE_MEMBER):
            raise PreviewError("DENIED", "发起账号权限不足，作业未执行")
    job.status = "succeeded"
    job.result = result
    job.finished_at = utcnow()
    job.claim_expires_at = None
    db.commit()


def _agent_profile(db: Session, profile_id: str | None = None) -> ProtocolProfile:
    if not profile_id:
        row = db.query(Setting).filter(Setting.key == "agent_profile_id").first()
        profile_id = row.value if row and isinstance(row.value, str) else None
    if not profile_id:
        raise PreviewError("VALIDATION", "尚未配置 Agent 协议档，无法调用 AI 生成")
    profile = db.query(ProtocolProfile).filter(ProtocolProfile.id == profile_id).first()
    if profile is None:
        raise PreviewError("VALIDATION", "Agent 协议档不存在")
    if "agent" not in (profile.usages or []):
        raise PreviewError("VALIDATION", f"协议档「{profile.name}」未启用 agent 用途")
    return profile


def _snapshot(profile: ProtocolProfile) -> SimpleNamespace:
    """固化本档连接与模型配置，敏感连接仅在调用内存中使用，不访问跨线程 ORM。"""
    return SimpleNamespace(
        id=profile.id,
        name=profile.name,
        model=profile.model,
        protocol=profile.protocol,
        anthropic_version=profile.anthropic_version,
        base_url=getattr(profile, "base_url", None),
        encrypted_key=getattr(profile, "encrypted_key", None),
        visibility=getattr(profile, "visibility", None),
        reasoning_template_id=getattr(profile, "reasoning_template_id", None),
        reasoning_probe=deepcopy(getattr(profile, "reasoning_probe", None)),
    )


def _caller(profile: Any) -> Any:
    """返回只做一次协议调用的函数，供分批生成使用。

    截断重试、部分结果抢救与失败归因由 ``shared.case_preview`` 的批次执行器
    统一处理；这里再重试会让同一批调用叠加两层重试、突破整单截止时间。
    """
    # 已归属个人的模型不借用平台别名；快照中的旧连接字段只用于本档兼容回退。
    allow_alias = getattr(profile, "visibility", None) != "personal"
    base_url, model, api_key = profile_connection(profile, allow_global_alias=allow_alias)
    if not base_url or not model or not api_key:
        raise PreviewError("VALIDATION", f"Agent 协议档「{profile.name}」未配置完整")
    # 工作台归因使用本档实际解析的模型；连接只存在内存，不写入结果快照。
    profile.model = model
    profile.base_url = base_url
    profile_env_values = read_profile_env(profile.id)
    full_url = profile_env_values.full_url
    protocol_name = profile.protocol
    anthropic_version = getattr(profile, "anthropic_version", None)
    reasoning_template_id = getattr(profile, "reasoning_template_id", None)
    reasoning_probe = deepcopy(getattr(profile, "reasoning_probe", None))

    def call(system: str, user: str, **kwargs: Any) -> Any:
        """每批按固化模板调用一次，参数方言由共享映射处理。"""
        return call_protocol(
            protocol=protocol_name,
            base_url=base_url,
            full_url=full_url,
            model=model,
            api_key=api_key,
            messages=[{"role": "user", "content": user}],
            system=system,
            anthropic_version=anthropic_version,
            custom_headers=getattr(profile_env_values, "custom_headers", {}) or {},
            reasoning_template_id=reasoning_template_id,
            reasoning_probe=reasoning_probe,
            **kwargs,
        )

    return call


def _check_review_deadline(deadline: datetime | None) -> None:
    """草稿的确认期限与作业租约分别校验，超时后不得新增评分。"""
    if confirmation_expired(deadline, utcnow()):
        raise PreviewError("TIMEOUT", "用例确认已超时，评审结果未应用")


def _invoke(profile: Any, system: str, user: str, *, temperature: float, max_tokens: int, timeout_s: float,
            on_attempt: Callable[[Any, int], None] | None = None,
            deadline: datetime | None = None) -> Any:
    """评审用的单次调用：输出被截断时抬一次预算，仍截断则报预算不足。"""
    call = _caller(profile)

    def once(budget: int) -> Any:
        """首调和截断重试分别检查，拒绝的调用不计入已发生的尝试。"""
        _check_review_deadline(deadline)
        started = time.monotonic()
        result = None
        try:
            result = call(system, user, temperature=temperature, max_tokens=budget, timeout_s=timeout_s)
            return result
        finally:
            if on_attempt is not None:
                on_attempt(result, max(0, int((time.monotonic() - started) * 1000)))

    result = once(max_tokens)
    if getattr(result, "finish_reason", None) == "length":
        retry_budget = min(TRUNCATION_RETRY_CEILING, max_tokens * 2)
        if retry_budget > max_tokens:
            result = once(retry_budget)
            max_tokens = retry_budget
    if getattr(result, "finish_reason", None) == "length":
        raise PreviewError(
            "BUDGET_EXCEEDED",
            f"模型输出被长度上限截断（max_tokens={max_tokens}），请减少生成条数或拆分需求后重试",
        )
    return result


def _attempt_usage(result: Any) -> dict[str, int | None] | None:
    """只采信上游原始 usage 明确提供的非负整数，不把缺失项补成零。"""
    raw = getattr(result, "raw", None)
    usage = raw.get("usage") if isinstance(raw, dict) else None
    if not isinstance(usage, dict):
        return None

    def value(*keys: str) -> int | None:
        for key in keys:
            item = usage.get(key)
            if type(item) is int and item >= 0:
                return item
        return None

    prompt = value("prompt_tokens", "input_tokens")
    completion = value("completion_tokens", "output_tokens")
    total = value("total_tokens")
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    if prompt is None and completion is None and total is None:
        return None
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def _review_diagnostics(started: float, attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总安全耗时和实测用量；只在每次尝试的各项都已知时汇总。"""
    usage = [item.get("usage") for item in attempts]
    keys = ("prompt_tokens", "completion_tokens", "total_tokens")
    total = ({key: sum(item[key] for item in usage) for key in keys}
             if usage and all(isinstance(item, dict) and all(type(item.get(key)) is int for key in keys)
                              for item in usage) else None)
    return {"elapsed_ms": max(0, int((time.monotonic() - started) * 1000)),
            "attempts": list(attempts), "total_usage": total}


def _run_generate(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    profile = _snapshot(_agent_profile(db))
    db.commit()
    result = generate_candidates(
        str(payload.get("source_text") or ""),
        int(payload.get("max_count") or 45),
        dict(payload.get("strategy_weights") or {}),
        _caller(profile),
    )
    result["source_truncated"] = bool(payload.get("source_truncated"))
    return result


def _run_compare(db: Session, payload: dict[str, Any], user_id: str) -> dict[str, Any]:
    """消费前复查真实发起人和两档当前归属；不接受省略账号的调用路径。"""
    profile_ids = payload.get("profile_ids") or []
    if (not isinstance(profile_ids, list) or len(profile_ids) != 2
            or not all(isinstance(value, str) and value.strip() and len(value) <= 64 for value in profile_ids)
            or len(set(profile_ids)) != 2):
        raise PreviewError("VALIDATION", "对比需要两个协议档")
    profiles = [_agent_profile(db, profile_id) for profile_id in profile_ids]
    user = db.get(User, user_id)
    if user is None or user.disabled:
        raise PreviewError("NOT_FOUND", "对比发起账号不可用")
    for profile in profiles:
        if profile.visibility == "personal" and profile.owner_id != user_id:
            raise PreviewError("NOT_FOUND", "对比模型当前不可用")
    source = str(payload.get("source_text") or "")
    requirements = payload.get("confirmed_requirements", [])
    if payload.get("source_sha256") and payload["source_sha256"] != source_digest(source):
        raise PreviewError("CONCURRENCY", "需求来源快照不一致，请重新发起对比")
    try:
        validate_evidence(source, requirements)
    except ValueError as exc:
        raise PreviewError("VALIDATION", str(exc)) from exc
    snapshots = [_snapshot(profile) for profile in profiles]
    db.commit()
    callers: dict[str, Any] = {}

    def call_profile(profile: Any, system: str, user: str, **kwargs: Any) -> Any:
        # 连接参数按侧缓存：每批都重新解密密钥和读 env 文件没有意义。
        if profile.id not in callers:
            callers[profile.id] = _caller(profile)
        return callers[profile.id](system, user, **kwargs)

    result = run_compare(
        snapshots,
        str(payload.get("source_text") or ""),
        int(payload.get("max_count") or 45),
        dict(payload.get("strategy_weights") or {}),
        call_profile,
        confirmed_requirements=requirements,
        source_truncated=bool(payload.get("source_truncated")),
    )
    result["source_truncated"] = bool(payload.get("source_truncated"))
    return result


def _lock_review_job(db: Session, job_id: str, payload: dict[str, Any], user_id: str) -> CaseAiJob:
    """持有集合锁后锁作业，核对作业身份、运行状态和未过期租约。"""
    job = db.query(CaseAiJob).filter(CaseAiJob.id == job_id).populate_existing().with_for_update().first()
    if (job is None or job.status != "running" or job.kind != "review"
            or job.user_id != user_id or job.payload != payload
            or job.required_capability != "case_set:review"):
        raise PreviewError("CONCURRENCY", "评审作业已失效，结果未应用")
    expires = job.claim_expires_at
    # SQLite 测试会丢失时区，生产 PostgreSQL 使用带时区的时间戳。
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires is None or expires <= datetime.now(UTC):
        raise PreviewError("TIMEOUT", "评审租约已过期，结果未应用")
    return job


def _run_review(db: Session, payload: dict[str, Any], user_id: str, job_id: str,
                started: float, attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """评审入队修订并持锁复核，旧结果不能被写成编辑后新版本的通过凭据。"""
    case_set_id = str(payload.get("case_set_id") or "")
    case_set = (db.query(CaseSet).filter(CaseSet.id == case_set_id, CaseSet.deleted_at.is_(None))
                .populate_existing().with_for_update().first())
    if case_set is None:
        raise PreviewError("NOT_FOUND", "用例集不存在")
    if case_set.status != "generated":
        raise PreviewError("CONCURRENCY", "用例集已结束，评审结果未应用")
    _check_review_deadline(case_set.expires_at)
    revision = payload.get("revision")
    if type(revision) is not int or revision != case_set.revision:
        raise PreviewError("CONCURRENCY", "用例已变化，请对当前修订重新发起 AI 评审")
    actor = db.get(User, user_id)
    if actor is None or actor.disabled:
        raise PreviewError("NOT_FOUND", "发起账号不可用，作业未执行")
    _check_review_deadline(case_set.expires_at)
    if not case_set_is_editable(case_set) or not can_edit_case_set(actor, case_set):
        raise PreviewError("DENIED", "发起账号权限不足，作业未执行")
    _lock_review_job(db, job_id, payload, user_id)
    items = (
        db.query(CaseItem)
        .filter(CaseItem.case_set_id == case_set_id)
        .order_by(CaseItem.sort_order)
        .all()
    )
    if not items:
        raise PreviewError("VALIDATION", "用例集为空，没有可评审的内容")
    if len(items) > MAX_COUNT:
        # 与 API 入队校验一致：单次评审只覆盖前 MAX_COUNT 条，若允许继续，
        # 结果的 case_count 永远小于集合条数，入库门禁会永久卡死。
        raise PreviewError(
            "VALIDATION",
            f"AI 评审最多覆盖 {MAX_COUNT} 条用例，当前 {len(items)} 条；请拆分为更小的用例集后重试",
        )
    source_text = str(payload.get("source_text") or "").strip()
    source_truncated = bool(payload.get("source_truncated"))
    if not source_text:
        source_text = "（未提供需求文档：只评审用例自身的可执行性、重复与策略分布）"
    cases = [
        {
            "module": item.module,
            "submodule": item.submodule,
            "name": item.name,
            "strategy": item.strategy,
            "priority": item.priority,
            "feature_point": item.feature_point,
            "precondition": item.precondition,
            "steps": item.steps,
            "expected": item.expected,
            "test_type": item.test_type,
            "extras": dict(item.extras or {}),
        }
        for item in items[:MAX_COUNT]
    ]
    profile = _snapshot(_agent_profile(db))
    deadline = case_set.expires_at
    db.commit()
    system, user_prompt = build_review_prompt(source_text, cases, weights=payload.get("strategy_weights"))
    result = _invoke(
        profile, system, user_prompt,
        temperature=0.1, max_tokens=REVIEW_MAX_TOKENS, timeout_s=REVIEW_TIMEOUT_S,
        deadline=deadline,
        on_attempt=lambda response, elapsed: attempts.append(
            {"elapsed_ms": elapsed, "usage": _attempt_usage(response)}
        ),
    )
    try:
        review = parse_review(result.text)
    except (ValueError, TypeError) as exc:
        raise PreviewError("UPSTREAM", "评审输出无法解析，请重试") from exc
    review.update({
        "reviewed_at": utcnow().isoformat(),
        "case_count": len(cases),
        "source_truncated": source_truncated,
        "revision": revision,
    })
    source_kind = payload.get("source_kind")
    if source_kind in ("structure", "generation", "baseline", "document", "text"):
        review["source_kind"] = source_kind
    case_set = (db.query(CaseSet).filter(CaseSet.id == case_set_id, CaseSet.deleted_at.is_(None))
                .populate_existing().with_for_update().first())
    if case_set is None:
        raise PreviewError("NOT_FOUND", "用例集不存在")
    if case_set.status != "generated":
        raise PreviewError("CONCURRENCY", "用例集已结束，评审结果未应用")
    if case_set.revision != revision:
        raise PreviewError("CONCURRENCY", "评审期间用例已更新，旧评审结果未应用，请重新评审")
    job = _lock_review_job(db, job_id, payload, user_id)
    # 模型调用期间账号可能被停用/删除或降级：写入共享 checks/CaseReviewRun 前再次复查。
    actor = db.get(User, user_id)
    if actor is None or actor.disabled:
        raise PreviewError("NOT_FOUND", "发起账号不可用，作业未执行")
    _check_review_deadline(case_set.expires_at)
    if not case_set_is_editable(case_set) or not can_edit_case_set(actor, case_set):
        raise PreviewError("DENIED", "发起账号权限不足，作业未执行")
    checks = [
        check for check in (case_set.checks or [])
        if not (isinstance(check, dict) and check.get("kind") == "ai_review")
    ]
    checks.append({"kind": "ai_review", "case_set_id": case_set.id, **review})
    case_set.checks = checks
    db.add(CaseReviewRun(
        case_set_id=case_set.id,
        score=int(review.get("score") or 0),
        verdict=str(review.get("verdict") or ""),
        summary=str(review.get("summary") or ""),
        dimensions=review.get("dimensions") or {},
        issues=review.get("issues") or [],
        case_count=len(cases),
        source_truncated=source_truncated,
        profile_id=profile.id,
        created_by=user_id,
    ))
    # 检查项、历史与作业终态必须同一事务提交，回收后不能再落分数。
    job.status = "succeeded"
    job.result = {**review, "diagnostics": _review_diagnostics(started, attempts)}
    job.finished_at = utcnow()
    job.claim_expires_at = None
    db.commit()
    return review


def run_case_ai_job(job_id: str) -> None:
    """执行一条已领取的用例 AI 任务。失败只写错误码和固定文案。"""
    db = SessionLocal()
    started = time.monotonic()
    attempts: list[dict[str, Any]] = []
    kind = ""
    try:
        job = db.query(CaseAiJob).populate_existing().filter(CaseAiJob.id == job_id).first()
        if job is None or job.status != "running":
            return
        if _lease_expired(job):
            # 租约已过期：不再发起模型调用；由回收流程统一记为 TIMEOUT。
            db.rollback()
            return
        payload = dict(job.payload or {})
        kind = job.kind
        user_id = job.user_id
        if kind in ("generate", "review"):
            # 消费前复查发起账号：停用或已删除账号的排队作业不得继续调用模型。
            # 对比保留 _run_compare 内原有校验顺序与文案。
            user = db.get(User, user_id)
            if user is None or user.disabled:
                raise PreviewError("NOT_FOUND", "发起账号不可用，作业未执行")
        expected_capability = (
            "case_set:review" if kind == "review"
            else "account:active" if kind in ("generate", "compare")
            else None
        )
        if expected_capability is None or job.required_capability != expected_capability:
            raise PreviewError("DENIED", "发起账号权限不足，作业未执行")
        db.commit()
        if kind == "generate":
            result = _run_generate(db, payload)
            # 生成类结果在模型调用结束后再复查一次发起账号，避免停用后仍落库。
            actor = db.get(User, user_id)
            if actor is None or actor.disabled:
                raise PreviewError("NOT_FOUND", "发起账号不可用，作业未执行")
        elif kind == "compare":
            result = _run_compare(db, payload, user_id)
            actor = db.get(User, user_id)
            if actor is None or actor.disabled:
                raise PreviewError("NOT_FOUND", "对比发起账号不可用")
        elif kind == "review":
            _run_review(db, payload, user_id, job_id, started, attempts)
            return
        else:
            raise PreviewError("VALIDATION", "未知的用例 AI 任务")
        _succeed(db, job_id, result, user_id=user_id)
    except PreviewError as exc:
        db.rollback()
        _fail(db, job_id, exc.code, exc.message, _review_diagnostics(started, attempts) if kind == "review" else None)
    except ProtocolCallError as exc:
        db.rollback()
        _fail(db, job_id, exc.code, exc.message, _review_diagnostics(started, attempts) if kind == "review" else None)
    except Exception as exc:
        log_exception_safely(logger, logging.ERROR, "case ai job %s failed", job_id, exc=exc)
        db.rollback()
        _fail(db, job_id, "INTERNAL", "AI 生成调用失败，请稍后重试",
              _review_diagnostics(started, attempts) if kind == "review" else None)
    finally:
        db.close()
