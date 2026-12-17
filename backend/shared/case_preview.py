"""页面候选用例的生成与对比，以及 API / Worker 共用的分批执行器。

模型调用由调用方注入：API 单测可以直接传入假模型，Worker 用自己的协议客户端。
分批执行器在线程池里只做「调模型 + 解析」这类纯计算，不碰数据库会话；
取消检查、进度推送和落库都由调用方在主线程完成。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any

from shared.case_compare import compare_case_runs
from shared.case_compare_workbench import (
    PROMPT_VERSION,
    evidence_prompt,
    prepare_source,
    requirement_candidates,
    source_digest,
    validate_evidence,
    workbench_comparison,
)
from shared.casegen import (
    batch_requirement_excerpt,
    build_prompts,
    generation_token_budget,
    mark_pending_complete,
    parse_cases_with_stats,
    plan_generation_batches,
    prepare_generated_cases,
    salvage_cases,
)
from shared.reasoning_templates import (
    TemplateConfigError,
    background_reasoning,
    get_template,
    validated_efforts,
)

logger = logging.getLogger("case_preview")

# 单批模型调用上限。15 条一批的输出约 8K token，180s 足够常见模型完成；
# 超时只损失这一批，其余批次照常保留。
BATCH_TIMEOUT_S = 180.0
# 同时在途的批次数。串行 4 批 60 条会超过 5 分钟，3 路并发约两轮完成；
# 再高容易触发上游限流（429 只算该批失败，不影响其余批次）。
BATCH_PARALLELISM = 3
# 页面生成的墙钟总预算：前端最多等 290s（CASE_AI_WAIT_MS），留出轮询与落库余量。
GENERATION_TIMEOUT_S = 270.0
# 截断后抬预算重试至少要剩这么多时间，否则重试注定超时、白烧 token。
MIN_RETRY_S = 30.0
# 输出被截断时重试预算的上限，与 Worker / api llm_client 同口径。
TRUNCATION_RETRY_CEILING = 32768
# 墙钟截止后再等在途批次的宽限：socket 超时按「空闲」计时，慢速吐字的上游
# 可以拖过单批超时，这里保证整单一定在截止附近收束。
DEADLINE_GRACE_S = 5.0
# 主线程等待在途批次时的检查间隔：期间执行取消 / 租约检查。
POLL_INTERVAL_S = 3.0


class PreviewError(Exception):
    """候选整理失败。code 使用平台错误码字符串。"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass
class BatchResult:
    """单批执行结果：成功时 ``cases`` 非空，失败时 ``code`` 给出平台错误码。"""

    title: str
    cases: list[dict] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    code: str | None = None
    message: str = ""
    truncated: bool = False
    salvaged: bool = False
    budget: int = 0
    usage: dict[str, int] = field(default_factory=dict)
    usage_available: bool = False
    target: int = 0
    attempts: int = 0
    plan_index: int | None = None


@dataclass
class GenerationOutcome:
    """整单分批生成的汇总。调用方据此落库、给出部分成功提示或失败原因。"""

    total: int
    cases: list[dict] = field(default_factory=list)
    results: list[BatchResult] = field(default_factory=list)
    deadline_hit: bool = False
    stopped: bool = False
    last_budget: int = 0
    plan: list[dict] = field(default_factory=list)

    @property
    def failures(self) -> list[BatchResult]:
        return [item for item in self.results if item.code]

    @property
    def succeeded(self) -> int:
        return sum(1 for item in self.results if not item.code)

    @property
    def skipped(self) -> int:
        """因总预算耗尽或被叫停而没有执行的批次数。"""
        return self.total - len(self.results)

    def parse_stats(self) -> dict[str, int]:
        merged = {"dropped_missing_name": 0, "dropped_non_object": 0}
        for item in self.results:
            for key in merged:
                merged[key] += int(item.stats.get(key) or 0)
        return merged

    def usage(self) -> dict[str, int]:
        merged = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        for item in self.results:
            for key in merged:
                merged[key] += int(item.usage.get(key) or 0)
        return merged


