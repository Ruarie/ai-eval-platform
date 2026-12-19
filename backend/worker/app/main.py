"""Worker 主循环：轮询 PG 任务队列并执行用例生成相关任务。

- ``testcase`` 任务：见 testcase.py；
- 页面用例 AI 任务（生成 / 对比 / 评审）：见 case_ai.py；
- 数据集受控导入：见 dataset_import.py。

基准评测、RAG 评测与压测自 2026-09-28 停用，执行器已移除；遗留的未结束任务
由退役扫描统一取消，历史报告与数据只读保留在 API 侧。

主循环同时承担 72h 用例确认超时扫描（PRD 3.3 / 5.4.1）：generated 状态的
用例集过期后联动 awaiting_case_confirm 任务与用例集双双置 cancelled。
"""

import logging
import os
import signal
import time
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

from shared.case_review_terminal import close_pending_reviews, confirmation_expired
from shared.dispatch_config import DEFAULT_MAX_RUNNING_TASKS as DEFAULT_MAX_RUNNING_TASKS
from shared.dispatch_config import max_running_tasks
from shared.error_log import log_exception_safely
from sqlalchemy import text

from .case_ai import claim_next_case_ai_job, recover_expired_case_ai_jobs, run_case_ai_job
from .dataset_import import (
    claim_next_dataset_import,
    recover_expired_dataset_import_leases,
    run_dataset_import,
)
from .db import SessionLocal
from .deploy_guard import claim_admission
from .dispatch_presence import Presence
from .events import push_ws
from .health import POLL_PROOF
from .models import CaseAiJob, CaseSet, Setting, Task, TaskEvent
from .task_state import (
    TASK_LEASE_SECONDS,
    cancel_non_testcase_tasks,
    claim_running_task_for_terminal_write,
    recover_expired_task_leases,
    task_lease_heartbeat,
)
from .testcase import run_testcase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("worker")

TERMINAL = {"succeeded", "failed", "cancelled"}

# 72h 超时扫描节流间隔（秒）：主循环 1s 一轮，扫描器每 60s 实际执行一次
EXPIRE_SCAN_INTERVAL_S = 60.0
# 租约回收扫描间隔：租约 120s，5s 粒度足够，避免每秒扫两张表。
RECLAIM_SCAN_INTERVAL_S = 5.0
# 非 testcase 任务退役扫描间隔：只在启动/低频执行，防止旧任务被反复领取。
RETIRE_SCAN_INTERVAL_S = 30.0
# 数据库连续失败时指数退避上限（秒），避免故障期间日志与连接风暴。
MAX_BACKOFF_S = 30.0
# PostgreSQL 事务级咨询锁。计数和领取必须在这把锁里做完再提交，
# 否则两个 Worker 会同时看到「还没满」并各领一条。
CLAIM_CAPACITY_LOCK_KEY = 812031

# 空闲退避：连续没有领到工作时，轮询间隔从 1s 逐步拉长到上限，领到任何工作立即回到 1s。
# 空闲的每一轮都要做节点状态、调度设置、三条队列领取与运行数统计共约 7 次查询，
# 固定 1s 轮询一天就是几十万次无用查询。上限 5s 意味着新任务最多晚 5s 被领取，
# 相对用例生成分钟级的耗时可以忽略。
IDLE_POLL_MIN_S = 1.0
IDLE_POLL_MAX_S = 5.0
IDLE_POLL_GROWTH = 1.5

# 优雅停机信号：SIGTERM/SIGINT 只置位事件，主循环在任务边界退出，不中断当前执行。
STOP_EVENT = Event()


def request_stop(_signum: int | None = None, _frame: object | None = None) -> None:
    """记录停止意图；当前任务完成后由主循环退出并交由 Docker 重建。"""
    STOP_EVENT.set()


def install_signal_handlers() -> None:
    """安装 SIGTERM/SIGINT 处理器；仅在进程主线程入口调用。"""
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)


def wait_for_next_round(seconds: float) -> bool:
    """等待下一轮轮询；返回 True 表示期间收到停止信号，可立即退出。"""
    return STOP_EVENT.wait(seconds)


