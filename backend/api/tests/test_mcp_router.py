from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.deps import get_current_user
from app.errors import AppError, ErrorCode
from app.main import app
from app.models import User
from app.routers import mcp as mcp_router
from app.routers.mcp import list_all_tools


def test_media_config_rejects_member_role() -> None:
    """媒体 MCP 是平台级配置，普通成员不能读取或改写上游与密钥。"""
    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = lambda: User(
        id="member-1", username="member", role="member", disabled=False
    )
    try:
        client = TestClient(app)
        assert client.get("/api/mcp/media-config").status_code == 403
        response = client.put(
            "/api/mcp/media-config",
            json={"enabled": False},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "DENIED"
    finally:
        app.dependency_overrides = old_overrides


def test_list_all_tools_returns_native_and_mcp():
    user = User(id="u-admin", username="admin", role="admin")
    res = list_all_tools(user=user)
    assert "items" in res
    assert len(res["items"]) >= 10
    read_tool = next(item for item in res["items"] if item["name"] == "read")
    assert "parameters_schema" in read_tool
    assert "output_schema" in read_tool
    assert "code_details" in read_tool
    assert read_tool["code_details"]["source_file"]
    # code_snippet 已移除：原为手写示意代码且与真实 handler 不符（伪造展示）
    assert "code_snippet" not in read_tool["code_details"]


@pytest.mark.asyncio
async def test_health_check_returns_channel_statuses(monkeypatch):
    """默认关闭外部媒体服务时，基础工具和内部 MCP 健康检查保持可复现。"""
    monkeypatch.setattr(mcp_router.settings, "media_mcp_enabled", False)
    monkeypatch.setattr(mcp_router, "_catalog", None)
    user = User(id="u-admin", username="admin", role="admin")

    res = await mcp_router.health_check(user=user)

    assert res["ok"] is True
    assert "native" in res["channels"]
    assert "internal_mcp" in res["channels"]
    assert "external_gateway" in res["channels"]


@pytest.mark.asyncio
async def test_health_check_discovers_enabled_media_tools(monkeypatch):
    """已启用时执行目录发现，不调用任何计费媒体工具。"""

    class Provider:
        """以确定结果替代网络服务，只验证健康检查的协议边界。"""

        def __init__(self, endpoint, *, request_timeout_s):
            self.endpoint = endpoint
            self.request_timeout_s = request_timeout_s

        async def list_tools(self):
            return ("image.generate", "video.create", "video.status")

    monkeypatch.setattr(mcp_router.settings, "media_mcp_enabled", True)
    monkeypatch.setattr(mcp_router, "StreamableHttpProvider", Provider)
    monkeypatch.setattr(mcp_router, "_catalog", None)
    user = User(id="u-admin", username="admin", role="admin")

    res = await mcp_router.health_check(user=user)

    assert res["ok"] is True
    assert res["channels"]["external_gateway"]["status"] == "connected"
    assert res["channels"]["external_gateway"]["tools"] == [
        "image.generate", "video.create", "video.status"
    ]


@pytest.mark.asyncio
async def test_health_check_rate_limits_and_audits(monkeypatch):
    """真实健康检查按用户限流，成功后只写安全审计元数据。"""
    monkeypatch.setattr(mcp_router.settings, "media_mcp_enabled", False)
    mcp_router._reset_health_rate_limit()
    user = User(id="u-rate", username="admin", role="admin")
    response = await mcp_router.health_check(user=user, request=SimpleNamespace(client=None))
    assert response["ok"] is True

    rows = []

    class FakeDb:
        def add(self, row):
            rows.append(row)

        def commit(self):
            return None

        def rollback(self):
            return None

    audited = await mcp_router.health_check(
        user=user, request=SimpleNamespace(client=None), db=FakeDb()
    )
    assert audited["ok"] is True
    assert len(rows) == 1
    assert rows[0].action == "mcp_health_check"
    assert rows[0].detail["actor_role"] == "admin"
    assert rows[0].detail["ok"] is True
    assert "external_enabled" in rows[0].detail
    assert "token" not in str(rows[0].detail).lower()

    for _ in range(3):
        await mcp_router.health_check(user=user, request=SimpleNamespace(client=None))
    with pytest.raises(AppError) as exc:
        await mcp_router.health_check(user=user, request=SimpleNamespace(client=None))
    assert exc.value.code == ErrorCode.RATE_LIMITED
    mcp_router._reset_health_rate_limit()