def _provider_code(exc: Exception) -> tuple[str, str] | None:
    """取出平台错误码与安全文案；不是平台错误时返回 None 交给调用方按程序错误处理。"""
    code = getattr(exc, "code", None)
    if hasattr(code, "value"):
        code = code.value
    if not isinstance(code, str) or not code:
        return None
    message = getattr(exc, "message", None)
    return code, message if isinstance(message, str) else ""


def _usage_of(result: Any) -> dict[str, int]:
    """只聚合规范化的非负整数用量，布尔值或缺字段均不作为计数。"""
    usage = getattr(result, "usage", None) or {}
    if not isinstance(usage, dict) or not all(type(usage.get(key)) is int and usage[key] >= 0
                                           for key in ("prompt_tokens", "completion_tokens", "total_tokens")):
        return {}
    return {
        key: int(usage.get(key) or 0)
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }


def _usage_available(result: Any) -> bool:
    """真实响应必须带用量，适配器补的零不能冒充供应商的实测。"""
    if not _usage_of(result):
        return False
    raw = getattr(result, "raw", None)
    if raw is None:
        return True  # 注入调用器已明确提供规范用量，如隔离测试替身。
    if not isinstance(raw, dict) or not isinstance(raw.get("usage"), dict):
        return False
    values = raw["usage"]
    return any(all(type(values.get(key)) is int and values[key] >= 0 for key in pair)
               for pair in (("prompt_tokens", "completion_tokens"), ("input_tokens", "output_tokens")))


def measured_usage(result: Any) -> dict[str, int] | None:
    """单次请求的实测用量。整批是否完整由批次汇总单独判断，不能抹掉已知调用。"""
    return _usage_of(result) if _usage_available(result) else None


def _run_one_batch(
    batch: dict,
    weights: dict[str, int],
    invoke: Callable[..., Any],
    deadline_at: float,
    batch_timeout_s: float,
) -> BatchResult:
    """在线程里执行一批，调用器可按次核算，生成器本身不持有数据库会话。"""
    outcome = BatchResult(title=batch["title"], target=batch["target"])
    system, user_prompt = build_prompts(
        batch["text"], batch["target"], weights=weights,
        module_name=batch.get("module") or "", focus=batch.get("focus"),
    )
    budget = generation_token_budget(batch["target"])
    outcome.budget = budget
    timeout = max(1.0, min(batch_timeout_s, deadline_at - time.monotonic()))
    first_text = ""
    try:
        outcome.attempts += 1
        result = invoke(system, user_prompt, temperature=0.3, max_tokens=budget, timeout_s=timeout)
        outcome.usage = _usage_of(result)
        outcome.usage_available = _usage_available(result)
        if getattr(result, "finish_reason", None) == "length" and budget < TRUNCATION_RETRY_CEILING:
            leftover = deadline_at - time.monotonic()
            if leftover >= MIN_RETRY_S:
                first_text = getattr(result, "text", "") or ""
                budget = min(TRUNCATION_RETRY_CEILING, budget * 2)
                outcome.budget = budget
                outcome.attempts += 1
                result = invoke(
                    system, user_prompt, temperature=0.3, max_tokens=budget,
                    timeout_s=max(1.0, min(batch_timeout_s, leftover)),
                )
                retry_usage = _usage_of(result)
                outcome.usage_available = outcome.usage_available and _usage_available(result)
                outcome.usage = {
                    key: outcome.usage.get(key, 0) + retry_usage.get(key, 0) for key in retry_usage
                } or outcome.usage
    except Exception as exc:
        # 已尝试的请求没有返回用量，尤其重试失败时不能把首次用量当整批实测。
        outcome.usage_available = False
        parts = _provider_code(exc)
        if parts is None:
            raise
        # 重试失败时，首次截断输出里已经完整的用例仍然可用。
        salvaged = salvage_cases(first_text) if first_text else []
        if salvaged:
            outcome.cases, outcome.truncated, outcome.salvaged = salvaged, True, True
            return outcome
        outcome.code, outcome.message = parts
        return outcome

    text = (getattr(result, "text", "") or "").strip()
    if getattr(result, "finish_reason", None) == "length":
        outcome.truncated = True
        salvaged = salvage_cases(text) or (salvage_cases(first_text) if first_text else [])
        if salvaged:
            outcome.cases, outcome.salvaged = salvaged, True
            return outcome
        outcome.code = "BUDGET_EXCEEDED"
        outcome.message = f"输出被长度上限截断（max_tokens={budget}）"
        return outcome
    if not text:
        outcome.code, outcome.message = "UPSTREAM", "模型返回空内容"
        return outcome
    try:
        outcome.cases, outcome.stats = parse_cases_with_stats(text)
    except (ValueError, TypeError):
        outcome.code, outcome.message = "UPSTREAM", "输出无法解析为用例"
    return outcome


