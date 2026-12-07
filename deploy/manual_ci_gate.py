"""手动部署校验成功主干 CI，以及其后每次提交是否仅改离线工具或说明文档。"""

from __future__ import annotations

import json
from pathlib import PurePosixPath
import re
import subprocess
import sys


def allowed(path: str) -> bool:
    """保持与 CI 的忽略范围一致；运行时提示词和应用工作流不忽略。"""
    return (path.startswith("tools/agent-eval/") or path == ".github/workflows/agent-eval.yml"
            or path.startswith("docs/") or ("/" not in path and path.endswith(".md"))
            or PurePosixPath(path).name == "README.md")


def find_baseline(target: str, repository: str, runs: list[dict]) -> str | None:
    """只认可同仓库 main push 成功结果；沿主干逐个提交检查，不能跨过未验证改动。"""
    if not re.fullmatch(r"[0-9a-f]{40}", target):
        return None
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if target != head:
        return None
    accepted = set()
    for run in runs:
        if not isinstance(run, dict):
            continue
        source = run.get("head_repository")
        sha = run.get("head_sha")
        if (run.get("event") == "push" and run.get("head_branch") == "main"
                and run.get("conclusion") == "success" and isinstance(source, dict)
                and source.get("full_name") == repository and isinstance(sha, str)
                and re.fullmatch(r"[0-9a-f]{40}", sha)):
            accepted.add(sha)
    lineage = subprocess.check_output(["git", "rev-list", "--first-parent", target], text=True).splitlines()
    for index, commit in enumerate(lineage):
        if commit in accepted:
            return commit
        if index + 1 == len(lineage):
            break
        paths = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z",
                                         lineage[index + 1], commit]).decode("utf-8").split("\0")
        if any(path and not allowed(path) for path in paths):
            return None
    return None


def main() -> int:
    """从工作流标准输入读取结果；验证失败不返回基准。"""
    if len(sys.argv) != 3:
        return 1
    try:
        runs = json.load(sys.stdin)
        baseline = find_baseline(sys.argv[1], sys.argv[2], runs) if isinstance(runs, list) else None
    except (OSError, ValueError, subprocess.CalledProcessError):
        return 1
    if not baseline:
        return 1
    print(baseline)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
