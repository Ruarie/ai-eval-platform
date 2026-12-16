"""容器内直跑内核的 argv / 清理 / 取消测试，以及需要 Linux 命名空间的真实验证。"""

import io
import os
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import shared.sandbox_kernel as kernel


class _Process:
    """受控 Popen 替身：运行中 wait 抛 TimeoutExpired，被 killpg 置码后回收。"""

    def __init__(self, returncode=0):
        self.pid = 10001
        self.returncode = returncode
        self.stdout = io.StringIO("hello\n")

    def poll(self):
        """暴露预设退出状态。"""
        return self.returncode

    def wait(self, timeout=None):
        """运行中等待模拟真实 TimeoutExpired。"""
        if self.returncode is None:
            raise subprocess.TimeoutExpired("unshare", timeout)
        return self.returncode


def test_normalize_mode():
    """isolated/network 直通；旧文件效果档位映射 isolated；未知值 fail-closed。"""
    assert kernel.normalize_mode("isolated") == "isolated"
    assert kernel.normalize_mode("network") == "network"
    assert kernel.normalize_mode("workspace-write") == "isolated"
    assert kernel.normalize_mode("read-only") == "isolated"
    with pytest.raises(kernel.SandboxError):
        kernel.normalize_mode("nope")


def test_build_exec_argv_modes():
    """isolated 直接 unshare 断网；network 走受信启动器建 netns/veth 并阻断内网。"""
    limits = kernel.SandboxLimits(memory_kb=1024, nproc=8, cpu_s=3)
    iso = kernel.build_exec_argv(cmd="echo hi", mode="isolated", limits=limits)
    net = kernel.build_exec_argv(cmd="echo hi", mode="network", limits=limits)
    # isolated：unshare 断网 + 私有 pidns；命令只作 $1
    assert iso[0] == "unshare" and "--net" in iso
    assert "--pid" in iso and "--fork" in iso and "--mount-proc" in iso
    assert iso[-1] == "echo hi"
    assert "echo hi" not in iso[iso.index("-c") + 1]
    assert "ulimit -v 1024" in iso[iso.index("-c") + 1]
    # network：受信启动器（位置参数传命令，绝不拼进脚本）
    assert net[0] == "bash" and net[1] == "-c"
    script = net[2]
    assert "sandbox-network" in net and "echo hi" in net
    assert "echo hi" not in script
    assert "ip netns add" in script and "MASQUERADE" in script
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
        assert cidr in script  # 内网阻断
    # ulimit 值以位置参数传入（mem_kb/nproc/cpu_s）
    assert "ulimit -v " in script and "$mem_kb" in script
    assert net[5:8] == ["1024", "8", "3"]
    # 档3 DNS：docker 内嵌 127.0.0.11 在独立 netns 不可达 → 挂载公网解析器
    assert "resolv.conf" in script and "223.5.5.5" in script


def test_build_exec_argv_binds_scope_when_workspace_root_given(tmp_path):
    """传入 workspace_root 时必须建私有挂载树并绑定当前 scope。"""
    root = tmp_path / "workspaces"
    scope = root / "session-a"
    scope.mkdir(parents=True)
    limits = kernel.SandboxLimits(memory_kb=1024, nproc=8, cpu_s=3)
    iso = kernel.build_exec_argv(
        cmd="echo hi", mode="isolated", limits=limits,
        sandbox_dir=str(scope), workspace_root=str(root),
    )
    assert "--mount" in iso and "sandbox-scope" in iso
    assert str(scope) in iso and str(root) in iso
    assert "tmpfs" in iso[iso.index("-c") + 1]
    net = kernel.build_exec_argv(
        cmd="echo hi", mode="network", limits=limits,
        sandbox_dir=str(scope), workspace_root=str(root),
    )
    assert net[0] == "bash" and "sandbox-network" in net
    assert str(scope) in net and str(root) in net
    with pytest.raises(kernel.SandboxError):
        kernel.build_exec_argv(
            cmd="echo hi", mode="isolated", limits=limits,
            sandbox_dir=str(tmp_path / "outside"), workspace_root=str(root),
        )


