"""自定义请求头校验、环境存储与目录探测透传测试。"""

from pathlib import Path

import pytest
from shared.model_headers import parse_stored_custom_headers, sanitize_custom_headers

from app.adapters_models import fetch_remote_models
from app.config import settings
from app.errors import AppError, ErrorCode
from app.profile_env import read_profile_env, write_profile_env


def test_sanitize_custom_headers_accepts_safe_and_rejects_dangerous_headers():
    assert sanitize_custom_headers({"X-Tenant-Id": " team-a ", "User-Agent": "custom/1.0"}) == {
        "X-Tenant-Id": "team-a",
        "User-Agent": "custom/1.0",
    }
    for bad in (
        {"Host": "evil.example"},
        {"Content-Length": "10"},
        {"X-Test": "line1\r\nInjected: yes"},
        {"Bad Header": "x"},
        {"X-Test": 123},
        {"X-Test": "a", "x-test": "b"},
    ):
        with pytest.raises(ValueError):
            sanitize_custom_headers(bad)
    assert sanitize_custom_headers(None) == {}
    assert parse_stored_custom_headers('{"X-Tenant-Id":"team-a"}') == {"X-Tenant-Id": "team-a"}
    assert parse_stored_custom_headers("not-json") == {}


def test_profile_env_roundtrips_custom_headers_without_exposing_values(tmp_path: Path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setattr(settings, "profile_env_file", str(env_file))
    write_profile_env(
        "header-profile",
        base_url="https://gateway.example/v1",
        model="unit",
        api_key="unit-key",
        custom_headers={"X-Tenant-Id": "team-a", "X-Trace": "trace-1"},
    )
    values = read_profile_env("header-profile")
    assert values.custom_headers == {"X-Tenant-Id": "team-a", "X-Trace": "trace-1"}
    content = env_file.read_text(encoding="utf-8")
    assert "X-Tenant-Id" in content and "team-a" in content
    assert "team-a" not in repr(values)
    # None 保留，显式空对象清除
    write_profile_env("header-profile", model="unit-2", custom_headers=None)
    assert read_profile_env("header-profile").custom_headers == {"X-Tenant-Id": "team-a", "X-Trace": "trace-1"}
    write_profile_env("header-profile", custom_headers={})
    assert read_profile_env("header-profile").custom_headers == {}
    assert "CUSTOM_HEADERS_JSON" not in env_file.read_text(encoding="utf-8")


def test_fetch_remote_models_sends_custom_headers_and_rejects_forbidden():
    captured: list[dict[str, str]] = []

    class _Stop(Exception):
        pass

    def fake_urlopen_no_validate(req, timeout=None):
        captured.append({key.lower(): value for key, value in req.header_items()})
        raise _Stop()

    from unittest.mock import patch

    with patch("app.adapters_models.urlopen", side_effect=fake_urlopen_no_validate):
        with pytest.raises(AppError):
            fetch_remote_models(
                protocol="openai_chat",
                base_url="https://gateway.example/v1",
                api_key="sk-test",
                custom_headers={"X-Tenant-Id": "team-a"},
            )
    assert captured[0]["x-tenant-id"] == "team-a"
    with pytest.raises(AppError) as exc_info:
        fetch_remote_models(
            protocol="openai_chat",
            base_url="https://gateway.example/v1",
            custom_headers={"Host": "evil.example"},
        )
    assert exc_info.value.code == ErrorCode.VALIDATION


def test_legacy_sdk_clients_apply_custom_default_headers():
    """OpenAI/Anthropic 同步适配客户端都携带自定义请求头且不关闭。"""
    from app.adapters_clients import _anthropic_client, _openai_client

    openai_client = _openai_client(
        base_url="https://api.example.com/v1",
        api_key="sk-test",
        timeout_s=5,
        custom_headers={"X-Tenant-Id": "team-a"},
    )
    anthropic_client = _anthropic_client(
        base_url="https://api.example.com",
        api_key="sk-test",
        timeout_s=5,
        custom_headers={"X-Tenant-Id": "team-b"},
    )
    try:
        assert {k.lower(): v for k, v in openai_client.default_headers.items()}["x-tenant-id"] == "team-a"
        assert {k.lower(): v for k, v in anthropic_client.default_headers.items()}["x-tenant-id"] == "team-b"
    finally:
        openai_client.close()
        anthropic_client.close()