def next_idle_interval(current: float, worked: bool) -> float:
    """计算下一轮空闲等待：有工作回到下限，否则按倍率增长并封顶。"""
    if worked:
        return IDLE_POLL_MIN_S
    return min(IDLE_POLL_MAX_S, max(IDLE_POLL_MIN_S, current) * IDLE_POLL_GROWTH)


def _dispatch_settings(db) -> tuple[bool, int]:
    """一次读回调度暂停标记与并发闸门；两条 Setting 合并为单次查询。"""
    rows = (
        db.query(Setting)
        .filter(Setting.key.in_(("dispatch", "max_running_tasks")))
        .all()
    )
    values = {row.key: row.value for row in rows}
    dispatch = values.get("dispatch")
    paused = isinstance(dispatch, dict) and dispatch.get("paused") is True
    return paused, max_running_tasks(values.get("max_running_tasks"))


def _dispatch_paused(db) -> bool:
    """调度中心暂停后不再领取新任务；缺省或脏数据都按未暂停。"""
    return _dispatch_settings(db)[0]


def _max_running_tasks(db) -> int:
    """读取 settings.max_running_tasks 并发闸门；缺失或非法时回退默认 3。"""
    return _dispatch_settings(db)[1]


def lock_claim_capacity(db) -> None:
    """占住领取容量锁，直到当前事务提交或回滚。

    PostgreSQL 用事务级咨询锁，两个进程不能同时数运行中的作业。
    SQLite 不提供跨连接的等价行锁，这里不发 FOR UPDATE（SQLite 会语法错误）。
    单 Worker 仍按「先计数、再领取」执行，多 Worker 的互斥由这把锁保证。
    """
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": CLAIM_CAPACITY_LOCK_KEY},
        )


def running_workload_count(db) -> int:
    """运行中的任务与页面 AI 作业。数据集导入不占这个名额，与原先的领取顺序一致。"""
    running = db.query(Task).filter(Task.status == "running").count()
    running += db.query(CaseAiJob).filter(CaseAiJob.status == "running").count()
    return running


