"""Worker 容器就绪检查：主循环成功轮询与当前节点的真实心跳。"""

import time
from datetime import UTC, datetime
from pathlib import Path
from tempfile import gettempdir

from shared.dispatch_config import WORKER_HEARTBEAT_TIMEOUT_SECONDS

from .db import SessionLocal
from .dispatch_presence import node_id
from .models import DispatchWorker

# 此文件不挂载持久卷；主循环启动时清除同一容器上个进程的记录。
POLL_PROOF = Path(gettempdir()) / "ai-eval-worker-polled"


def is_ready() -> bool:
    """空闲须有近期成功轮询；执行期间以持续写入的真实心跳作为存活证据。"""
    try:
        poll_time = POLL_PROOF.stat().st_mtime
        with SessionLocal() as db:
            row = db.get(DispatchWorker, node_id())
            if row is None or row.last_heartbeat_at is None:
                return False
            seen = row.last_heartbeat_at
            age = (datetime.now(UTC) - seen.replace(tzinfo=seen.tzinfo or UTC)).total_seconds()
            idle_age = time.time() - poll_time
            return 0 <= age <= WORKER_HEARTBEAT_TIMEOUT_SECONDS and (
                row.load_percent > 0 or 0 <= idle_age <= WORKER_HEARTBEAT_TIMEOUT_SECONDS
            )
    except Exception:
        # 探针不输出数据库 DSN、任务内容或原始异常。
        return False


if __name__ == "__main__":
    raise SystemExit(0 if is_ready() else 1)
