"""用例生成 Skill 真实执行器（M2 W8 / PRD 5.4.1）。

执行流程：
1. 读任务快照 ``case_source``（file_id 或 text）：文本、DOCX、文字层 PDF、Excel
   共用安全正文提取，经选定 Agent 协议档 LLM 按实际策略配比生成；
2. 规模口径：目标中等 45 条，硬上限 80（PRD：简单/中/复杂 20/45/80）；
   分批计划总数受 80 约束，合并后按配比裁剪到目标条数；
3. 自检红字（P0）：无核心正向、缺约束反向 → 写入 ``case_sets.checks``；
   质量警告（矛盾、近似重复、臆造前提、分支缺口）一并写入，不单独阻断入库；
4. 落库用例集（generated）与用例行，任务转 ``awaiting_case_confirm``，
   ``expires_at = now + 72h``；确认/废弃由 api 侧 confirm/cancel 联动任务终态，
   72h 未确认由主循环扫描器取消；
5. 分批与时限：按 ``shared.casegen.plan_generation_batches`` 拆成每批 ≤15 条，
   最多 3 批并发、单批 180s，整单 5 分钟。任一批失败只损失该批，全部失败才按
   真实原因（TIMEOUT / BUDGET_EXCEEDED / UPSTREAM）失败。

分批计划、提示词、解析与失败归因由 ``shared.case_preview`` / ``shared.casegen``
提供，与页面生成（Worker ``case_ai``）共用同一份实现。
"""

from __future__ import annotations

import logging
import time
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from shared.case_model_binding import GENERATION_BINDING_KEY, generation_binding
from shared.case_preview import (
    BATCH_PARALLELISM,
    BATCH_TIMEOUT_S,
    PreviewError,
    describe_failure,
    generation_batch_summary,
    partial_notice,
    run_generation_batches,
)
from shared.case_task_progress import (
    AWAITING_CONFIRM_MESSAGE,
    generated_case_event_message,
    public_generation_scope,
)
from shared.casegen import (
    MAX_COUNT,
    MODEL_RESERVED_KEYS,
    SOURCE_MAX_CHARS,
    TARGET_COUNT,
    clip_case_fields,
    clip_source,
    incomplete_case_fields,
    plan_generation_batches,
    prepare_generated_cases,
    validate_strategy_weights,
)
from shared.document_text import MAX_DOCUMENT_BYTES, DocumentTextError, extract_document_text
from shared.role_notifications import notify_pending_case_confirm
from sqlalchemy.orm import Session

from .db import SessionLocal
from .events import push_ws
from .models import (
    CaseItem,
    CaseSet,
    Notification,
    ProtocolProfile,
    Setting,
    StoredFile,
    Task,
    TaskEvent,
    User,
    utcnow,
)
from .profile_env import profile_connection, read_profile_env
from .protocol import call_protocol
from .task_budget import TaskBudget, format_usd
from .task_state import claim_running_task_for_terminal_write, is_cancelled, is_lease_lost

logger = logging.getLogger("worker.testcase")

# ─── 超时与确认窗口口径（PRD 5.4.1） ───
# 整单生成总时限（PRD：5 分钟）。到时限后不再派发新批次，已完成的批次照常落库。
# 3 路并发下 60 条（4 批）约两轮，单批 180s 上限内可以完成。
TOTAL_GENERATION_BUDGET_S = 300.0
CONFIRM_WINDOW_H = 72  # 确认窗口：72h 未确认由扫描器取消