def run_generation_batches(
    source_text: str,
    max_count: int,
    weights: dict[str, int],
    invoke: Callable[..., Any],
    *,
    deadline_at: float,
    batch_timeout_s: float = BATCH_TIMEOUT_S,
    parallelism: int = BATCH_PARALLELISM,
    should_stop: Callable[[], bool] | None = None,
    on_batch: Callable[[GenerationOutcome, BatchResult], None] | None = None,
    batches: list[dict] | None = None,
) -> GenerationOutcome:
    """按 ``plan_generation_batches`` 的计划分批生成，部分批次失败时保留成功批次。

    - 每批独立超时，任一批超时 / 截断 / 解析失败只记为该批失败；
    - 同时在途不超过 ``parallelism`` 批，新批次提交前检查 ``should_stop`` 与总截止；
    - 到达 ``deadline_at`` 后不再提交新批次，在途批次最多再等 ``DEADLINE_GRACE_S``；
    - ``invoke`` 与解析在线程中执行；``should_stop`` / ``on_batch`` 只在调用线程执行，
      可以安全访问数据库会话。
    """
    plan = batches if batches is not None else plan_generation_batches(source_text, max_count)
    outcome = GenerationOutcome(total=len(plan), plan=plan)
    queue = list(enumerate(plan))
    pending: dict[Any, int] = {}
    pool = ThreadPoolExecutor(max_workers=max(1, parallelism), thread_name_prefix="casegen")
    try:
        while queue or pending:
            if should_stop is not None and should_stop():
                outcome.stopped = True
                break
            while queue and len(pending) < max(1, parallelism):
                if deadline_at - time.monotonic() <= 0:
                    outcome.deadline_hit = True
                    queue.clear()
                    break
                index, batch = queue.pop(0)
                future = pool.submit(
                    _run_one_batch, batch, weights, invoke, deadline_at, batch_timeout_s,
                )
                pending[future] = index
            if not pending:
                break
            done, _ = wait(list(pending), timeout=POLL_INTERVAL_S, return_when=FIRST_COMPLETED)
            for future in done:
                index = pending.pop(future)
                result = future.result()
                result.plan_index = index
                outcome.results.append(result)
                outcome.last_budget = max(outcome.last_budget, result.budget)
                if result.cases:
                    outcome.cases.extend(result.cases)
                if on_batch is not None:
                    on_batch(outcome, result)
                if result.code == "VALIDATION":
                    # 配置类错误对每一批都一样，继续只会重复失败。
                    queue.clear()
            if pending and time.monotonic() > deadline_at + DEADLINE_GRACE_S:
                outcome.deadline_hit = True
                for index in pending.values():
                    outcome.results.append(BatchResult(
                        title=plan[index]["title"], code="TIMEOUT", message="超过整单生成时限",
                        plan_index=index,
                    ))
                pending.clear()
                queue.clear()
    finally:
        # 在途线程无法强行中断，只放弃等待；它们会在各自的单批超时内结束。
        pool.shutdown(wait=False, cancel_futures=True)
    return outcome


