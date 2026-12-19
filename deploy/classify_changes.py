#!/usr/bin/env python3
"""按改动文件判断该跑哪些 CI 作业（PR 阶段用）。

GitHub Actions 的 `paths` 只能挂在 workflow 级别，粒度太粗：一个 PR 改了前端，
workflow 会启动，但 backend（96s）、frontend（410s）该不该跑，得按实际改动决定。

用法：
    git diff --name-only -z --no-renames BASE HEAD | python3 deploy/classify_changes.py >> "$GITHUB_OUTPUT"

输出六行 `key=true|false`：backend / frontend / deploy / migrations / worker / runner。
`.github/**` 与守卫脚本自身视为「全量」——改 CI 配置时应该把所有作业都验一遍。
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import PurePosixPath

# 改了这些路径就当成「配置面」，全部作业打开。
CONFIG_PATTERNS = (
    ".github/",
    "deploy/classify_changes.py",
    "tools/check_migration_heads.py",
)

# 部署/网关契约测试直接读取的输入文件：修改它们必须触发 deploy-scripts，
# 否则只改 Nginx 上传上限、静态 404 规则或机器人白名单时 PR 阶段不会跑对应契约。
# 这些路径同时保留原有区域判定（如 datasets.py 仍跑 backend），不额外连跑 lightrag/media-mcp。
DEPLOY_CONTRACT_INPUTS = frozenset(
    {
        "frontend/nginx.conf",
        "frontend/public/robots.txt",
        "backend/api/app/routers/datasets.py",
        "backend/api/app/agent/deploy_guard.py",
        # 部署/编排契约测试直接读取这些配置/测试依赖，改动必须触发 deploy-scripts。
        ".env.example",
        "backend/media_mcp/requirements-dev.txt",
    }
)


def classify(paths: Iterable[str]) -> dict[str, bool]:
    """返回每个作业是否需要运行。"""
    files = [p.strip().replace("\\", "/") for p in paths if p.strip()]
    result = {
        "backend": False, "frontend": False, "deploy": False, "migrations": False,
        "worker": False, "runner": False,
    }

    for path in files:
        if path.startswith(CONFIG_PATTERNS):
            return dict.fromkeys(result, True)
        if path.startswith("backend/api/migrations/"):
            result["migrations"] = True
            result["backend"] = True
        elif path.startswith("backend/worker/"):
            result["worker"] = True
            # API 的主链路回归也会调用真实评审执行器，单改执行器时同样要验证入库门禁。
            if path == "backend/worker/app/case_ai.py":
                result["backend"] = True
        elif path.startswith("backend/runner/"):
            result["runner"] = True
        elif path.startswith("backend/shared/"):
            # shared 同时被 API、Worker、Runner 导入（测试也会加载），保守联动三套作业。
            result["backend"] = True
            result["worker"] = True
            result["runner"] = True
        elif path.startswith("backend/"):
            result["backend"] = True
        elif path.startswith("frontend/"):
            result["frontend"] = True
        # Dockerfile/.dockerignore 判断独立于区域分支：frontend/Dockerfile 等
        # 仍需触发 deploy-scripts 契约检查，同时保留对应区域测试。
        name = PurePosixPath(path).name
        if (
            path.startswith("deploy/")
            or path.startswith("docker-compose")
            or name.startswith("Dockerfile")
            or name.endswith("Dockerfile")
            or name == ".dockerignore"
            or path in DEPLOY_CONTRACT_INPUTS
        ):
            result["deploy"] = True
    return result


def main() -> int:
    """接受 Git 的 NUL 分隔原始路径，同时兼容按行传入的手工检查。"""
    data = sys.stdin.buffer.read().decode("utf-8", errors="surrogateescape")
    paths = data.split("\0") if "\0" in data else data.splitlines()
    for key, value in classify(paths).items():
        print(f"{key}={'true' if value else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
