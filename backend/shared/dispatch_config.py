"""API 与 Worker 共用的调度观测和并发配置口径。"""

DEFAULT_MAX_RUNNING_TASKS = 3
# 与管理设置 max_inflight_model_calls 的缺省一致；设置缺失时同步模型调用用这个数。
DEFAULT_MAX_INFLIGHT_MODEL_CALLS = 8
WORKER_HEARTBEAT_INTERVAL_SECONDS = 10
WORKER_HEARTBEAT_TIMEOUT_SECONDS = 30


def max_running_tasks(value: object) -> int:
    """存量配置的有效值与 Worker 领取时一致。"""
    if isinstance(value, int | float) and not isinstance(value, bool) and 1 <= value < float("inf"):
        return int(value)
    return DEFAULT_MAX_RUNNING_TASKS


def max_inflight_model_calls(value: object, fallback: int | None = None) -> int:
    """同步模型调用并发。正整数用设置值，否则用 fallback，fallback 非法时用 8。"""
    default = _positive_int(fallback, DEFAULT_MAX_INFLIGHT_MODEL_CALLS)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return default
    if isinstance(value, float) and not value.is_integer():
        return default
    number = int(value)
    if number < 1:
        return default
    return number


def _positive_int(value: object, default: int) -> int:
    """只接受大于 0 的整数；布尔值不是并发上限。"""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return default
    return value