def describe_failure(outcome: GenerationOutcome, budget_s: float) -> tuple[str, str]:
    """整单没有产出任何用例时，给出准确的错误码与可操作的文案。

    旧实现把「唯一一批超时」也报成 UPSTREAM「批失败」，用户和监控都看不出是超时。
    """
    failures = outcome.failures
    total = outcome.total
    if not failures and outcome.deadline_hit:
        return "TIMEOUT", f"生成超过总时限 {int(budget_s)}s 仍未产出可用用例，请减少条数或拆分需求后重试"
    codes = {item.code for item in failures}
    if codes == {"VALIDATION"}:
        return "VALIDATION", failures[0].message or "模型配置不完整，无法生成用例"
    if codes == {"TIMEOUT"}:
        return (
            "TIMEOUT",
            f"模型在时限内没有返回（{len(failures)}/{total} 批超时），"
            "请稍后重试，或减少条数、换用响应更快的模型",
        )
    if codes == {"BUDGET_EXCEEDED"}:
        return (
            "BUDGET_EXCEEDED",
            f"模型输出被长度上限截断（max_tokens={outcome.last_budget}），"
            "请减少生成条数或拆分需求后重试",
        )
    reasons = "、".join(sorted(code for code in codes if code)) or "无有效输出"
    return (
        "UPSTREAM",
        f"模型未产出可用用例（{len(failures)}/{total} 批失败：{reasons}），可减少条数或拆分需求后重试",
    )


def partial_notice(outcome: GenerationOutcome) -> str:
    """部分批次失败或未执行时的提示文案；全部成功时返回空串。"""
    failed = outcome.failures
    skipped = outcome.skipped
    if not failed and not skipped:
        return ""
    parts = [f"分批生成 {outcome.succeeded}/{outcome.total} 批成功"]
    if failed:
        shown = "、".join(f"{item.title}({item.code})" for item in failed[:5])
        parts.append(f"失败批次：{shown}")
    if skipped:
        parts.append(f"{skipped} 批因时限未执行")
    return "；".join(parts)


def generation_batch_summary(outcome: GenerationOutcome) -> list[dict]:
    """只返回实际批次状态和整理前候选数，不携带需求正文或标题。"""
    results = {row.plan_index: row for row in outcome.results}
    batches = []
    for index, _batch in enumerate(outcome.plan):
        result = results.get(index)
        if result is None:
            status = "not_run"
        elif result.code:
            status = "failed"
        else:
            status = "partial" if result.truncated else "completed"
        batches.append({"status": status, "candidate_count": len(result.cases) if result else 0})
    return batches


def _generation_scope(outcome: GenerationOutcome, source_text: str, cases: list[dict]) -> dict:
    """按计划标记真实执行状态，并对整理后的候选提供原文关联线索。"""
    batches = []
    for index, (batch, summary) in enumerate(zip(outcome.plan, generation_batch_summary(outcome), strict=True)):
        row = {"id": f"batch-{index + 1}", "title": batch["title"][:200], **summary}
        status = summary["status"]
        if status != "completed":
            row["source_text"] = batch_requirement_excerpt(batch)
        batches.append(row)
    source = prepare_source(source_text)
    rules = [{"id": rule["id"], "title": rule["title"], "evidence": rule["evidence"],
              "candidate_count": len(requirement_candidates(rule, cases, include_index_id=False))}
             for rule in source["requirements"]]
    return {"batches": batches, "requirements": rules,
            "requirements_truncated": source["requirements_truncated"]}


