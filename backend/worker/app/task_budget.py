"""用例任务的美元预算：把实测 token 写入 UsageLedger，超限则停止任务。

单价用管理设置里已有的 ``stress.price_per_1k_tokens``，上限用 ``default_max_usd``。
不另做单价页面。用量中心仍按 token 展示，不读这张台账。
页面 AI 作业没有 tasks 行，不能写入带任务外键的台账，因此不在这里熔断。
"""

from __future__ import annotations

import math

from sqlalchemy.orm import Session

from .models import Setting, UsageLedger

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
    """累加一批实测 token，并按当前单价重估该任务的累计费用。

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
    row = (
        db.query(UsageLedger)
        .filter(UsageLedger.task_id == task_id, UsageLedger.profile_id == key)
        .first()
    )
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
    else:
        row.prompt_tokens += prompt
        row.completion_tokens += completion
        row.total_tokens += total
    db.flush()
    # 单价可能在任务执行中被改掉：用当前单价重估全部已记账 token，而不是沿用旧费用。
    cost = 0.0
    for item in db.query(UsageLedger).filter(UsageLedger.task_id == task_id).all():
        item.est_cost_usd = float(item.total_tokens) / 1000.0 * price
        cost += item.est_cost_usd
    db.flush()
    return cost, limit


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
