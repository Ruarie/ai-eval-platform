"""工作区文本新建/保存的配额与行锁回归（api-data-integrity-6）。"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.main import app
from app.routers import user_workspaces


@pytest.fixture
def quota_env(tmp_path, monkeypatch):
    """注入假数据库、临时工作区目录与可配置配额，返回 TestClient 工厂。"""
    state: dict = {}

    def setup(*, quota: int = 100, kind: str = "local"):
        """为单个用例构造工作区行（同时支持普通查询与 with_for_update 链）。"""
        row = SimpleNamespace(id="workspace", owner_id="owner", deleted_at=None, kind=kind)
        db = Mock()
        chain = db.query.return_value.filter.return_value
        chain.first.return_value = row
        chain.with_for_update.return_value.first.return_value = row
        # update_file_content 复用已载入实例前会 populate_existing 再取行锁。
        chain.populate_existing.return_value = chain
        monkeypatch.setattr(user_workspaces, "workspace_dir_for", lambda _: str(tmp_path))
        monkeypatch.setattr(user_workspaces, "write_audit", Mock())
        monkeypatch.setattr(settings, "workspace_quota_bytes", quota)
        state["old_overrides"] = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="owner")
        return SimpleNamespace(client=TestClient(app), db=db, row=row, root=tmp_path)

    yield setup
    if "old_overrides" in state:
        app.dependency_overrides = state["old_overrides"]


def test_put_content_rejects_over_quota_and_preserves_original(quota_env):
    """覆盖保存按“总量 - 旧大小 + 新大小”核验，超限 400 且原文件不变、不提交。"""
    env = quota_env(quota=100)
    (env.root / "other.txt").write_bytes(b"o" * 50)
    target = env.root / "doc.txt"
    target.write_bytes(b"a" * 50)

    response = env.client.put(
        "/api/workspaces/workspace/files/content",
        json={"path": "doc.txt", "content": "b" * 80},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION"
    assert "工作区容量超出配额上限" in response.json()["message"]
    assert "上限 100B" in response.json()["message"]
    assert target.read_bytes() == b"a" * 50
    env.db.commit.assert_not_called()
    env.db.query.return_value.filter.return_value.with_for_update.assert_called_once()


@pytest.mark.parametrize(("new_size", "status"), [(91, 400), (90, 200)])
def test_put_content_budget_uses_existing_file_size(quota_env, new_size, status):
    """旧文件 80B + 其他 10B、配额 100B：写 91B 拒绝，写 90B 刚好放行。"""
    env = quota_env(quota=100)
    (env.root / "other.txt").write_bytes(b"o" * 10)
    target = env.root / "doc.txt"
    target.write_bytes(b"a" * 80)

    response = env.client.put(
        "/api/workspaces/workspace/files/content",
        json={"path": "doc.txt", "content": "x" * new_size},
    )

    assert response.status_code == status, response.text
    if status == 400:
        assert response.json()["code"] == "VALIDATION"
        assert target.read_bytes() == b"a" * 80
        env.db.commit.assert_not_called()
    else:
        assert target.read_bytes() == b"x" * 90
        env.db.commit.assert_called_once()


@pytest.mark.parametrize(("new_size", "status"), [(51, 400), (50, 201)])
def test_create_file_enforces_quota(quota_env, new_size, status):
    """新建文件计入已有用量，超限 400 不落盘，配额内 201 且持行锁。"""
    env = quota_env(quota=100)
    (env.root / "existing.txt").write_bytes(b"e" * 50)

    response = env.client.post(
        "/api/workspaces/workspace/files/file",
        json={"path": "", "name": "new.txt", "content": "n" * new_size},
    )

    assert response.status_code == status, response.text
    env.db.query.return_value.filter.return_value.with_for_update.assert_called_once()
    target = env.root / "new.txt"
    if status == 400:
        assert response.json()["code"] == "VALIDATION"
        assert not target.exists()
        env.db.commit.assert_not_called()
    else:
        assert target.read_bytes() == b"n" * 50
        env.db.commit.assert_called_once()


@pytest.mark.parametrize(("content", "status"), [("中文", 201), ("中文a", 400)])
def test_create_file_quota_counts_utf8_bytes(quota_env, content, status):
    """配额按 UTF-8 实际字节计算：“中文” 6 字节通过，“中文a” 7 字节拒绝。"""
    env = quota_env(quota=6)

    response = env.client.post(
        "/api/workspaces/workspace/files/file",
        json={"path": "", "name": "utf8.txt", "content": content},
    )

    assert response.status_code == status, response.text
    target = env.root / "utf8.txt"
    if status == 201:
        assert target.read_bytes() == content.encode("utf-8")
    else:
        assert response.json()["code"] == "VALIDATION"
        assert not target.exists()


def test_zero_quota_disables_limit(quota_env):
    """配额配置为 0 表示不限制，新建与保存都放行。"""
    env = quota_env(quota=0)

    created = env.client.post(
        "/api/workspaces/workspace/files/file",
        json={"path": "", "name": "big.txt", "content": "x" * 200},
    )
    assert created.status_code == 201
    updated = env.client.put(
        "/api/workspaces/workspace/files/content",
        json={"path": "big.txt", "content": "y" * 500},
    )
    assert updated.status_code == 200, updated.text
    assert (env.root / "big.txt").read_bytes() == b"y" * 500


def test_ssh_put_content_does_not_acquire_local_row_lock(quota_env, monkeypatch):
    """SSH 写回提前返回，不在 SFTP 期间持有本地配额行锁。"""
    env = quota_env(quota=100, kind="ssh")
    calls: list[tuple] = []

    def fake_write_text(row, path, content, password):
        """记录远程写回参数并返回结果。"""
        calls.append((row.id, path, content, password))
        return {"path": path, "name": "remote.txt", "size": len(content.encode()), "updated_at": None}

    monkeypatch.setattr(user_workspaces.remote_workspace, "write_text", fake_write_text)

    response = env.client.put(
        "/api/workspaces/workspace/files/content",
        json={"path": "remote.txt", "content": "远程内容"},
    )

    assert response.status_code == 200, response.text
    assert calls == [("workspace", "remote.txt", "远程内容", "")]
    env.db.query.return_value.filter.return_value.with_for_update.assert_not_called()
    env.db.commit.assert_called_once()