def _finalize(
    outcome: GenerationOutcome,
    source_text: str,
    max_count: int,
    weights: dict[str, int],
) -> dict[str, Any]:
    """把分批结果整理成候选：去重、按配比裁剪、自检；没有任何用例时抛 PreviewError。"""
    if not outcome.cases:
        code, message = describe_failure(outcome, GENERATION_TIMEOUT_S)
        raise PreviewError(code, message)
    cases, checks, dropped = prepare_generated_cases(
        outcome.cases, max_count, weights=weights, source_text=source_text,
    )
    if not cases:
        raise PreviewError("UPSTREAM", "模型未返回符合所选策略的有效用例")
    notice = partial_notice(outcome)
    if notice:
        # 部分批次失败时候选不完整，必须在采纳前提示，而不是静默少几条。
        checks = [*checks, {"level": "warning", "code": "partial_generation", "message": notice}]
    return {
        "items": [mark_pending_complete(case) for case in cases],
        "checks": checks,
        "dropped": {**dropped, **outcome.parse_stats()},
        "generation_scope": _generation_scope(outcome, source_text, cases),
        "usage": outcome.usage(),
    }


def generate_candidates(
    source_text: str,
    max_count: int,
    weights: dict[str, int],
    call_model: Any,
    *,
    budget_s: float = GENERATION_TIMEOUT_S,
    parallelism: int = BATCH_PARALLELISM,
) -> dict[str, Any]:
    """分批调用注入的模型并返回候选结构（不含 source_truncated）。

    与 Worker 任务共用 ``plan_generation_batches``：60 条不再一次性请求，部分批次
    失败时保留成功批次并在 ``checks`` 里给出 ``partial_generation`` 提示。
    ``call_model`` 依赖非线程安全资源（如请求级数据库会话）时传 ``parallelism=1``。
    """
    outcome = run_generation_batches(
        source_text, max_count, weights, call_model,
        deadline_at=time.monotonic() + budget_s, parallelism=parallelism,
    )
    result = _finalize(outcome, source_text, max_count, weights)
    # 单模型生成的响应契约不含 usage（只有对比的 runs[] 带用量）。
    result.pop("usage", None)
    return result


def _failed_run(profile: Any, code: str, message: str, elapsed_ms: int) -> dict[str, Any]:
    """失败侧保持空候选与未知用量，不能把失败当零质量或实测零 Token。"""
    return {
        "profile_id": profile.id,
        "profile_name": profile.name,
        "model": getattr(profile, "model", "") or "",
        "ok": False,
        "error": {"code": code, "message": message},
        "elapsed_ms": elapsed_ms,
        "items": [],
        "checks": [],
        "dropped": {},
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "usage_available": False,
    }


def _generation_config(profile: Any, results: list[BatchResult]) -> dict[str, Any]:
    """记录实际执行批次的预算与受控思考档位，不返回端点或探测原文。"""
    template_id = getattr(profile, "reasoning_template_id", None)
    effort = None
    temperature: float | None = 0.3
    batches: list[dict] = []
    try:
        if template_id:
            supported = validated_efforts(getattr(profile, "reasoning_probe", None), get_template(template_id))
            effort = next((item for item in ("off", "low", "medium", "high", "max") if item in supported), None)
        for result in results:
            if not result.attempts:
                continue  # 尚未收束的在途请求不补造预算、目标或尝试次数。
            budget, options = background_reasoning(
                template_id=template_id, probe=getattr(profile, "reasoning_probe", None),
                base_url=getattr(profile, "base_url", "") or "", model=getattr(profile, "model", "") or "",
                protocol=getattr(profile, "protocol", "") or "", max_tokens=result.budget,
            )
            if options.get("omit_temperature"):
                temperature = None
            batches.append({"title": result.title, "target": result.target, "max_tokens": budget,
                            "attempts": result.attempts})
    except (TemplateConfigError, ValueError):
        # 配置失败时不猜档位或已执行预算；错误已在本侧结果中报告。
        effort, batches = None, []
    return {"prompt_version": PROMPT_VERSION, "temperature": temperature,
            "reasoning_template_id": template_id, "reasoning_effort": effort, "batches": batches,
            "budget_policy": "各批独立预算；截断最多重试一次。max_tokens 为该批最后一次协议预算，非实测输出量"}


