"""部署排空后回收空闲 Runner 执行收据的容器内 CLI。

由 ``deploy/drain-agents.sh`` 在 API/Worker 排空且持部署锁后通过
``docker compose exec -T runner python -m runner.recycle`` 调用。
Runner 仅监听容器内 8001，不发布到宿主机；令牌来自 Runner 环境变量。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    """调用内部回收端点；0=已轮换，3=仍有运行中执行，2=配置或连接错误。"""
    token = os.environ.get("RUNNER_INTERNAL_TOKEN", "").strip()
    if not token:
        print("RUNNER_INTERNAL_TOKEN 未配置", file=sys.stderr)
        return 2
    port = os.environ.get("RUNNER_PORT", "8001")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/executions/recycle",
        data=b"{}",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        print(detail or f"HTTP {exc.code}", file=sys.stderr)
        return 3 if exc.code == 409 else 2
    except Exception as exc:  # noqa: BLE001 —— CLI 只输出异常类型，不泄露连接细节
        print(f"Runner 回收请求失败: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps({
        "recycled": payload.get("recycled") is True,
        "runner_instance_id": payload.get("runner_instance_id"),
        "execution_records": payload.get("execution_records"),
        "execution_capacity": payload.get("execution_capacity"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
