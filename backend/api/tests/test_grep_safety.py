"""grep 工具子进程隔离、文件/行限额、超时与异常输出的安全回归。"""

import asyncio
import json
import os
import sys
import time
from types import SimpleNamespace

import pytest

import app.harness.execution.dispatch as dispatch
from app.errors import AppError, ErrorCode
from app.harness.execution.scheduler import ToolScheduler
from tests.test_loop_tools import bridge_for, call, results, run, settings


def _write(path, text: str) -> None:
    """创建父目录并写入 UTF-8 文本，供各限额用例复用。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_worker(tmp_path, body: str) -> str:
    """写出伪装 grep 子进程脚本并返回绝对路径，用于异常输出映射测试。"""
    script = tmp_path / "fake_worker.py"
    script.write_text(body, encoding="utf-8")
    return str(script)


def test_grep_keeps_include_binary_and_boundary_behavior(tmp_path) -> None:
    """既有行为不变：include 过滤、二进制跳过、越界与非法正则拒绝。"""
    _write(tmp_path / "src" / "main.py", "needle = 1\n")
    _write(tmp_path / "src" / "note.txt", "needle = 2\n")
    (tmp_path / "src" / "blob.bin").write_bytes(b"\x00needle = 3\n")

    result = dispatch.grep_files_safe("needle", str(tmp_path), include="*.py")
    assert result.lines == ("src/main.py:1:needle = 1",)
    assert result.truncated is False

    with pytest.raises(AppError) as invalid:
        dispatch.grep_files_safe("[", str(tmp_path))
    assert invalid.value.code == ErrorCode.VALIDATION

    with pytest.raises(AppError) as traversal:
        dispatch.grep_files_safe("needle", str(tmp_path), path="../outside")
    assert traversal.value.code == ErrorCode.VALIDATION


def test_grep_skips_symlink_outside_workspace(tmp_path) -> None:
    """工作区内符号链接不能被跟随读取工作区外文件。"""
    outside = tmp_path / "outside.txt"
    outside.write_text("needle outside\n", encoding="utf-8")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    try:
        os.symlink(outside, workspace / "link.txt")
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不允许创建符号链接")
    _write(workspace / "inside.txt", "needle inside\n")

    result = dispatch.grep_files_safe("needle", str(workspace))
    assert result.lines == ("inside.txt:1:needle inside",)


def test_grep_default_limits_match_contract() -> None:
    """默认限额受控：10MB 单文件、64K 单行前缀与 15 秒子进程总时限。"""
    assert dispatch.GREP_MAX_FILE_BYTES == 10 * 1024 * 1024
    assert dispatch.GREP_MAX_LINE_CHARS == 65_536
    assert dispatch.GREP_TIMEOUT_S == 15.0


def test_grep_skips_oversized_file_and_marks_truncated(tmp_path, monkeypatch) -> None:
    """超过单文件大小上限的文件被跳过并置 truncated，后续目录中的正常文件仍可匹配。"""
    # 根目录文件先于子目录遍历，确保该用例能捕获“遇到超大文件就提前终止”的回归。
    _write(tmp_path / "big.txt", "needle " + "x" * 200 + "\n")
    _write(tmp_path / "nested" / "small.txt", "needle\n")
    monkeypatch.setattr(dispatch, "GREP_MAX_FILE_BYTES", 64)

    result = dispatch.grep_files_safe("needle", str(tmp_path))
    assert result.lines == ("nested/small.txt:1:needle",)
    assert result.truncated is True


def test_grep_truncates_overlong_line_and_keeps_line_numbers(tmp_path, monkeypatch) -> None:
    """超长行只匹配限长前缀、排空余部后行号仍准确，后续行可正常命中。"""
    monkeypatch.setattr(dispatch, "GREP_MAX_LINE_CHARS", 32)
    _write(tmp_path / "long.txt", f"{'a' * 200}\nneedle\n")

    second = dispatch.grep_files_safe("needle", str(tmp_path))
    assert second.lines == ("long.txt:2:needle",)
    assert second.truncated is True

    first = dispatch.grep_files_safe("^a+$", str(tmp_path))
    assert len(first.lines) == 1
    assert first.lines[0] == f"long.txt:1:{'a' * 32}"
    assert first.truncated is True


def test_grep_maps_invalid_worker_output_to_internal(tmp_path, monkeypatch) -> None:
    """损坏输出、非零退出、超限结果与非法类型统一归一为 INTERNAL 安全文案。"""
    _write(tmp_path / "a.txt", "needle\n")
    cases = [
        "import sys\nsys.stdout.write('not json')\n",
        "import sys\nsys.exit(3)\n",
        "import json, sys\nsys.stdout.write(json.dumps({'matches': ['x'] * 501, 'truncated': False}))\n",
        "import json, sys\nsys.stdout.write(json.dumps({'matches': ['x' * 60001], 'truncated': False}))\n",
        "import json, sys\nsys.stdout.write(json.dumps({'matches': [123], 'truncated': False}))\n",
        "import json, sys\nsys.stdout.write(json.dumps({'matches': [], 'truncated': 'yes'}))\n",
    ]
    for body in cases:
        monkeypatch.setattr(dispatch, "GREP_WORKER_PATH", _write_worker(tmp_path, body))
        with pytest.raises(AppError) as caught:
            dispatch.grep_files_safe("needle", str(tmp_path))
        assert caught.value.code == ErrorCode.INTERNAL
        assert caught.value.message == "grep 搜索失败"


def test_grep_passes_model_input_via_stdin_not_argv(tmp_path, monkeypatch) -> None:
    """模型正则只经 stdin JSON 传递；子进程使用固定参数、shell=False 与最小环境。"""
    captured: dict[str, object] = {}

    class _Completed:
        """模拟成功子进程输出，验证父进程只读取 stdout JSON。"""

        returncode = 0
        stdout = b'{"matches": [], "truncated": false}'

    def fake_run(argv: list[str], **kwargs: object) -> _Completed:
        """记录调用参数但不启动真实子进程。"""
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return _Completed()

    monkeypatch.setattr(dispatch, "subprocess", SimpleNamespace(run=fake_run))
    secret_pattern = "model-pattern-token"
    result = dispatch.grep_files_safe(secret_pattern, str(tmp_path))

    assert result.lines == ()
    assert result.truncated is False
    argv = captured["argv"]
    assert argv == [sys.executable, "-I", "-B", dispatch.GREP_WORKER_PATH]
    assert all(secret_pattern not in str(item) for item in argv)
    kwargs = captured["kwargs"]
    assert secret_pattern not in str(kwargs.get("args", ""))
    job = json.loads(kwargs["input"].decode("utf-8"))
    assert job["pattern"] == secret_pattern
    assert job["max_file_bytes"] == dispatch.GREP_MAX_FILE_BYTES
    assert kwargs["shell"] is False
    assert kwargs["env"] == dispatch._grep_worker_env()


def test_grep_files_safe_times_out_on_catastrophic_regex(tmp_path, monkeypatch) -> None:
    """直接调用时病态正则按墙钟超时终止进程并返回 TIMEOUT。"""
    _write(tmp_path / "evil.txt", f"{'a' * 30}!\n")
    monkeypatch.setattr(dispatch, "GREP_TIMEOUT_S", 1.0)

    started = time.monotonic()
    with pytest.raises(AppError) as caught:
        dispatch.grep_files_safe("(a+)+$", str(tmp_path))
    assert caught.value.code == ErrorCode.TIMEOUT
    assert "grep 搜索超时" in caught.value.message
    assert time.monotonic() - started < 4.0


@pytest.mark.asyncio
async def test_grep_catastrophic_regex_times_out_and_keeps_loop_responsive(
    tmp_path, monkeypatch,
) -> None:
    """病态正则在子进程中超时返回 TIMEOUT，且主事件循环其他协程仍持续运行。"""
    _write(tmp_path / "evil.txt", f"{'a' * 30}!\n")
    monkeypatch.setattr(dispatch, "GREP_TIMEOUT_S", 1.5)
    ticks = 0
    stop = False

    async def ticker() -> None:
        """每 50ms 推进一次计数，事件循环被阻塞时计数会明显偏少。"""
        nonlocal ticks
        while not stop:
            ticks += 1
            await asyncio.sleep(0.05)

    bridge = bridge_for(tmp_path, names=("grep",))
    tick_task = asyncio.create_task(ticker())
    try:
        started = time.monotonic()
        _messages, log = await run(
            ToolScheduler(settings(), bridge.available_tools()),
            [call("grep", "g", pattern="(a+)+$")],
        )
        elapsed = time.monotonic() - started
    finally:
        stop = True
        await tick_task

    assert elapsed < 5.0
    assert ticks >= 5
    final = results(log)[0]
    assert final["status"] == "failed"
    assert final["error_code"] == "TIMEOUT"
    assert "TIMEOUT" in final["content"]
