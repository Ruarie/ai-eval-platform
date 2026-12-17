"""用例任务的美元预算：把实测 token 写入 UsageLedger，超限则停止任务。

单价用管理设置里已有的 ``stress.price_per_1k_tokens``，上限用 ``default_max_usd``。
不另做单价页面。用量中心仍按 token 展示，不读这张台账。
页面 AI 作业没有 tasks 行，不能写入带任务外键的台账，因此不在这里熔断。
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from threading import Lock

from shared.case_preview import PreviewError, measured_usage
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .models import Setting, Task, UsageLedger
from .task_state import lease_expired

# 与管理设置缺省一致。库里没有对应行时按这个数执行，避免设置页和执行器各算各的。
DEFAULT_MAX_USD = 5.0
DEFAULT_PRICE_PER_1K_TOKENS = 0.002


def budget_limits(db: Session) -> tuple[float, float]:
    """读取任务预算上限和每千 token 单价。非法或缺失时用缺省，不把任务直接判失败。"""
    rows = (
        db.query(Setting)
        # 长任务跨批次复用同一 Session；管理设置运行中被修改时必须回读最新值，
        # 不能返回 identity map 中缓存的旧 Setting 行。
        .populate_existing()
        .filter(Setting.key.in_(("default_max_usd", "stress")))
        .all()
    )
    values = {row.key: row.value for row in rows}
    return _positive_float(values.get("default_max_usd"), DEFAULT_MAX_USD), _price(values.get("stress"))


def record_model_usage(
    db: Session,
    task_id: str,
    profile_id: str,
    usage: dict | None,
    *,
    available: bool,
) -> tuple[float, float] | None:
    """累加一次实测 token，并按当前单价重估该任务的累计费用。

    没有上游实测用量时不写 0，避免把「没返回用量」记成免费。返回
    ``(累计美元, 当前上限)``；未记账时返回 None。
    """
    if not available:
        return None
    tokens = _token_triple(usage)
    if tokens is None:
        return None
    limit, price = budget_limits(db)
    key = profile_id or "unknown"
    rows = db.query(UsageLedger).filter(UsageLedger.task_id == task_id).all()
    row = next((item for item in rows if item.profile_id == key), None)
    prompt, completion, total = tokens
    if row is None:
        row = UsageLedger(
            task_id=task_id,
            profile_id=key,
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
            est_cost_usd=0.0,
        )
        db.add(row)
        rows.append(row)
    else:
        row.prompt_tokens += prompt
        row.completion_tokens += completion
        row.total_tokens += total
    # 单价可能在任务执行中被改掉：用当前单价重估全部已记账 token，而不是沿用旧费用。
    cumulative = 0
    for item in rows:
        item.est_cost_usd = _cost(item.total_tokens, price)
        cumulative += item.total_tokens
    db.flush()
    return _cost(cumulative, price), limit


def _cost(tokens: int, price: float) -> float:
    """先按十进制单价计算，避免浮点误差把恰好达到上限判成超限。"""
    return float(Decimal(tokens) * Decimal(str(price)) / 1000)


class TaskBudget:
    """一次任务执行共享一把短锁。模型调用并发，准入和回执串行，线程各自建会话。"""

    def __init__(self, factory: sessionmaker, task_id: str, profile_id: str, worker_id: str | None):
        """只保存会话工厂和不可变标识，不把执行器会话传给线程。"""
        self._factory = factory
        self._task_id = task_id
        self._profile_id = profile_id
        self._worker_id = worker_id
        self._lock = Lock()
        self._closed = False
        self.exceeded_limit: float | None = None

    @contextmanager
    def _transaction(self) -> Iterator[Session]:
        """预算读写失败必须中断整单，不能把数据库异常的 code 当作模型错误去抢救草稿。"""
        try:
            with self._factory.begin() as db:
                yield db
        except SQLAlchemyError as exc:
            # 只保留异常类型，避免将 SQL 及绑定值带入执行器日志。
            raise RuntimeError(f"任务预算事务失败（{type(exc).__name__}）") from None

    def _active(self, task) -> bool:
        """旧执行者不得调下一次模型，也不能将其他领取者的任务判成超限。"""
        return (task is not None and task.status == "running"
                and task.claimed_by_worker_id == self._worker_id and not lease_expired(task.claim_expires_at))

    def _check_start(self, db: Session) -> None:
        """一次读取任务归属和已记总量，接续旧任务时也按当前单价核算。"""
        total = select(func.sum(UsageLedger.total_tokens)).where(
            UsageLedger.task_id == self._task_id,
        ).scalar_subquery()
        task = db.query(
            Task.status, Task.claimed_by_worker_id, Task.claim_expires_at, total.label("tokens"),
        ).filter(Task.id == self._task_id).first()
        if not self._active(task):
            self._closed = True
        elif task.tokens:
            limit, price = budget_limits(db)
            self._check(_cost(int(task.tokens), price), limit)

    def before_call(self) -> None:
        """首调和截断重试都检查任务归属及已知累计费用，检查完即释放连接。"""
        with self._lock:
            if not self._closed:
                with self._transaction() as db:
                    self._check_start(db)
            if self.exceeded_limit is not None:
                raise PreviewError("BUDGET_EXCEEDED", "已超过任务预算上限")
            if self._closed:
                raise PreviewError("CONCURRENCY", "任务已停止或租约失效")

    def record(self, result: object) -> None:
        """每次真实返回只在此处入账。即使主循环已停止，迟到响应仍独立提交用量。"""
        usage = measured_usage(result)
        if usage is None:
            return
        with self._lock:
            with self._transaction() as db:
                # 任务行锁串行化不同执行者对同一台账的首次插入和累加，不改任务状态。
                task = db.query(Task.status, Task.claimed_by_worker_id, Task.claim_expires_at).filter(
                    Task.id == self._task_id,
                ).with_for_update().first()
                if not self._active(task):
                    self._closed = True
                if task is None:
                    return
                recorded = record_model_usage(
                    db, self._task_id, self._profile_id, usage, available=True,
                )
            if not self._closed and recorded is not None:
                self._check(*recorded)

    def _check(self, cost: float, limit: float) -> None:
        """超限只停止后续调用，不丢弃在途调用的回执。"""
        if budget_exceeded(cost, limit):
            self.exceeded_limit = limit
            self._closed = True

    def stopped(self) -> bool:
        """供生成主循环在派发新批次前检查。"""
        with self._lock:
            return self._closed

    def close(self) -> bool:
        """冻结执行结果并返回是否已叫停，禁止在途线程继续发起截断重试。"""
        with self._lock:
            stopped = self._closed
            self._closed = True
            return stopped


def budget_exceeded(cost: float, limit: float) -> bool:
    """累计费用大于上限才熔断。刚好等于上限仍允许完成本批。"""
    return cost > limit


def format_usd(value: float) -> str:
    """给失败文案用的美元数字，去掉无意义的尾随 0。"""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _price(stress: object) -> float:
    """从已有 stress 设置取出单价。压测页面本身已停用，这个字段仍是费用口径。"""
    if not isinstance(stress, dict):
        return DEFAULT_PRICE_PER_1K_TOKENS
    return _positive_float(stress.get("price_per_1k_tokens"), DEFAULT_PRICE_PER_1K_TOKENS)


def _positive_float(value: object, default: float) -> float:
    """拒绝布尔、非数字、NaN 和非正数。"""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return default
    number = float(value)
    if number <= 0 or not math.isfinite(number):
        return default
    return number


def _token_triple(usage: dict | None) -> tuple[int, int, int] | None:
    """只接受三个非负整数。total 小于分项之和时用分项，避免漏记。"""
    if not isinstance(usage, dict):
        return None
    numbers: list[int] = []
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        number = usage.get(key)
        if type(number) is not int or number < 0:
            return None
        numbers.append(number)
    prompt, completion, total = numbers
    if total < prompt + completion:
        total = prompt + completion
    return prompt, completion, total