def _fail(
    db: Session, task_id: str, worker_id: str | None, code: str, message: str, *, notify: bool = True,
) -> None:
    """任务失败收尾：落终态、写错误时间线并推送 WS error 事件。

    ``notify=False`` 用于发起账号行已不存在等场景，避免写入通知时触发用户外键失败，
    从而回滚任务终态。
    """
    task = claim_running_task_for_terminal_write(db, task_id)
    if not task or task.claimed_by_worker_id != worker_id or is_lease_lost(task_id):
        logger.info("testcase task %s skipped failure because execution is no longer owned", task_id)
        return
    task.status = "failed"
    task.finished_at = utcnow()
    task.result = {**(task.result or {}), "error_code": code, "error_message": message}
    db.add(TaskEvent(task_id=task.id, event="error", level="error", message=message, payload={"code": code}))
    # N-08：失败通知只带任务 ID、错误码与安全文案，不复制上游原文。
    if notify:
        db.add(
            Notification(
                user_id=task.created_by,
                type="task_failed",
                title="用例生成失败",
                body=str(message or "任务执行失败")[:1000],
                link=f"/tasks?task_id={task.id}",
                dedupe_key=f"task:{task.id}:failed",
            )
        )
    db.commit()
    push_ws(task.session_id, "error", {"code": code, "message": message}, task_id=task.id)
    logger.warning("testcase task %s failed (%s): %s", task.id, code, message)


def _read_source(db: Session, case_source: dict, user_id: str) -> str:
    """消费前复验文件归属，与 API/Agent 共用安全解析，保留真实截断信号。"""
    text = (case_source.get("text") or "").strip()
    if text:
        # 不在读取层截断：上层需要知道「是否发生过截断」才能提示用户拆分需求。
        return text
    file_id = case_source.get("file_id")
    if not file_id:
        raise ValueError("case_source 缺少 file_id 或 text")
    stored = db.query(StoredFile).filter(StoredFile.id == file_id).first()
    # 排队后权限可能变化，消费前必须复验；知道文件 ID 不构成读取授权。
    if not stored or stored.uploaded_by != user_id or not stored.storage_path:
        raise FileNotFoundError("来源文件不存在或已删除")
    path = Path(stored.storage_path)
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_DOCUMENT_BYTES + 1)
    except FileNotFoundError as exc:
        # 消费层会展示这段安全文案，不能把磁盘内部路径放进任务错误。
        raise FileNotFoundError("来源文件已从磁盘移除") from exc
    except OSError as exc:
        logger.debug("来源文档读取失败 type=%s", type(exc).__name__)
        raise DocumentTextError("读取来源文档失败，请重新上传") from exc
    return extract_document_text(content, filename=stored.filename, kind=stored.kind)


def _to_case_items(case_set_id: str, cases: list[dict]) -> list[CaseItem]:
    """把模型输出的用例字典转换为待落库的 CaseItem 行（固定字段 + 透传扩展键）。"""
    fixed = {
        "strategy", "priority", "module", "submodule", "feature_point",
        "name", "precondition", "steps", "expected", "test_type",
    }
    # 与 API 保存口径一致：模型只能提供业务扩展列，不能覆盖数据库身份和状态。
    items: list[CaseItem] = []
    for index, case in enumerate(cases):
        # 与 API CaseIn 的字段上限对齐：解析路径之外的调用也不能把超长
        # feature_point/test_type 落库，否则整表保存会 400。
        case = clip_case_fields(case)
        extras = {k: v for k, v in case.items() if k not in fixed | MODEL_RESERVED_KEYS}
        name = str(case.get("name") or "")
        expected = str(case.get("expected") or "")
        items.append(
            CaseItem(
                case_set_id=case_set_id,
                strategy=str(case.get("strategy") or "正向"),
                priority=str(case.get("priority") or "FHX"),
                module=str(case.get("module") or ""),
                submodule=str(case.get("submodule") or ""),
                feature_point=str(case.get("feature_point") or ""),
                name=name,
                precondition=str(case.get("precondition") or ""),
                steps=str(case.get("steps") or ""),
                expected=expected,
                test_type=str(case.get("test_type") or ""),
                extras=extras,
                pending_complete=bool(incomplete_case_fields(case)),
                sort_order=index,
            )
        )
    return items


def _pick_generation_profile(db: Session, profile_id: str | None, owner_id: str | None = None):
    """保留任务选定的模型及归属；思考风险由已验证档位处理，不擅自换模型。"""
    preferred = (
        db.query(ProtocolProfile).filter(ProtocolProfile.id == profile_id).first()
        if profile_id
        else None
    )
    if preferred is not None and (
        getattr(preferred, "visibility", "platform") == "personal"
        and preferred.owner_id != owner_id
    ):
        preferred = None

    return preferred, False


