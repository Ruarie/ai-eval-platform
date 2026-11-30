"""用例生成 Skill 真实执行器（M2 W8 / PRD 5.4.1）。

执行流程：
1. 读任务快照 ``case_source``（file_id 或 text）：文本类（PRD/OpenAPI/Markdown）
   经 Agent 协议档 LLM 按六策略配比生成；Excel 由 openpyxl 抽取文本行后同路生成；
2. 规模口径：目标中等 45 条，硬上限 80（PRD：简单/中/复杂 20/45/80）；
   分批计划总数受 80 约束，合并后按配比裁剪到目标条数；
3. 自检红字（P0）：无核心正向、缺约束反向 → 写入 ``case_sets.checks``；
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
from datetime import timedelta
from pathlib import Path

from shared.case_preview import (
    BATCH_PARALLELISM,
    BATCH_TIMEOUT_S,
    describe_failure,
    partial_notice,
    run_generation_batches,
)
from shared.casegen import (
    MAX_COUNT,
    MODEL_RESERVED_KEYS,
    SOURCE_MAX_CHARS,
    TARGET_COUNT,
    clip_source,
    dedupe_cases,
    plan_generation_batches,
    rebalance_with_stats,
    selfcheck,
    validate_strategy_weights,
)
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
    utcnow,
)
from .profile_env import profile_connection, read_profile_env
from .protocol import call_protocol
from .task_state import claim_running_task_for_terminal_write, is_cancelled, is_lease_lost

logger = logging.getLogger("worker.testcase")

# ─── 超时与确认窗口口径（PRD 5.4.1） ───
# 整单生成总时限（PRD：5 分钟）。到时限后不再派发新批次，已完成的批次照常落库。
# 3 路并发下 60 条（4 批）约两轮，单批 180s 上限内可以完成。
TOTAL_GENERATION_BUDGET_S = 300.0
CONFIRM_WINDOW_H = 72  # 确认窗口：72h 未确认由扫描器取消


def _fail(db: Session, task: Task, code: str, message: str) -> None:
    """任务失败收尾：落终态、写错误时间线并推送 WS error 事件。"""
    task_id = task.id
    task = claim_running_task_for_terminal_write(db, task_id)
    if not task:
        logger.info("testcase task %s skipped failure because it is no longer running", task_id)
        return
    task.status = "failed"
    task.finished_at = utcnow()
    task.result = {**(task.result or {}), "error_code": code, "error_message": message}
    db.add(TaskEvent(task_id=task.id, event="error", level="error", message=message, payload={"code": code}))
    # N-08：失败通知只带任务 ID、错误码与安全文案，不复制上游原文。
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
    """读取来源文档内容：file_id 走文件卷，text 直取；Excel 抽取文本行。

    口径镜像 api 侧 ``cases.py`` 的来源文档读取（xlsx 逐行拼接、其余 UTF-8 容错读）。
    """
    text = (case_source.get("text") or "").strip()
    if text:
        # 不在读取层截断：上层需要知道「是否发生过截断」才能提示用户拆分需求。
        return text
    file_id = case_source.get("file_id")
    if not file_id:
        raise ValueError("case_source 缺少 file_id 或 text")
    stored = db.query(StoredFile).filter(StoredFile.id == file_id).first()
    # 排队后权限可能变化，消费前必须复验；知道文件 ID 不构成读取授权。
    if not stored or stored.uploaded_by != user_id:
        raise FileNotFoundError("来源文件不存在或已删除")
    path = Path(stored.storage_path)
    if not path.exists():
        raise FileNotFoundError("来源文件已从磁盘移除")
    suffix = Path(stored.filename or "").suffix.lower()
    if suffix in {".xlsx", ".xlsm"} or stored.kind in {"xlsx", "xlsm"}:
        from openpyxl import load_workbook

        # 文件卷以 UUID 命名，传入二进制流避免 openpyxl 按存储路径误判类型。
        with path.open("rb") as stream:
            workbook = load_workbook(stream, read_only=True, data_only=True)
            try:
                lines = []
                for sheet in workbook.worksheets:
                    for row in sheet.iter_rows(values_only=True):
                        line = " ".join(str(cell) for cell in row if cell is not None)
                        if line.strip():
                            lines.append(line)
            finally:
                workbook.close()
        return "\n".join(lines)
    return path.read_bytes().decode("utf-8", errors="ignore")


def _to_case_items(case_set_id: str, cases: list[dict]) -> list[CaseItem]:
    """把模型输出的用例字典转换为待落库的 CaseItem 行（固定字段 + 透传扩展键）。"""
    fixed = {
        "strategy", "priority", "module", "submodule", "feature_point",
        "name", "precondition", "steps", "expected", "test_type",
    }
    # 与 API 保存口径一致：模型只能提供业务扩展列，不能覆盖数据库身份和状态。
    items: list[CaseItem] = []
    for index, case in enumerate(cases):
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
                pending_complete=not name.strip() or not expected.strip(),
                sort_order=index,
            )
        )
    return items


def _pick_generation_profile(db: Session, profile_id: str | None, owner_id: str | None = None):
    """选生成用例用的协议档；返回 ``(profile, 是否发生了切换)``。

    用例生成是"长结构化 JSON 输出"，effort 型思考模板（``reasoning_effort`` 只是
    建议值、思考量由模型决定）会把 max_tokens 全烧在思考上、正文为空——实测 hy4
    单模块 8K/16K 预算均输出 0 字符。因此优先选非 effort 模板的档位。

    归属边界：快照指定的个人模型必须属于任务创建者；自动换档只在平台模型中挑选，
    绝不能让一个任务借用其他成员的私有模型或凭据。
    """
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

    def risky(item: ProtocolProfile | None) -> bool:
        return bool(item) and "effort" in str(getattr(item, "reasoning_template_id", "") or "").lower()

    if preferred and not risky(preferred):
        return preferred, False
    safe = (
        db.query(ProtocolProfile)
        .filter(
            ProtocolProfile.visibility == "platform",
            ~ProtocolProfile.reasoning_template_id.ilike("%effort%"),
        )
        .order_by(ProtocolProfile.created_at)
        .first()
    )
    if safe:
        return safe, True
    return preferred, False


def run_testcase(task_id: str) -> None:
    """testcase 任务真实执行入口：生成用例集并转入 awaiting_case_confirm。"""
    db = SessionLocal()
    task: Task | None = None
    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            logger.error("testcase task %s not found, skip execution", task_id)
            return
        config = task.config or {}
        case_source = config.get("case_source") or {}
        if not case_source:
            _fail(db, task, "VALIDATION", "任务快照缺少 case_source，无法生成用例")
            return

        # ─── 读取来源文档 ───
        try:
            source_text = _read_source(db, case_source, task.created_by)
        except FileNotFoundError as exc:
            _fail(db, task, "VALIDATION", str(exc))
            return
        except ValueError as exc:
            _fail(db, task, "VALIDATION", str(exc))
            return
        except Exception as exc:
            _fail(db, task, "VALIDATION", "来源文档内容不可读，请改用文本输入")
            logger.exception("testcase task %s source read error: %s", task_id, exc)
            return
        if not source_text.strip():
            _fail(db, task, "VALIDATION", "来源文档内容为空，无法生成用例")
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
            _fail(db, task, "VALIDATION", f"用例生成参数无效：{exc}")
            return

        # ─── 解析 Agent 协议档并调用 LLM 生成（六策略配比） ───
        # 任务快照里的 profile_ids 是用户创建任务时的显式选择，优先使用它；
        # 只有快照缺省（历史任务）才回落到全局 Agent 协议档，避免报告归因与实际
        # 模型不一致。
        snapshot_ids = config.get("profile_ids")
        requested_id = (
            snapshot_ids[0]
            if isinstance(snapshot_ids, list) and snapshot_ids and isinstance(snapshot_ids[0], str)
            else None
        )
        row = db.query(Setting).filter(Setting.key == "agent_profile_id").first()
        profile_id = requested_id or (row.value if row else None)
        profile, profile_switched = _pick_generation_profile(db, profile_id, task.created_by)
        if profile_switched:
            db.add(TaskEvent(
                task_id=task.id, event="progress",
                message=(
                    f"所选协议档使用「思考强度」型模板（思考量不可控，容易把输出预算"
                    f"全用于思考导致正文为空），本次生成改用「{profile.name}」"
                ),
            ))
            db.commit()
        if not profile:
            _fail(db, task, "VALIDATION", "未配置 Agent 协议档或未填写 API Key，无法生成用例")
            return
        base_url, model, api_key = profile_connection(profile, allow_global_alias=True)
        if not api_key:
            _fail(db, task, "VALIDATION", "未配置 Agent 协议档或未填写 API Key，无法生成用例")
            return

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
        # 批次在线程池里调用模型：先把 ORM 属性读成普通值，线程内不得触碰会话。
        protocol_name = profile.protocol
        anthropic_version = profile.anthropic_version
        full_url = read_profile_env(profile.id).full_url
        session_id = task.session_id

        def invoke(system_prompt: str, user_prompt: str, **kwargs):
            return call_protocol(
                protocol=protocol_name,
                base_url=base_url,
                full_url=full_url,
                model=model,
                api_key=api_key,
                messages=[{"role": "user", "content": user_prompt}],
                system=system_prompt,
                anthropic_version=anthropic_version,
                **kwargs,
            )

        budget_s = TOTAL_GENERATION_BUDGET_S
        lease_lost = False

        def should_stop() -> bool:
            """批次间检查取消与租约；只在主线程调用，可以安全使用本任务的会话。"""
            nonlocal lease_lost
            if is_lease_lost(task_id):
                # 租约丢失说明任务已被其它节点接管：继续调用只会白烧 token，
                # 且结果无法落库（终止写入会拿不到任务行）。
                lease_lost = True
                return True
            return is_cancelled(db, task_id)

        def on_batch(outcome, result) -> None:
            if result.code:
                logger.warning("testcase batch %s failed: %s", result.title, result.code)
                return
            logger.info(
                "testcase batch %s -> %d cases%s",
                result.title, len(result.cases), " (salvaged)" if result.salvaged else "",
            )
            done = len(outcome.results)
            push_ws(
                session_id,
                "progress",
                {
                    "percent": 20 + int(60 * done / max(1, outcome.total)),
                    "done": len(outcome.cases),
                    "total": max_count,
                    "message": f"已生成 {len(outcome.cases)} 条（{done}/{outcome.total} 批）",
                },
                task_id=task_id,
            )

        outcome = run_generation_batches(
            source_text, max_count, weights, invoke,
            deadline_at=time.monotonic() + budget_s,
            batch_timeout_s=BATCH_TIMEOUT_S,
            parallelism=BATCH_PARALLELISM,
            should_stop=should_stop,
            on_batch=on_batch,
            batches=plan,
        )
        if outcome.stopped:
            logger.info(
                "testcase task %s stopped (%s) after %d/%d batches (collected=%d)",
                task_id, "lease lost" if lease_lost else "cancelled",
                len(outcome.results), outcome.total, len(outcome.cases),
            )
            return

        if not outcome.cases:
            code, message = describe_failure(outcome, budget_s)
            _fail(db, task, code, message)
            return
        notice = partial_notice(outcome)
        if notice:
            db.add(TaskEvent(task_id=task.id, event="progress", message=notice))
            db.commit()
        salvaged = sum(1 for item in outcome.results if item.salvaged)
        if salvaged:
            db.add(TaskEvent(
                task_id=task.id, event="progress",
                message=f"{salvaged} 批输出被长度上限截断，已保留其中完整的用例",
            ))
            db.commit()
        cases = outcome.cases
        logger.info(
            "testcase task %s batched total=%d failed=%d skipped=%d",
            task_id, len(cases), len(outcome.failures), outcome.skipped,
        )
        parse_stats = outcome.parse_stats()

        # ─── 去重与配比裁剪 ───
        # 先去重再裁剪：重复项属于灌水，不应按配额挤掉真正不同的用例。
        # 计划总数已受 MAX_COUNT 约束，配比裁剪再收敛到 max_count，不会再因
        # 「多批合计略超 80」把已经生成的用例整单判失败。
        cases, dropped_duplicate = dedupe_cases(cases)
        cases, dropped = rebalance_with_stats(cases, max_count, weights=weights)
        if not cases:
            _fail(db, task, "UPSTREAM", "模型输出经配比校正后无有效用例")
            return
        if (dropped_duplicate or dropped["dropped_unknown_strategy"]
                or dropped["dropped_over_quota"] or parse_stats["dropped_missing_name"]):
            # 去重与裁剪都是静默行为，必须让用户知道实际保留数与丢弃原因。
            parts = []
            if dropped_duplicate:
                parts.append(f"同名、同内容或近似功能点去重 {dropped_duplicate} 条")
            if parse_stats["dropped_missing_name"]:
                parts.append(f"缺少用例名称丢弃 {parse_stats['dropped_missing_name']} 条")
            if dropped["dropped_unknown_strategy"]:
                parts.append(f"策略不匹配丢弃 {dropped['dropped_unknown_strategy']} 条")
            if dropped["dropped_over_quota"]:
                parts.append(f"超出配额丢弃 {dropped['dropped_over_quota']} 条")
            db.add(TaskEvent(
                task_id=task.id, event="progress",
                message="按所选策略整理：" + "；".join(parts),
            ))
            db.commit()

        # ─── 落库用例集 + 自检红字 + 任务转 awaiting_case_confirm ───
        # 模型调用期间可能收到取消；落库前重新锁定任务，不能覆盖 cancelled 终态。
        task = claim_running_task_for_terminal_write(db, task.id)
        if not task:
            logger.info("testcase task %s skipped persistence because it is no longer running", task_id)
            return
        expires_at = utcnow() + timedelta(hours=CONFIRM_WINDOW_H)
        case_set = CaseSet(
            task_id=task.id,
            created_by=task.created_by,
            name=f"AI 生成用例集 · 任务 {task.id[:8]}",
            status="generated",
            generated_count=len(cases),
            confirmed_count=0,
            checks=selfcheck(cases, weights=weights, source_text=source_text),
            expires_at=expires_at,
        )
        db.add(case_set)
        db.flush()
        db.add_all(_to_case_items(case_set.id, cases))

        task.status = "awaiting_case_confirm"
        task.progress = {"percent": 100, "done": len(cases), "total": len(cases), "message": "用例已生成，等待确认入库"}
        task.result = {
            "case_set_id": case_set.id,
            "generated_count": len(cases),
            # 质量看板需要按模型聚合；只记录 ID/名称/模型，不记录密钥或端点。
            "profile_id": getattr(profile, "id", "") or "",
            "profile_name": getattr(profile, "name", "") or "",
            "model_name": model or "",
        }
        db.add(
            TaskEvent(
                task_id=task.id,
                event="awaiting_case_confirm",
                message=f"已生成 {len(cases)} 条用例，等待确认入库（72h 内有效）",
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
        db.commit()

        push_ws(
            task.session_id,
            "progress",
            {"percent": 100, "done": len(cases), "total": len(cases), "message": "用例已生成，等待确认入库"},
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
            _fail(db, task, "INTERNAL", f"执行失败({type(exc).__name__})，详情见服务端日志")
    finally:
        db.close()
