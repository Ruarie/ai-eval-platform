"""Worker 部署准入锁：与 API 共用 /data/.agent-deploy.lock。

部署脚本在开始更新容器前取得排他锁；Worker 每次领取新任务前尝试共享非阻塞锁，
部署期间跳过领取并等待当前任务自然结束，避免“检查空闲后又领取新任务”的竞态。
Windows 本地开发不使用该锁（与 API 部署守卫一致）。
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger("worker.deploy_guard")


@contextmanager
def claim_admission(data_dir: str) -> Iterator[bool]:
    """部署排空期间产出 False；正常时产出 True，退出时释放共享锁。"""
    if os.name == "nt":
        yield True
        return
    import fcntl

    path = Path(data_dir) / ".agent-deploy.lock"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("a")
    except OSError:
        # /data 未挂载或不可写（如单元测试环境）时锁文件不可用；部署锁只是
        # 部署与领取的协调机制，不能因此让 Worker 永久不领任务，记录告警后放行。
        logger.warning("部署准入锁不可用，跳过本次领取锁检查 data_dir=%s", data_dir)
        yield True
        return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            # 部署持有排他锁：本轮不领新任务。
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