def claim_bounded_work(db, worker_id: str, *, prefer_task: bool = False) -> tuple[str | None, str | None]:
    """在容量锁内计数，并最多领取一条页面 AI 作业或一条 testcase。

    返回 ``(task_id, case_ai_job_id)``。达到 ``max_running_tasks`` 时两条都是 None，
    排队记录保持 queued。调用方轮换页面 AI 和批量用例任务的优先级。
    锁一直持有到本次领取提交，
    另一个 Worker 要等运行数已经包含这一条之后才能再数。
    """
    lock_claim_capacity(db)
    paused, limit = _dispatch_settings(db)
    if paused or running_workload_count(db) >= limit:
        return None, None
    if not prefer_task:
        case_ai_job_id = claim_next_case_ai_job(db)
        if case_ai_job_id:
            return None, case_ai_job_id
    task = (
        db.query(Task)
        .filter(Task.status == "queued", Task.kind == "testcase")
        .order_by(Task.created_at.asc(), Task.id.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if not task:
        return None, claim_next_case_ai_job(db) if prefer_task else None
    task.status = "running"
    task.started_at = datetime.now(UTC)
    task.claimed_by_worker_id = worker_id
    task.claim_expires_at = task.started_at + timedelta(seconds=TASK_LEASE_SECONDS)
    task.attempt = (task.attempt or 0) + 1
    db.commit()
    return task.id, None


class ClaimRotation:
    """每个进程跟随上次成功领取轮换，空队列或满额时仍能服务其他队列。"""

    def __init__(self) -> None:
        self.prefer_import = True
        self.prefer_task = False

    def claim(self, db, worker_id: str) -> tuple[str | None, str | None, tuple[str, str] | None]:
        """三条队列都有积压时，导入与受限队列轮转，后者内部再交替。"""
        if self.prefer_import:
            import_claim = claim_next_dataset_import(db)
            if import_claim:
                self.prefer_import = False
                return None, None, import_claim
        task_id, job_id = claim_bounded_work(db, worker_id, prefer_task=self.prefer_task)
        if task_id or job_id:
            self.prefer_import = True
            self.prefer_task = bool(job_id)
            return task_id, job_id, None
        if not self.prefer_import:
            # 这一轮没有受限名额或可领行，先让出事务锁再查独立导入队列。
            db.rollback()
            return None, None, claim_next_dataset_import(db)
        return None, None, None


def _run_task(task_id: str) -> None:
    """按任务类型分发执行。

    入参为任务 ID 而非 ORM 对象：主循环 Session 与执行器 Session 相互独立，
    直接传递跨 Session 的 ORM 实例会导致 refresh 抛 InvalidRequestError、
    状态赋值不进脏检查（任务永久卡 running）。
    """
    db = SessionLocal()
    task: Task | None = None
    try:
        # 在本函数自己的 Session 内重新加载任务，确保后续读写均被脏检查追踪
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            logger.error("task %s not found, skip execution", task_id)
            return

        db.add(TaskEvent(task_id=task.id, event="start", payload={"kind": task.kind}))
        db.commit()
        logger.info("开始执行 task=%s kind=%s", task.id, task.kind)
        print(f"[worker] start task={task.id} kind={task.kind}", flush=True)

        if task.kind == "testcase":
            # 六策略 LLM 生成 + 自检红字 + awaiting_case_confirm；
            # 执行器自管数据库会话与任务状态流转
            db.close()
            logger.info("task %s (testcase) dispatch to real executor", task_id)
            run_testcase(task_id)
            return

        # 主循环只领取 testcase；走到这里说明是停用类型的遗留数据，按未知类型失败收尾。
        logger.error("task %s unknown kind=%s", task_id, task.kind)
        task = claim_running_task_for_terminal_write(db, task_id)
        if not task:
            return
        task.status = "failed"
        task.finished_at = datetime.now(UTC)
        db.add(
            TaskEvent(
                task_id=task.id,
                event="error",
                payload={"message": "未知任务类型"},
            )
        )
        db.commit()
        push_ws(
            task.session_id,
            "error",
            {"code": "VALIDATION", "message": "未知任务类型"},
            task_id=task.id,
        )
    except Exception as exc:
        # rollback 会令 ORM 属性过期；先取标量，避免数据库仍不可用时再次触发刷新异常。
        try:
            failed_session_id = task.session_id if task is not None else None
        except Exception:
            failed_session_id = None
        db.rollback()
        # 详细堆栈只进服务端日志;给浏览器/事件流的失败原因仅透出异常类名辅助定位
        # 数据库异常只记类型与 SQLSTATE，避免 SQL 绑定参数中的业务正文进入日志。
        log_exception_safely(logger, logging.ERROR, "task %s execution error", task_id, exc=exc)
        print(f"[worker] failed task={task_id}", flush=True)
        # 失败状态落库单独保护：即使落库再失败也不阻断 error 事件推送
        try:
            if task is not None:
                task = claim_running_task_for_terminal_write(db, task.id)
                if not task:
                    logger.info("task %s skipped exception failure because it is no longer running", task_id)
                    return
                task.status = "failed"
                task.finished_at = datetime.now(UTC)
            db.add(
                TaskEvent(
                    task_id=task_id,
                    event="error",
                    payload={"message": f"执行失败({type(exc).__name__})"},
                )
            )
            db.commit()
        except Exception as persist_exc:
            db.rollback()
            log_exception_safely(
                logger,
                logging.ERROR,
                "task %s failed-status persist error",
                task_id,
                exc=persist_exc,
            )
        push_ws(
            failed_session_id,
            "error",
            {"code": "INTERNAL", "message": f"执行失败({type(exc).__name__})"},
            task_id=task_id,
        )
    finally:
        db.close()


def _expire_stale_case_confirmations(db) -> int:
    """72h 用例确认超时扫描（PRD 3.3 / 5.4.1）。

    generated 状态且 ``expires_at`` 已过期的用例集 → cancelled；关联任务仍在
    ``awaiting_case_confirm`` 时同步取消并推送 WS 事件。任务已被单独取消的
    悬挂用例集也一并清理（扫描器只改 case set / task 状态，不动其它域）。
    返回本次取消的用例集数量，供日志与测试观测。
    """
    now = datetime.now(UTC)
    stale = (
        db.query(CaseSet)
        .filter(
            CaseSet.status == "generated",
            CaseSet.expires_at.isnot(None),
            CaseSet.expires_at <= now,
        )
        .with_for_update(skip_locked=True)
        .populate_existing()
        .all()
    )
    if not stale:
        return 0
    expired_count = 0
    notifications: list[tuple[str, str | None, str]] = []
    for case_set in stale:
        # 与 API 确认/废弃共享 CaseSet → Task 锁序，锁内复核截止时间及状态。
        if case_set.status != "generated" or not confirmation_expired(case_set.expires_at, now):
            continue
        task = None
        if case_set.task_id:
            task = (
                db.query(Task)
                .filter(Task.id == case_set.task_id, Task.status == "awaiting_case_confirm")
                .with_for_update()
                .populate_existing()
                .first()
            )
        close_pending_reviews(db, case_set, actor_id=None, reason="用例确认已超时，评审请求关闭")
        case_set.status = "cancelled"
        expired_count += 1
        if task and task.status == "awaiting_case_confirm":
            task.status = "cancelled"
            task.finished_at = now
            task.progress = {**(task.progress or {}), "message": "用例确认超时，任务已自动取消"}
            db.add(
                TaskEvent(
                    task_id=task.id,
                    event="cancelled",
                    message="用例确认超过 72h，任务自动取消",
                    payload={"case_set_id": case_set.id},
                )
            )
            notifications.append((task.id, task.session_id, task.kind))
    db.commit()
    # 只通知本次确实取消的任务，避免把已经成功的任务广播为超时。
    for task_id, session_id, kind in notifications:
        if session_id:
            push_ws(
                session_id,
                "task_cancelled",
                {"status": "cancelled", "kind": kind, "message": "用例确认超时，任务已自动取消"},
                task_id=task_id,
            )
    logger.info("expired %d stale case set(s)", expired_count)
    return expired_count


def loop() -> None:
    """轮询用例任务、页面 AI 任务与数据集导入三条队列，各自受并发闸门和租约约束。"""
    last_expire_scan = 0.0
    last_reclaim_scan = 0.0
    last_retire_scan = 0.0
    # 连续失败次数：数据库不可用时指数退避，恢复后自动清零。
    error_streak = 0
    # 任务租约使用进程内随机 ID，避免新进程续上已退出进程的租约。
    # 调度星图使用稳定节点 ID，见 dispatch_presence。
    worker_id = uuid4().hex
    presence = Presence()
    POLL_PROOF.unlink(missing_ok=True)
    presence.start()
    rotation = ClaimRotation()
    idle_interval = IDLE_POLL_MIN_S
    data_dir = os.environ.get("DATA_DIR", "/data")
    while not STOP_EVENT.is_set():
        db = SessionLocal()
        task_id: str | None = None
        case_ai_job_id: str | None = None
        import_claim: tuple[str, str] | None = None
        backoff_s = 0.0
        try:
            now = time.monotonic()
            # 退役扫描与租约回收不需要每秒执行：按各自间隔节流，空闲时几乎零查询。
            if now - last_retire_scan >= RETIRE_SCAN_INTERVAL_S:
                cancel_non_testcase_tasks(db)
                last_retire_scan = now
            if now - last_reclaim_scan >= RECLAIM_SCAN_INTERVAL_S:
                recover_expired_case_ai_jobs(db)
                recover_expired_task_leases(db)
                # 导入租约独立于 Task：回收异常退出的领取。
                recover_expired_dataset_import_leases(db)
                last_reclaim_scan = now
            # 管理员请求重启：只在本轮还没领到任务时退出，正在执行的任务先跑完。
            if presence.take_idle_restart():
                logger.info("管理员请求重启节点，空闲退出以便容器重新拉起")
                print("[worker] restart requested, exiting", flush=True)
                presence.stop()
                raise SystemExit(0)
            # 排空、离线或调度暂停时不领新任务；已经在执行的任务由租约心跳继续。
            # 部署脚本持有 .agent-deploy.lock 排他锁时，共享锁失败同样跳过领取。
            paused = _dispatch_settings(db)[0]
            claimable = presence.allows_claim() and not paused and not STOP_EVENT.is_set()
            if claimable:
                with claim_admission(data_dir) as allowed:
                    if allowed and not STOP_EVENT.is_set():
                        task_id, case_ai_job_id, import_claim = rotation.claim(db, worker_id)
            # 已完成一次实际数据库轮询；暂停或排空是有效轮次，无需制造生产任务。
            POLL_PROOF.touch()
            error_streak = 0
        except Exception as exc:
            error_streak += 1
            backoff_s = min(MAX_BACKOFF_S, float(2 ** min(error_streak - 1, 5)))
            log_exception_safely(
                logger,
                logging.ERROR,
                "worker loop error (连续 %d 次，退避 %.0fs)",
                error_streak,
                backoff_s,
                exc=exc,
            )
        finally:
            db.close()
        # 执行器自建 Session；主循环绝不将 ORM 实体跨 Session 传递。
        if import_claim:
            import_id, lease_token = import_claim
            logger.info("开始执行 dataset import=%s", import_id)
            print(f"[worker] dataset-import start import={import_id}", flush=True)
            presence.set_activity(busy=True, task_id=None)
            try:
                run_dataset_import(import_id, lease_token)
            except Exception as exc:
                # 数据库故障等异常不得带崩主循环；租约到期后由回收逻辑兜底。
                log_exception_safely(
                    logger, logging.ERROR, "dataset import %s crashed", import_id, exc=exc
                )
            finally:
                presence.set_activity(busy=False, task_id=None)
        elif case_ai_job_id:
            # 页面 AI 作业不是 tasks 行，不能写入 dispatch_workers.current_task_id
            # （该列有指向 tasks.id 的外键）；写作业 ID 会让 PostgreSQL 心跳提交
            # 失败并把健康节点显示为离线。活动状态只保留 busy。
            presence.set_activity(busy=True, task_id=None)
            try:
                run_case_ai_job(case_ai_job_id)
            except Exception as exc:
                log_exception_safely(
                    logger, logging.ERROR, "case ai job %s crashed outside executor",
                    case_ai_job_id, exc=exc,
                )
            finally:
                presence.set_activity(busy=False, task_id=None)
        elif task_id:
            presence.set_activity(busy=True, task_id=task_id)
            try:
                with task_lease_heartbeat(task_id, worker_id) as active:
                    if active:
                        _run_task(task_id)
            except Exception as exc:
                log_exception_safely(
                    logger, logging.ERROR, "task %s crashed outside executor", task_id, exc=exc
                )
            finally:
                presence.set_activity(busy=False, task_id=None)
        if STOP_EVENT.is_set():
            logger.info("收到停止信号，当前任务结束后退出")
            print("[worker] stop requested, exiting after current work", flush=True)
            break
        # 72h 超时扫描：节流执行，避免每秒全表扫（表量级小，代价可忽略）
        if not backoff_s and time.monotonic() - last_expire_scan >= EXPIRE_SCAN_INTERVAL_S:
            last_expire_scan = time.monotonic()
            scan_db = SessionLocal()
            try:
                _expire_stale_case_confirmations(scan_db)
            except Exception as exc:
                scan_db.rollback()
                log_exception_safely(
                    logger, logging.ERROR, "case confirmation expire scan error", exc=exc
                )
            finally:
                scan_db.close()
        # 数据库连续失败时退避，避免故障期间每秒重连与刷日志；空闲时逐步拉长轮询间隔。
        idle_interval = next_idle_interval(
            idle_interval, worked=bool(import_claim or case_ai_job_id or task_id),
        )
        # 使用 Event.wait 替代 sleep：SIGTERM 置位后可立即唤醒并退出，而不是等满轮询间隔。
        wait_for_next_round(backoff_s or idle_interval)
    presence.stop()
    logger.info("worker stopped")


if __name__ == "__main__":
    install_signal_handlers()
    logger.info("worker started")
    print("[worker] started", flush=True)
    loop()