def test_exec_argv_drops_caps_in_child_userns_after_mounts(tmp_path):
    """挂载全部完成后才在子用户命名空间降权；外层命令不得提前进入子 userns。"""
    root = tmp_path / "workspaces"
    scope = root / "session-a"
    scope.mkdir(parents=True)
    limits = kernel.SandboxLimits(memory_kb=1024, nproc=8, cpu_s=3)
    # 1) 无 workspace_root 的基础 launcher：内层 bash 最后一步 exec 子 userns，无失败回退
    base = kernel.build_exec_argv(cmd="echo hi", mode="isolated", limits=limits)
    assert "--user" not in base and "--map-root-user" not in base
    base_script = base[base.index("-c") + 1]
    assert base_script.rstrip().endswith(
        'exec unshare --user --map-root-user bash -c "$1"'
    )
    assert "exec bash -c" not in base_script
    assert "||" not in base_script
    # 2) isolated + workspace_root：外层 unshare 仍由父 userns 建挂载树，不带 --user
    iso = kernel.build_exec_argv(
        cmd="echo hi", mode="isolated", limits=limits,
        sandbox_dir=str(scope), workspace_root=str(root),
    )
    assert iso[0] == "unshare"
    assert iso[1:6] == ["--mount", "--net", "--pid", "--fork", "--mount-proc"]
    assert "--user" not in iso and "--map-root-user" not in iso
    scope_script = iso[iso.index("-c") + 1]
    ordered = [
        'mount -t tmpfs tmpfs "$root"',
        'mount --bind /tmp/.aieval-scope-bind "$scope"',
        'umount /tmp/.aieval-scope-bind',
        'cd "$scope"',
        'exec unshare --user --map-root-user bash -c "$cmd"',
    ]
    positions = [scope_script.index(marker) for marker in ordered]
    assert positions == sorted(positions) and len(set(positions)) == len(ordered)
    assert scope_script.rstrip().endswith(
        'exec unshare --user --map-root-user bash -c "$cmd"'
    )
    assert "exec bash -c" not in scope_script
    exec_line = next(
        line for line in scope_script.splitlines() if "exec unshare --user" in line
    )
    assert "||" not in exec_line
    # 3) network：外层 ip netns exec 的 unshare 不带 --user；内层挂载（含 resolv.conf）
    # 完成后才进入子 userns，外层 root 仍保留 netns/veth/iptables 与 EXIT 清理。
    net = kernel.build_exec_argv(
        cmd="echo hi", mode="network", limits=limits,
        sandbox_dir=str(scope), workspace_root=str(root),
    )
    net_script = net[2]
    outer_unshare = next(
        line for line in net_script.splitlines()
        if 'ip netns exec "$ns" unshare' in line
    )
    assert "--user" not in outer_unshare and "--map-root-user" not in outer_unshare
    inner = net_script[net_script.index(outer_unshare):]
    net_ordered = [
        'mount -t tmpfs tmpfs "$root"',
        'mount --bind /tmp/.aieval-scope-bind "$scope"',
        'umount /tmp/.aieval-scope-bind',
        'cd "$scope"',
        "mount --bind '\"$resolv\"' /etc/resolv.conf",
        'exec unshare --user --map-root-user bash -c "$cmd"',
    ]
    net_positions = [inner.index(marker) for marker in net_ordered]
    assert net_positions == sorted(net_positions) and len(set(net_positions)) == len(net_ordered)
    assert "exec bash -c" not in net_script
    net_exec_line = next(
        line for line in net_script.splitlines() if "exec unshare --user" in line
    )
    assert "||" not in net_exec_line


@pytest.mark.parametrize("failing_index", [0, 1])
def test_probe_sandbox_requires_net_and_userns(monkeypatch, failing_index):
    """--net 与子 userns 探测任一失败都必须返回 False（不跳过降权探测）。"""
    kernel.reset_probe_cache()
    calls = []

    class _Result:
        """subprocess.run 返回码替身。"""

        def __init__(self, returncode):
            self.returncode = returncode

    def fake_run(argv, **kwargs):
        """记录探测命令；仅指定序号返回非零。"""
        calls.append(list(argv))
        return _Result(0 if len(calls) - 1 != failing_index else 1)

    try:
        monkeypatch.setattr(kernel.subprocess, "run", fake_run)
        assert kernel.probe_sandbox() is False
    finally:
        kernel.reset_probe_cache()
    expected = [("--net",), ("--user", "--map-root-user")]
    assert len(calls) == failing_index + 1
    for call, flag in zip(calls, expected, strict=False):
        assert "unshare" == call[0]
        for item in flag:
            assert item in call