def run_testcase(task_id: str) -> None:
    """testcase 任务真实执行入口：生成用例集并转入 awaiting_case_confirm。"""
    db = SessionLocal()
    task: Task | None = None
    worker_id: str | None = None
    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            logger.error("testcase task %s not found, skip execution", task_id)
            return
        worker_id = task.claimed_by_worker_id
        user = db.get(User, task.created_by)
        if user is None or user.disabled:
            # 消费前复查发起账号：管理员停用成员后，已排队任务不得继续调用模型。
            # 用户行缺失时不能写失败通知，避免用户外键失败回滚任务终态。
            _fail(
                db, task_id, worker_id, "NOT_FOUND", "任务发起账号不可用，任务未执行",
                notify=user is not None,
            )
            return
        if task.required_capability != "account:active":
            _fail(
                db,
                task_id,
                worker_id,
                "DENIED",
                "任务发起账号权限不足，任务未执行",
                notify=True,
            )
            return
        config = task.config or {}
        case_source = config.get("case_source") or {}
        if not case_source:
            _fail(db, task_id, worker_id, "VALIDATION", "任务快照缺少 case_source，无法生成用例")
            return

        # ─── 读取来源文档 ───
        try:
            source_text = _read_source(db, case_source, task.created_by)
        except FileNotFoundError as exc:
            _fail(db, task_id, worker_id, "VALIDATION", str(exc))
            return
        except ValueError as exc:
            _fail(db, task_id, worker_id, "VALIDATION", str(exc))
            return
        except Exception as exc:
            _fail(db, task_id, worker_id, "VALIDATION", "来源文档内容不可读，请改用文本输入")
            logger.exception("testcase task %s source read error: %s", task_id, exc)
            return
        if not source_text.strip():
            _fail(db, task_id, worker_id, "VALIDATION", "来源文档内容为空，无法生成用例")
            return
        source_text, source_truncated = clip_source(source_text)
        if source_truncated:
            # 截断必须留痕：否则用户会以为整份需求都参与了生成。
            db.add(TaskEvent(
                task_id=task.id, event="progress",
                message=(
                    f"来源文档超过 {SOURCE_MAX_CHARS} 字符，仅前 {SOURCE_MAX_CHARS} 字符参与生成；"
                    "建议拆分需求后分别生成，避免后半段未被覆盖"
                ),
            ))
            db.commit()

        max_count = config.get("max_count", TARGET_COUNT)
        try:
            if type(max_count) is not int or not 1 <= max_count <= MAX_COUNT:
                raise ValueError("max_count 须为 1–80 的整数")
            weights = validate_strategy_weights(config.get("strategy_weights"))
        except ValueError as exc:
            _fail(db, task_id, worker_id, "VALIDATION", f"用例生成参数无效：{exc}")
            return

        # ─── 解析 Agent 协议档并调用 LLM 生成（六策略配比） ───
        # 任务快照里的 profile_ids 是用户创建任务时的显式选择，优先使用它；
        # 只有快照缺省（历史任务）才回落到全局 Agent 协议档，避免报告归因与实际
        # 模型不一致。
        snapshot_ids = config.get("profile_ids", [])
        bound = GENERATION_BINDING_KEY in config
        invalid_model = "确认时选择的生成模型已变更或不可用，请重新发起生成"
        if (not isinstance(snapshot_ids, list)
                or any(not isinstance(pid, str) or not pid.strip() for pid in snapshot_ids)
                or (bound and len(snapshot_ids) != 1)):
            _fail(db, task_id, worker_id, "VALIDATION", invalid_model)
            return
        row = db.query(Setting).filter(Setting.key == "agent_profile_id").first()
        default_id = row.value.strip() if row and isinstance(row.value, str) else None
        profile_id = snapshot_ids[0] if snapshot_ids else default_id
        profile, _profile_switched = _pick_generation_profile(db, profile_id, task.created_by)
        if bound and (not profile or "agent" not in (profile.usages or [])):
            _fail(db, task_id, worker_id, "VALIDATION", invalid_model)
            return
        if not profile:
            _fail(db, task_id, worker_id, "VALIDATION", "未配置 Agent 协议档或未填写 API Key，无法生成用例")
            return
        # 任务使用个人模型时保持其独立凭据边界，不能借用平台全局 Key。
        base_url, model, api_key = profile_connection(
            profile, allow_global_alias=profile_id == default_id and profile.visibility != "personal",
        )
        if not api_key:
            _fail(db, task_id, worker_id, "VALIDATION", "未配置 Agent 协议档或未填写 API Key，无法生成用例")
            return
        # 任务快照 profile_ids 不受协议档删除引用保护：后续 commit 与终止写入的
        # expire_all 会使 ORM 实例过期，归因与调用参数必须在首次提交前固化为普通值，
        # 避免生成期间协议档被删除后回读抛 ObjectDeletedError 丢弃已生成用例。
        generation_profile_id = str(getattr(profile, "id", "") or "")
        generation_profile_name = str(getattr(profile, "name", "") or "")
        protocol_name = getattr(profile, "protocol", None)
        anthropic_version = getattr(profile, "anthropic_version", None)
        profile_env_values = read_profile_env(generation_profile_id)
        full_url = profile_env_values.full_url
        custom_headers = getattr(profile_env_values, "custom_headers", {}) or {}
        if bound and config[GENERATION_BINDING_KEY] != generation_binding(
            generation_profile_id, protocol_name, base_url, model, full_url,
        ):
            _fail(db, task_id, worker_id, "VALIDATION", invalid_model)
            return
        reasoning_template_id = getattr(profile, "reasoning_template_id", None)
        reasoning_probe = deepcopy(getattr(profile, "reasoning_probe", None))

        db.add(TaskEvent(task_id=task.id, event="progress", message="正在按六策略生成用例"))
        db.commit()
        push_ws(task.session_id, "progress", {"percent": 20, "done": 0, "total": 1, "message": "正在生成用例"}, task_id=task.id)

        # P4-2 取消传播：发起 LLM 调用前检查任务是否已取消（避免烧 token）
        if is_cancelled(db, task.id):
            logger.info("testcase task %s cancelled before LLM call, skip", task_id)
            return

        # ─── 分批生成：按需求分节，再按条数拆成每批 ≤15 条 ───
        # 单次直出 40+ 条时，推理模型会把 max_tokens 全花在思考上、正文为空，
        # 且 16384 输出上限只够约 34 条。线上曾出现无标题需求 60 条被当成一批、
        # 280s 未返回、整单 0 条；按条数拆批后单批小、可并发，失败只损失该批。
        plan = plan_generation_batches(source_text, max_count)
        logger.info(
            "testcase task %s plan: batches=%d chars=%d targets=%s",
            task_id, len(plan), len(source_text), [item["target"] for item in plan][:12],
        )
        # 线程只接收普通值和会话工厂，不得触碰执行器主线程的 ORM 实例或会话。
        session_id = task.session_id
        budget = TaskBudget(SessionLocal, task_id, generation_profile_id or "unknown", worker_id)

        def invoke(system_prompt: str, user_prompt: str, **kwargs):
            """每次调用先检查预算，返回后立即记账，包含生成器内部的截断重试。"""
            if is_lease_lost(task_id):
                raise PreviewError("CONCURRENCY", "任务租约失效")
            budget.before_call()
            response = call_protocol(
                protocol=protocol_name,
                base_url=base_url,
                full_url=full_url,
                model=model,
                api_key=api_key,
                messages=[{"role": "user", "content": user_prompt}],
                system=system_prompt,
                anthropic_version=anthropic_version,
                custom_headers=custom_headers,
                reasoning_template_id=reasoning_template_id,
                reasoning_probe=reasoning_probe,
                **kwargs,
            )
            budget.record(response)
            return response

        budget_s = TOTAL_GENERATION_BUDGET_S
        lease_lost = False

        def should_stop() -> bool:
            """批次间检查取消、租约和美元预算；只在主线程调用，可以安全使用会话。"""
            nonlocal lease_lost
            if budget.stopped():
                return True
            if is_lease_lost(task_id):
                # 租约丢失说明任务已被其它节点接管：继续调用只会白烧 token，
                # 且结果无法落库（终止写入会拿不到任务行）。
                lease_lost = True
                return True
            return is_cancelled(db, task_id)

        def on_batch(outcome, result) -> None:
            """只发布进度，整批汇总不能再次入账。"""
            if budget.stopped():
                return
            if result.code:
                logger.warning("testcase batch %d failed: %s", result.plan_index + 1, result.code)
                return
            logger.info(
                "testcase batch %s -> %d cases%s",
                result.plan_index + 1, len(result.cases), " (salvaged)" if result.salvaged else "",
            )
            done = len(outcome.results)
            push_ws(
                session_id,
                "progress",
                {
                    "percent": 20 + int(60 * done / max(1, outcome.total)),
                    "done": len(outcome.cases),
                    "total": max_count,
                    "message": f"已收到 {len(outcome.cases)} 条候选，待整理（{done}/{outcome.total} 批）",
                },
                task_id=task_id,
            )

        try:
            outcome = run_generation_batches(
                source_text, max_count, weights, invoke,
                deadline_at=time.monotonic() + budget_s,
                batch_timeout_s=BATCH_TIMEOUT_S,
                parallelism=BATCH_PARALLELISM,
                should_stop=should_stop,
                on_batch=on_batch,
                batches=plan,
            )
        finally:
            stopped = budget.close()
        budget_limit = budget.exceeded_limit
        if budget_limit is not None:
            # 已生成的候选还没落库。超限整单停止，不把半成品当成可审核草稿。
            if not is_lease_lost(task_id) and not is_cancelled(db, task_id):
                _fail(
                    db, task_id, worker_id, "BUDGET_EXCEEDED",
                    f"累计估算费用已超过任务预算上限 {format_usd(budget_limit)} 美元，已停止生成",
                )
            return
        if outcome.stopped or stopped or is_lease_lost(task_id):
            logger.info(
                "testcase task %s stopped (%s) after %d/%d batches (collected=%d)",
                task_id, "lease lost" if lease_lost else "cancelled",
                len(outcome.results), outcome.total, len(outcome.cases),
            )
            return

        if not outcome.cases:
            code, message = describe_failure(outcome, budget_s)
            _fail(db, task_id, worker_id, code, message)
            return
        notice = partial_notice(outcome)
        if notice:
            db.add(TaskEvent(task_id=task.id, event="progress", message=notice))
            db.commit()
        cases = outcome.cases
        logger.info(
            "testcase task %s batched total=%d failed=%d skipped=%d",
            task_id, len(cases), len(outcome.failures), outcome.skipped,
        )

        # ─── 去重与配比裁剪 ───
        # 先去掉完全相同和仅措辞不同的重复，再按配比裁剪，避免灌水挤掉真正的分支。
        # 计划总数已受 MAX_COUNT 约束，配比裁剪再收敛到 max_count，不会再因
        # 「多批合计略超 80」把已经生成的用例整单判失败。
        cases, checks, dropped = prepare_generated_cases(
            cases, max_count, weights=weights, source_text=source_text,
        )
        if not cases:
            _fail(db, task_id, worker_id, "UPSTREAM", "模型输出经配比校正后无有效用例")
            return
        if notice:
            checks.append({"level": "warning", "code": "partial_generation", "message": notice})
        if any(dropped.values()):
            # 去重与裁剪都是静默行为，必须让用户知道实际保留数与丢弃原因。
            parts = []
            if dropped["dropped_duplicate"]:
                parts.append(f"同一测试分支重复去重 {dropped['dropped_duplicate']} 条")
            if dropped["dropped_wording_duplicate"]:
                parts.append(f"仅措辞不同的近似重复整理 {dropped['dropped_wording_duplicate']} 条")
            if dropped["dropped_unknown_strategy"]:
                parts.append(f"策略不匹配丢弃 {dropped['dropped_unknown_strategy']} 条")
            if dropped["dropped_over_quota"]:
                parts.append(f"超出目标总数丢弃 {dropped['dropped_over_quota']} 条")
            db.add(TaskEvent(
                task_id=task.id, event="progress",
                message="按所选策略整理：" + "；".join(parts),
            ))
            db.commit()

        # ─── 落库用例集 + 自检红字 + 任务转 awaiting_case_confirm ───
        # 模型调用期间可能收到取消；落库前重新锁定任务，不能覆盖 cancelled 终态。
        task = claim_running_task_for_terminal_write(db, task.id)
        if not task or task.claimed_by_worker_id != worker_id or is_lease_lost(task_id):
            logger.info("testcase task %s skipped persistence because it is no longer running", task_id)
            return
        # 模型调用期间账号可能被停用/删除：最终落库前再次复查，不落共享草稿；
        # 缺失用户行时不写通知，避免通知外键失败回滚任务终态。
        # 不能复用消费前的身份缓存。持有账号行锁直到草稿或失败终态提交。
        actor = db.get(User, task.created_by, populate_existing=True, with_for_update=True)
        if actor is None or actor.disabled:
            _fail(
                db,
                task_id,
                worker_id,
                "NOT_FOUND",
                "任务发起账号不可用，任务未执行",
                notify=actor is not None,
            )
            return
        expires_at = utcnow() + timedelta(hours=CONFIRM_WINDOW_H)
        case_set = CaseSet(
            task_id=task.id,
            created_by=task.created_by,
            name=f"AI 生成用例集 · 任务 {task.id[:8]}",
            status="generated",
            generated_count=len(cases),
            confirmed_count=0,
            checks=checks,
            expires_at=expires_at,
        )
        db.add(case_set)
        db.flush()
        db.add_all(_to_case_items(case_set.id, cases))

        task.status = "awaiting_case_confirm"
        task.progress = {"percent": 100, "done": len(cases), "total": len(cases), "message": AWAITING_CONFIRM_MESSAGE}
        task.result = {
            "case_set_id": case_set.id,
            "generated_count": len(cases),
            "generation_scope": {
                "source_truncated": source_truncated,
                "batches": generation_batch_summary(outcome),
            },
            # 质量看板需要按模型聚合；只记录 ID/名称/模型，使用开始生成时固化的值，
            # 不记录密钥或端点，也不在 expire_all 后回读可能已删除的协议档。
            "profile_id": generation_profile_id,
            "profile_name": generation_profile_name,
            "model_name": model or "",
        }
        db.add(
            TaskEvent(
                task_id=task.id,
                event="awaiting_case_confirm",
                message=generated_case_event_message(len(cases)),
                payload={"case_set_id": case_set.id},
            )
        )
        # N-08：生成完成通知直达用例集，避免用户只能轮询任务页。
        db.add(
            Notification(
                user_id=task.created_by,
                type="task_ready",
                title="用例已生成，等待确认",
                body=f"已生成 {len(cases)} 条用例，请在 72 小时内审核确认。",
                link=f"/cases?set_id={case_set.id}",
                dedupe_key=f"task:{task.id}:ready",
            )
        )
        notify_pending_case_confirm(db, case_set)
        db.commit()

        progress_payload = {
            "percent": 100, "done": len(cases), "total": len(cases), "message": AWAITING_CONFIRM_MESSAGE,
        }
        # 确认卡在生成前只能写「待生成后确认」。这里把已发生的裁剪和批次附在既有进度事件上。
        scope = public_generation_scope(task.result.get("generation_scope"))
        if scope:
            progress_payload["display"] = {"generation_scope": scope}
        push_ws(
            task.session_id,
            "progress",
            progress_payload,
            task_id=task.id,
        )
        push_ws(
            task.session_id,
            "thought",
            {"text": f"已生成 {len(cases)} 条用例（含自检结果），请到「用例」页确认入库或拒绝；72 小时内未确认将自动取消。"},
            task_id=task.id,
        )
        logger.info("testcase task %s awaiting confirm (case_set=%s, %d cases)", task_id, case_set.id, len(cases))
    except Exception as exc:
        db.rollback()
        logger.exception("testcase task %s execution error", task_id)
        if task is not None:
            _fail(db, task_id, worker_id, "INTERNAL", f"执行失败({type(exc).__name__})，详情见服务端日志")
    finally:
        db.close()
