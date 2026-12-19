"""Worker 部署准入锁：排空期间拒绝领取新任务，异常/正常退出都释放共享锁。"""

import sys
from types import SimpleNamespace

import pytest

from app import deploy_guard


@pytest.mark.parametrize("blocked,body_error", [(False, False), (False, True), (True, False)])
def test_claim_admission_lock_lifetime(tmp_path, monkeypatch, blocked, body_error):
    """用系统调用替身在 Windows 也验证共享锁、非阻塞拒绝与 finally 释放。"""
    operations = []

    def flock(handle, mode):
        """记录真实打开的句柄，模拟部署排他锁占用。"""
        assert not handle.closed
        operations.append(mode)
        if blocked:
            raise BlockingIOError()

    monkeypatch.setattr(deploy_guard, "os", SimpleNamespace(name="posix"))
    monkeypatch.setitem(
        sys.modules, "fcntl", SimpleNamespace(flock=flock, LOCK_SH=1, LOCK_NB=4, LOCK_UN=8)
    )
    if blocked:
        with deploy_guard.claim_admission(str(tmp_path)) as allowed:
            assert allowed is False
        assert operations == [5]
    elif body_error:
        with pytest.raises(RuntimeError):
            with deploy_guard.claim_admission(str(tmp_path)) as allowed:
                assert allowed is True
                raise RuntimeError("领取事务失败")
        assert operations == [5, 8]
    else:
        with deploy_guard.claim_admission(str(tmp_path)) as allowed:
            assert allowed is True
            assert operations == [5]
        assert operations == [5, 8]
    assert (tmp_path / ".agent-deploy.lock").exists()


def test_real_linux_flock_blocks_claim_until_deploy_releases(tmp_path):
    """Linux 上真实独立文件描述符验证排他部署锁与共享领取锁互斥。"""
    fcntl = pytest.importorskip("fcntl")
    path = tmp_path / ".agent-deploy.lock"
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with deploy_guard.claim_admission(str(tmp_path)) as allowed:
            assert allowed is False
        fcntl.flock(handle, fcntl.LOCK_UN)
        with deploy_guard.claim_admission(str(tmp_path)) as allowed:
            assert allowed is True


def test_unavailable_lock_directory_does_not_block_claims(tmp_path, monkeypatch, caplog):
    """锁目录不可用时（如单元测试未挂载 /data）记录告警并放行，不能让 Worker 停摆。"""
    monkeypatch.setattr(deploy_guard, "os", SimpleNamespace(name="posix"))
    # 仅模拟模块可导入。目录创建失败时不应访问任何锁操作，真实互斥另由 Linux 用例验证。
    monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace())
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    with deploy_guard.claim_admission(str(blocker / "data")) as allowed:
        assert allowed is True
    assert "部署准入锁不可用" in caplog.text