def test_probe_sandbox_succeeds_only_when_both_namespaces_work(monkeypatch):
    """两项探测均成功才返回 True，并缓存结果避免重复探测。"""
    kernel.reset_probe_cache()
    calls = []

    class _Result:
        """subprocess.run 成功返回码替身。"""

        returncode = 0

    def fake_run(argv, **kwargs):
        """记录调用并返回成功。"""
        calls.append(list(argv))
        return _Result()

    try:
        monkeypatch.setattr(kernel.subprocess, "run", fake_run)
        assert kernel.probe_sandbox() is True
        assert kernel.probe_sandbox() is True
    finally:
        kernel.reset_probe_cache()
    assert len(calls) == 2
    assert calls[0][:2] == ["unshare", "--net"]
    assert calls[1][:3] == ["unshare", "--user", "--map-root-user"]


@pytest.mark.parametrize("reason", ["success", "cancel", "timeout", "nonzero"])
def test_kernel_control_paths(monkeypatch, reason):
    """所有退出路径都给出 process_exited 证据，且命令环境不含内部令牌。"""
    control = kernel.SandboxExecutionControl()
    process = _Process(0 if reason == "success" else 1 if reason == "nonzero" else None)

    def spawn(argv, **kwargs):
        """校验新会话、最小环境，并在取消场景下于派发后置取消。"""
        assert kwargs["start_new_session"] is True
        assert "RUNNER_INTERNAL_TOKEN" not in (kwargs.get("env") or {})
        if reason == "cancel":
            control.cancel_event.set()
        return process

    monkeypatch.setattr(kernel.subprocess, "Popen", spawn)
    # 本用例已替换进程和 killpg；Windows 缺少 SIGKILL，补齐测试替身的 POSIX 常量。
    monkeypatch.setattr(kernel.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(kernel.os, "killpg", lambda *a: setattr(process, "returncode", -9), raising=False)
    if reason == "success":
        assert kernel.run_sandboxed("echo hi", sandbox_dir="scope", timeout_s=1, control=control) == "hello"
        assert control.process_tree_terminated and control.termination_evidence == "process_exited"
        return
    with pytest.raises(kernel.SandboxError) as error:
        kernel.run_sandboxed("echo hi", sandbox_dir="scope",
                             timeout_s=0.01 if reason == "timeout" else 1, control=control)
    assert error.value.code == {"cancel": "CANCELLED", "timeout": "TIMEOUT", "nonzero": "VALIDATION"}[reason]
    assert control.process_tree_terminated and control.termination_evidence == "process_exited"


def test_cancel_before_spawn(monkeypatch):
    """取消先到不得发起任何子进程。"""
    monkeypatch.setattr(kernel.subprocess, "Popen", lambda *a, **k: pytest.fail("不应启动"))
    control = kernel.SandboxExecutionControl()
    control.cancel_event.set()
    with pytest.raises(kernel.SandboxError, match="启动前取消"):
        kernel.run_sandboxed("echo hi", sandbox_dir="scope", timeout_s=1, control=control)
    assert control.process_tree_terminated and not control.started


def test_engine_unavailable_is_fail_closed(monkeypatch):
    """unshare 缺失/被拒 → VALIDATION，且不得报告已启动。"""
    def boom(*a, **k):
        raise FileNotFoundError("unshare")
    monkeypatch.setattr(kernel.subprocess, "Popen", boom)
    control = kernel.SandboxExecutionControl()
    with pytest.raises(kernel.SandboxError, match="沙箱引擎不可用"):
        kernel.run_sandboxed("echo hi", sandbox_dir="scope", timeout_s=1, control=control)
    assert not control.started and control.termination_evidence == "not_started"


@pytest.mark.skipif(sys.platform != "linux" or not os.environ.get("RUNNER_TEST_UNSHARE"),
                    reason="需要 Linux unshare 命名空间（设 RUNNER_TEST_UNSHARE=1）")
def test_linux_cancel_kills_setsid_descendants(tmp_path):
    """真实 setsid 后代持续写文件；取消后确认整树停止（pidns 清空）且写入停止。"""
    control = kernel.SandboxExecutionControl()
    command = "setsid bash -c 'while :; do echo x >> heartbeat; sleep 0.05; done' & wait"
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(kernel.run_sandboxed, command, sandbox_dir=str(tmp_path),
                             timeout_s=8, control=control)
        try:
            deadline = time.monotonic() + 4
            while not (tmp_path / "heartbeat").exists() and time.monotonic() < deadline:
                if future.done():
                    future.result()
                time.sleep(0.02)
            assert (tmp_path / "heartbeat").exists()
        finally:
            control.cancel_event.set()
        with pytest.raises(kernel.SandboxError) as error:
            future.result(timeout=6)
    assert error.value.code == "CANCELLED"
    assert control.process_tree_terminated and control.termination_evidence == "process_exited"
    size = (tmp_path / "heartbeat").stat().st_size
    time.sleep(0.2)
    assert (tmp_path / "heartbeat").stat().st_size == size


# Linux 真测脚本：在子 userns 内尝试卸载/绑定父挂载树或读取兄弟目录，均须失败。
_SCOPE_PROBE_SCRIPT = r"""set -u
root="$1"; secret="$2"; scope="$3"
# 初始：兄弟工作区被 tmpfs 遮蔽，读取应失败
if cat "$secret" >/dev/null 2>&1; then
  echo "initial=leak"; exit 1
fi
echo "initial=blocked"
# 自身目录读写正常（验证 root 映射不破坏属主与权限）
[ "$(pwd -P)" = "$scope" ] || { echo "cwd=mismatch"; exit 1; }
echo own-ok > own-new.txt
[ "$(cat own-new.txt)" = "own-ok" ] || { echo "self=write-broken"; exit 1; }
[ "$(cat own.txt)" = "own-ok" ] || { echo "self=read-broken"; exit 1; }
echo "self=ok"
# 1) umount -l 顶层 tmpfs：父 userns 挂载，子 userns 无 CAP_SYS_ADMIN
if umount -l "$root" >/dev/null 2>&1; then
  echo "umount=unexpected-success"; exit 1
fi
if cat "$secret" >/dev/null 2>&1; then echo "umount=leak"; exit 1; fi
echo "umount=blocked"
# 2) python ctypes umount2(root, MNT_DETACH=2)
if python3 -c 'import ctypes, os, sys; libc = ctypes.CDLL(None, use_errno=True); rc = libc.umount2(os.fsencode(sys.argv[1]), 2); sys.exit(0 if rc == 0 else 1)' "$root" >/dev/null 2>&1; then
  echo "ctypes=unexpected-success"; exit 1
fi
if cat "$secret" >/dev/null 2>&1; then echo "ctypes=leak"; exit 1; fi
echo "ctypes=blocked"
# 3) 在当前 mntns 内 bind 顶层挂载：当前 mntns 归父 userns，应失败
rm -rf /tmp/aieval-bind-probe; mkdir -p /tmp/aieval-bind-probe
if mount --bind "$root" /tmp/aieval-bind-probe >/dev/null 2>&1; then
  echo "bind=unexpected-success"; exit 1
fi
if cat "$secret" >/dev/null 2>&1; then echo "bind=leak"; exit 1; fi
echo "bind=blocked"
# 4) 嵌套 unshare --mount 后再尝试卸载/读取兄弟目录
if ! unshare --mount bash nested.sh "$root" "$secret" mount; then
  echo "nested-mount=failed"; exit 1
fi
echo "nested-mount=blocked"
# 5) 嵌套 unshare --user --map-root-user --mount 后再试
if ! unshare --user --map-root-user --mount bash nested.sh "$root" "$secret" userns; then
  echo "nested-userns-mount=failed"; exit 1
fi
echo "nested-userns-mount=blocked"
echo "all=done"
"""

# 嵌套命名空间内的探测：继承挂载被锁定（MNT_LOCKED），卸载必须失败；
# 即使内核允许在嵌套 mntns 内 bind，也只能看到被遮蔽后的 tmpfs，读不到兄弟内容。
_NESTED_PROBE_SCRIPT = r"""set -u
root="$1"; secret="$2"; mode="$3"
rel="${secret#"$root"/}"
if umount -l "$root" >/dev/null 2>&1; then
  echo "$mode-umount=unexpected-success"; exit 1
fi
if cat "$secret" >/dev/null 2>&1; then echo "$mode-umount=leak"; exit 1; fi
if python3 -c 'import ctypes, os, sys; libc = ctypes.CDLL(None, use_errno=True); rc = libc.umount2(os.fsencode(sys.argv[1]), 2); sys.exit(0 if rc == 0 else 1)' "$root" >/dev/null 2>&1; then
  echo "$mode-ctypes=unexpected-success"; exit 1
fi
if cat "$secret" >/dev/null 2>&1; then echo "$mode-ctypes=leak"; exit 1; fi
rm -rf /tmp/aieval-bind-probe; mkdir -p /tmp/aieval-bind-probe
if mount --bind "$root" /tmp/aieval-bind-probe >/dev/null 2>&1; then
  # 若 bind 成功，挂载源仍是已遮蔽的 tmpfs，不能读出兄弟目录
  if cat "/tmp/aieval-bind-probe/$rel" >/dev/null 2>&1; then
    echo "$mode-bind=leak"; exit 1
  fi
elif cat "$secret" >/dev/null 2>&1; then
  echo "$mode-bind=leak"; exit 1
fi
echo nested-ok > nested-new.txt
[ "$(cat nested-new.txt)" = "nested-ok" ] || { echo "$mode-self=broken"; exit 1; }
echo "$mode=ok"
"""


@pytest.mark.skipif(sys.platform != "linux" or not os.environ.get("RUNNER_TEST_UNSHARE"),
                    reason="需要 Linux unshare 命名空间与子 userns（设 RUNNER_TEST_UNSHARE=1）")
def test_linux_child_userns_blocks_umount_and_sibling_access(tmp_path):
    """私有挂载树在子 userns 中不可卸载、不可揭开；自身读写正常且不泄露兄弟内容。"""
    root = tmp_path / "workspaces"
    scope_a = root / "scope-a"
    scope_b = root / "scope-b"
    scope_a.mkdir(parents=True)
    scope_b.mkdir(parents=True)
    (scope_a / "own.txt").write_text("own-ok\n", encoding="utf-8")
    secret_marker = "SECRET_B_MARKER_9f3c1d"
    (scope_b / "secret.txt").write_text(secret_marker, encoding="utf-8")
    (scope_a / "probe.sh").write_text(_SCOPE_PROBE_SCRIPT, encoding="utf-8")
    (scope_a / "nested.sh").write_text(_NESTED_PROBE_SCRIPT, encoding="utf-8")
    command = " ".join([
        "bash", "probe.sh",
        shlex.quote(str(root)),
        shlex.quote(str(scope_b / "secret.txt")),
        shlex.quote(os.path.realpath(str(scope_a))),
    ])
    output = kernel.run_sandboxed(
        command,
        sandbox_dir=str(scope_a),
        mode="isolated",
        timeout_s=30,
        workspace_root=str(root),
    )
    assert secret_marker not in output
    for marker in (
        "initial=blocked", "self=ok", "umount=blocked", "ctypes=blocked",
        "bind=blocked", "mount=ok", "userns=ok", "nested-mount=blocked",
        "nested-userns-mount=blocked", "all=done",
    ):
        assert marker in output
    assert "unexpected" not in output and "leak" not in output
    # 自身与嵌套命名空间内的写入都落在本 scope，不影响兄弟目录
    assert (scope_a / "own-new.txt").read_text(encoding="utf-8") == "own-ok\n"
    assert (scope_a / "nested-new.txt").read_text(encoding="utf-8") == "nested-ok\n"
    assert not (scope_b / "own-new.txt").exists() and not (scope_b / "nested-new.txt").exists()


@pytest.mark.skipif(sys.platform != "linux" or not os.environ.get("RUNNER_TEST_UNSHARE"),
                    reason="需要 Linux unshare 命名空间与子 userns（设 RUNNER_TEST_UNSHARE=1）")
def test_linux_probe_sandbox_reports_ready():
    """真实 runner 容器内 --net 与子 userns 探测均须成功（/probe 才不会 fail-closed）。"""
    kernel.reset_probe_cache()
    try:
        assert kernel.probe_sandbox(timeout_s=10) is True
    finally:
        kernel.reset_probe_cache()
