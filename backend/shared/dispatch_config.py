"""API 与 Worker 共用的调度观测和并发配置口径。"""

DEFAULT_MAX_RUNNING_TASKS = 3
WORKER_HEARTBEAT_INTERVAL_SECONDS = 10
WORKER_HEARTBEAT_TIMEOUT_SECONDS = 30


def max_running_tasks(value: object) -> int:
    """存量配置的有效值与 Worker 领取时一致。"""
    if isinstance(value, int | float) and not isinstance(value, bool) and 1 <= value < float("inf"):
        return int(value)
    return DEFAULT_MAX_RUNNING_TASKS