def _one_side(
    profile: Any,
    source_text: str,
    max_count: int,
    weights: dict[str, int],
    call_profile: Any,
    deadline_at: float,
    parallelism: int,
    requirements: list[dict] | None = None,
) -> dict[str, Any]:
    """跑一侧模型。失败留在该侧，不让另一侧被整单错误盖掉。"""
    started = time.perf_counter()
    outcome: GenerationOutcome | None = None

    def invoke(system: str, user_prompt: str, **kwargs: Any) -> Any:
        # 仅附当前批原文实际包含的条目，不让全局索引把别的批次规则重复生成。
        relevant = [row for row in (requirements or []) if row["evidence"] in user_prompt]
        return call_profile(profile, system, user_prompt + evidence_prompt(relevant), **kwargs)

    try:
        outcome = run_generation_batches(
            source_text, max_count, weights, invoke,
            deadline_at=deadline_at, parallelism=parallelism,
        )
        payload = _failed_run(profile, "INTERNAL", "", 0)
        payload.update({"ok": True, "error": None, **_finalize(outcome, source_text, max_count, weights)})
        payload["usage_available"] = bool(outcome.results) and all(item.usage_available for item in outcome.results)
    except PreviewError as exc:
        payload = _failed_run(profile, exc.code, exc.message, 0)
    except Exception as exc:
        # 未知异常只记类型，不把原文交给浏览器。
        logger.warning("模型对比单侧失败 type=%s", type(exc).__name__)
        payload = _failed_run(profile, "INTERNAL", "AI 生成调用失败，请稍后重试", 0)
    payload["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    if outcome and any(item.attempts and item.code != "VALIDATION" for item in outcome.results):
        payload["generation_config"] = _generation_config(profile, outcome.results)
    return payload


def run_compare(
    profiles: list[Any],
    source_text: str,
    max_count: int,
    weights: dict[str, int],
    call_profile: Any,
    *,
    budget_s: float = GENERATION_TIMEOUT_S,
    confirmed_requirements: list[dict] | None = None,
    source_truncated: bool = False,
) -> dict[str, Any]:
    """两侧并行生成，各自分批；墙钟接近较慢的一侧。

    两侧共享同一个截止时间，每侧并发减半，避免对比时同时打出 6 路请求触发限流。
    """
    requirements = confirmed_requirements if confirmed_requirements is not None else []
    try:
        validate_evidence(source_text, requirements)
    except ValueError as exc:
        raise PreviewError("VALIDATION", str(exc)) from exc
    deadline_at = time.monotonic() + budget_s
    per_side = max(1, BATCH_PARALLELISM // 2)
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="case-compare")
    try:
        futures = [
            pool.submit(
                _one_side, profile, source_text, max_count, weights, call_profile, deadline_at, per_side, requirements,
            )
            for profile in profiles
        ]
        runs: list[dict[str, Any]] = []
        for profile, future in zip(profiles, futures, strict=True):
            try:
                runs.append(future.result(timeout=max(1.0, deadline_at - time.monotonic()) + 15))
            except FutureTimeout:
                runs.append(_failed_run(
                    profile,
                    "TIMEOUT",
                    "模型对比超时，请减少生成条数后重试",
                    int(budget_s * 1000),
                ))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    comparison = compare_case_runs(
        runs[0]["items"] if runs[0]["ok"] else [],
        runs[1]["items"] if runs[1]["ok"] else [],
        weights,
        left_name=runs[0]["profile_name"] or "模型 A",
        right_name=runs[1]["profile_name"] or "模型 B",
        left_ok=bool(runs[0]["ok"]),
        right_ok=bool(runs[1]["ok"]),
        source_text=source_text,
    )
    comparison.update(workbench_comparison(
        runs[0]["items"] if runs[0]["ok"] else [], runs[1]["items"] if runs[1]["ok"] else [], requirements,
    ))
    return {"runs": runs, "comparison": comparison,
            "snapshot": {"source_text": source_text, "source_sha256": source_digest(source_text),
                         "source_truncated": source_truncated, "confirmed_requirements": requirements,
                         "strategy_weights": dict(weights), "max_count": max_count, "prompt_version": PROMPT_VERSION}}
