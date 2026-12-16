"""grep 工具的独立子进程执行器：在工作区内执行受限正则搜索。

模型传入的正则可能在 CPython ``re`` 中发生灾难性回溯并长期持有 GIL，进程内
线程无法安全中止；因此父进程通过固定脚本、``-I -B``、最小环境变量与 stdin
JSON 参数启动本脚本，超时由父进程 ``subprocess.run(timeout=...)`` 终止。
本脚本只依赖标准库，会排除 VCS/依赖缓存与符号链接、跳过二进制和超大文件、
对超长行只匹配限长前缀，并输出 UTF-8 JSON：``{"matches": [...], "truncated": bool}``。
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys

# 与父进程保持一致的排除目录；helper 独立运行，不能导入 app 包。
_EXCLUDED_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__"}
# 仅探测文件开头 4KB 是否含 NUL 字节，与既有二进制跳过规则一致。
_BINARY_PROBE_BYTES = 4096


def _iter_workspace_files(root_real: str, workspace_real: str):
    """遍历受控目录中的普通文件，排除 VCS、依赖缓存和所有符号链接。"""
    for directory, names, files in os.walk(root_real, followlinks=False):
        # os.walk 默认不跟随链接；仍显式移除目录链接，避免未来参数调整导致越界。
        names[:] = [
            name for name in names
            if name not in _EXCLUDED_DIRS and not os.path.islink(os.path.join(directory, name))
        ]
        for name in files:
            candidate = os.path.join(directory, name)
            if os.path.islink(candidate) or not os.path.isfile(candidate):
                continue
            real = os.path.realpath(candidate)
            if real.startswith(workspace_real + os.sep) or real == workspace_real:
                yield real


def _relative(path: str, base: str) -> str:
    """返回 POSIX 风格的相对路径，避免向模型暴露宿主绝对路径。"""
    return os.path.relpath(path, base).replace(os.sep, "/")


def _is_binary(path: str) -> bool:
    """文件开头 4KB 含 NUL 字节即视为二进制并跳过。"""
    with open(path, "rb") as handle:
        return b"\x00" in handle.read(_BINARY_PROBE_BYTES)


def _search(job: dict) -> dict:
    """按父进程下发的限额执行正则搜索，返回命中行与截断标记。"""
    expression = re.compile(job["pattern"])
    root_real = job["root_real"]
    workspace_real = job["workspace_real"]
    include = job.get("include")
    max_file_bytes = int(job["max_file_bytes"])
    max_line_chars = int(job["max_line_chars"])
    max_results = int(job["max_results"])
    max_chars = int(job["max_chars"])
    matches: list[str] = []
    chars = 0
    truncated = False
    stop_search = False
    for candidate in _iter_workspace_files(root_real, workspace_real):
        relative_root = _relative(candidate, root_real)
        if include and not fnmatch.fnmatchcase(relative_root, include):
            continue
        try:
            # 先查二进制再按大小跳过，避免把压缩包/图像或超大文件读入内存。
            if _is_binary(candidate):
                continue
            if os.path.getsize(candidate) > max_file_bytes:
                truncated = True
                continue
            with open(candidate, encoding="utf-8", errors="replace") as handle:
                line_number = 0
                while True:
                    # 文本模式按字符读取，超长行先取限长前缀，再排空余部；
                    # 每个逻辑行行号只递增一次，只对限长前缀做匹配。
                    prefix = handle.readline(max_line_chars)
                    if not prefix:
                        break
                    line_number += 1
                    if not prefix.endswith("\n"):
                        tail = handle.readline(max_line_chars)
                        if tail:
                            truncated = True
                            while tail and not tail.endswith("\n"):
                                tail = handle.readline(max_line_chars)
                    if expression.search(prefix) is None:
                        continue
                    rendered = (
                        f"{_relative(candidate, workspace_real)}:{line_number}:{prefix.rstrip()}"
                    )
                    if len(matches) >= max_results or chars + len(rendered) > max_chars:
                        truncated = True
                        stop_search = True
                        break
                    matches.append(rendered)
                    chars += len(rendered)
        except OSError:
            # 单个文件在遍历期间消失、损坏或不可读，不能扩大搜索根；继续查其他文件。
            continue
        # 只有命中结果/字符上限才停止整轮搜索；跳过超大文件或截断超长行只置
        # truncated 并继续遍历其余文件，避免静默漏掉后续有效命中。
        if stop_search:
            break
    return {"matches": matches, "truncated": truncated}


def main() -> int:
    """从 stdin 读取任务 JSON，执行搜索并将结果写为 UTF-8 JSON。"""
    try:
        job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        result = _search(job)
    except Exception as exc:
        # 不输出路径或正文，仅记录异常类型并以非零退出码交给父进程归一为 INTERNAL。
        sys.stderr.write(type(exc).__name__)
        return 1
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
