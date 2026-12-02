"""环境内置模型与三字段个人模型回归；仅使用临时文件、SQLite 和虚构凭据。"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shared.profile_env import (
    PLATFORM_MODEL_PROFILE_ID,
    platform_model_ready,
    platform_model_values_from,
)
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.agent.loop_wiring import authorized_profile
from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.errors import AppError, ErrorCode
from app.main import app
from app.models import AuditLog, ProtocolProfile, Setting, User
from app.platform_model import bootstrap_platform_model
from app.profile_access import can_manage_profile, can_view_profile
from app.profile_env import read_profile_env
from app.routers import profiles

_SECRET = "unit-platform-secret-not-a-real-key"
_URL = "https://models.unit.invalid/v1"
_MODEL = "unit-chat"
_USER = SimpleNamespace(id="unit-user", username="unit-user", role="admin", disabled=False)


@compiles(JSONB, "sqlite")
def _sqlite_json(_type, _compiler, **_kwargs):
    """仅测试 DDL 使用 SQLite JSON，不改业务模型或迁移。"""
    return "JSON"


@compiles(BigInteger, "sqlite")
def _sqlite_integer(_type, _compiler, **_kwargs):
    """测试审计表使用 SQLite 可自增的整数主键。"""
    return "INTEGER"


@pytest.fixture
def model_env(tmp_path, monkeypatch):
    """把所有模型配置隔离到临时文件和虚构的专用进程变量。"""
    path = tmp_path / "profiles.env"
    monkeypatch.setattr(settings, "profile_env_file", str(path))
    monkeypatch.setenv("PLATFORM_MODEL_BASE_URL", _URL)
    monkeypatch.setenv("PLATFORM_MODEL_API_KEY", _SECRET)
    monkeypatch.setenv("PLATFORM_MODEL_ID", _MODEL)
    return path


@pytest.fixture
def model_db(tmp_path):
    """仅创建本模块需要的四张临时表，不访问配置里的生产数据库。"""
    engine = create_engine(f"sqlite:///{tmp_path / 'models.db'}", connect_args={"check_same_thread": False})
    for model in (User, ProtocolProfile, Setting, AuditLog):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False)
    with factory() as db:
        db.add(User(id=_USER.id, username=_USER.username, role="admin", password_hash="unit-only"))
        db.commit()
        yield db
    engine.dispose()


@pytest.fixture
def model_client(model_env, model_db):
    """覆盖 HTTP 鉴权和数据库，不启动真实应用后台服务。"""
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: model_db
    app.dependency_overrides[get_current_user] = lambda: _USER
    client = TestClient(app)
    try:
        yield client
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def _legacy_profile(profile_id="legacy", visibility="platform"):
    """完整的旧模型元数据，便于确认内置模型不会覆盖已有记录。"""
    return ProtocolProfile(
        id=profile_id, name=profile_id, protocol="openai_chat", base_url=_URL,
        model="legacy-model", usages=["agent"], visibility=visibility,
        owner_id=_USER.id if visibility == "personal" else None,
    )


def test_builtin_bootstrap_is_idempotent_and_keeps_existing_models(model_env, model_db):
    """启动只登记一个内置模型、切换默认，不删除旧平台或个人模型。"""
    model_db.add_all([_legacy_profile(), _legacy_profile("personal", "personal")])
    model_db.add(Setting(key="agent_profile_id", value="legacy"))
    model_db.commit()

    assert bootstrap_platform_model(model_db)
    assert bootstrap_platform_model(model_db)
    assert model_db.query(ProtocolProfile).count() == 3
    builtin = model_db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID)
    assert builtin.encrypted_key is None
    assert builtin.visibility == "platform" and builtin.owner_id is None
    assert builtin.usages == ["agent"]
    assert model_db.get(Setting, "agent_profile_id").value == PLATFORM_MODEL_PROFILE_ID
    assert not model_env.exists()  # 引导过程绝不写模型环境文件。


def test_builtin_is_available_to_agent_using_environment(model_env, model_db):
    """默认模型的 Agent 解析与 CRUD 读取使用同一套服务器配置。"""
    bootstrap_platform_model(model_db)
    snapshot, window = authorized_profile(model_db, {})
    assert snapshot.profile_id == PLATFORM_MODEL_PROFILE_ID
    assert snapshot.config.base_url == _URL
    assert snapshot.config.model == _MODEL
    assert snapshot.config.api_key == _SECRET
    assert window == 200000


def test_incomplete_builtin_does_not_replace_existing_default(model_env, model_db, monkeypatch):
    """缺任一项时不假装模型可用，仍保留旧默认设置。"""
    monkeypatch.setenv("PLATFORM_MODEL_API_KEY", "")
    model_db.add(Setting(key="agent_profile_id", value="legacy"))
    model_db.commit()
    assert not bootstrap_platform_model(model_db)
    assert model_db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID) is None
    assert model_db.get(Setting, "agent_profile_id").value == "legacy"


def test_builtin_file_values_override_process_including_empty_key(model_env):
    """文件清空 Key 时不能再偷偷回退旧进程凭据。"""
    model_env.write_text(
        "PLATFORM_MODEL_BASE_URL=https://file.unit.invalid/v1\n"
        "PLATFORM_MODEL_ID=file-model\nPLATFORM_MODEL_API_KEY=\n", encoding="utf-8",
    )
    values = read_profile_env(PLATFORM_MODEL_PROFILE_ID)
    assert values.base_url == "https://file.unit.invalid/v1"
    assert values.model == "file-model"
    assert values.api_key is None
    assert not platform_model_ready(values)


@pytest.mark.parametrize("url,ready", [
    (_URL, True), ("https://models.unit.invalid/v1/chat/completions?route=a", True),
    ("file:///etc/passwd", False), ("https://models.unit.invalid:bad/v1", False),
    ("https://user:password@models.unit.invalid/v1", False), ("https://[invalid", False),
])
def test_builtin_validates_url_without_network(url, ready):
    """登记只做本地地址校验，非法输入不触发网络请求或返回凭据。"""
    values = platform_model_values_from({}, {
        "PLATFORM_MODEL_BASE_URL": url, "PLATFORM_MODEL_API_KEY": _SECRET, "PLATFORM_MODEL_ID": _MODEL,
    })
    assert platform_model_ready(values) is ready
    assert _SECRET not in repr(values)


def test_builtin_output_is_readonly_and_never_contains_key(model_client, model_db, model_env, monkeypatch):
    """详情/列表只回显 Key 存在与否；读取内置模型不迁移或写文件。"""
    bootstrap_platform_model(model_db)
    monkeypatch.setattr(profiles, "write_profile_env", lambda *a, **kw: pytest.fail("内置模型不能迁移到页面环境变量"))
    response = model_client.get(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}")
    assert response.status_code == 200
    body = response.json()
    assert body["is_builtin"] and body["has_api_key"] and not body["can_manage"]
    assert _SECRET not in response.text and "api_key" not in body
    listed = model_client.get("/api/profiles").json()
    assert listed["items"][0]["is_builtin"]
    assert _SECRET not in json.dumps(listed)
    assert not model_env.exists()
    builtin = model_db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID)
    assert can_view_profile(builtin, SimpleNamespace(id="other", role="member"))
    assert not can_manage_profile(builtin, _USER)


@pytest.mark.parametrize("method,path,body", [
    ("put", "", {"model": "replacement"}),
    ("put", "", {"reasoning_template_id": "no-reasoning-v1"}),
    ("delete", "", None),
    ("post", "/probe-update", {"base_url": _URL, "model": _MODEL, "reasoning_template_id": "no-reasoning-v1"}),
])
def test_builtin_mutations_denied_before_write_or_probe(model_client, model_db, monkeypatch, method, path, body):
    """包括管理员在内，更新/删除/探测更新均在网络与环境写入前拒绝。"""
    bootstrap_platform_model(model_db)
    monkeypatch.setattr(profiles, "_probe_model_config", lambda *a, **kw: pytest.fail("只读模型不能探测更新"))
    monkeypatch.setattr(profiles, "write_profile_env", lambda *a, **kw: pytest.fail("只读模型不能写环境"))
    response = model_client.request(method, f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}{path}", json=body)
    assert response.status_code == 403
    assert response.json()["code"] == "DENIED"


def test_removed_builtin_config_never_uses_legacy_key(model_env, model_db, monkeypatch):
    """移除专用变量后，不回退数据库里上次的地址或页面 LLM_* 别名。"""
    bootstrap_platform_model(model_db)
    builtin = model_db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID)
    for key in ("PLATFORM_MODEL_BASE_URL", "PLATFORM_MODEL_ID", "PLATFORM_MODEL_API_KEY"):
        monkeypatch.setenv(key, "")
    model_env.write_text(f"OPENAI_BASE_URL={_URL}\nLLM_MODEL=old\nLLM_API_KEY=unit-legacy-secret\n", encoding="utf-8")
    assert profiles._profile_connection(builtin, allow_global_alias=True) == ("", "", None)
    with pytest.raises(AppError) as caught:
        authorized_profile(model_db, {})
    assert caught.value.code == ErrorCode.VALIDATION


@pytest.mark.parametrize("role", ["admin", "member"])
def test_three_field_create_is_personal_and_empty_edit_key_is_preserved(model_client, model_db, model_env, role):
    """管理员和成员的三字段新增均默认个人归属，同源编辑空 Key 不清空旧凭据。"""
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(**{**vars(_USER), "role": role})
    model_env.write_text("LLM_API_KEY=unit-global-unchanged\n", encoding="utf-8")
    response = model_client.post("/api/profiles", json={
        "base_url": _URL, "api_key": "unit-personal-key", "model": "my-model",
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "my-model" and body["protocol"] == "openai_chat"
    assert body["usages"] == ["agent"] and body["visibility"] == "personal"
    assert body["owner_id"] == _USER.id and body["can_manage"] and not body["is_builtin"]
    assert "unit-personal-key" not in response.text
    assert model_db.get(ProtocolProfile, body["id"]).encrypted_key is None
    snapshot, _window = authorized_profile(model_db, {"profile_id": body["id"]})
    assert snapshot.config.model == "my-model"
    assert snapshot.config.api_key == "unit-personal-key"
    updated = model_client.put(f"/api/profiles/{body['id']}", json={"model": "my-model-v2", "api_key": ""})
    assert updated.status_code == 200, updated.text
    assert updated.json()["has_api_key"]
    assert read_profile_env(body["id"]).api_key == "unit-personal-key"
    assert "LLM_API_KEY=unit-global-unchanged" in model_env.read_text(encoding="utf-8")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="other", role="member")
    assert model_client.get(f"/api/profiles/{body['id']}").status_code == 404


@pytest.mark.parametrize("visibility", ["personal", "platform"])
def test_discovery_does_not_borrow_another_profiles_key(model_env, model_db, monkeypatch, visibility):
    """同一个网关也不能按 URL 扫描另一个成员的密钥，内置 Key 只属于内置 ID。"""
    profile = _legacy_profile("without-key", visibility)
    model_db.add(profile)
    model_db.commit()
    model_env.write_text(f"AI_PROFILE_OTHER_BASE_URL={_URL}\nAI_PROFILE_OTHER_API_KEY=unit-other-secret\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(profiles, "fetch_remote_models", lambda **kw: seen.append(kw) or [])
    profiles.get_profile_models(profile.id, model_db, _USER)
    assert seen[0]["api_key"] is None
    assert profiles._profile_connection(profile)[2] is None


@pytest.mark.parametrize("profile_id", ["legacy", None])
def test_configured_builtin_default_cannot_be_replaced(model_client, model_db, profile_id):
    """完整内置配置下，设置页不能换成旧模型或清空平台默认。"""
    model_db.add(_legacy_profile())
    model_db.commit()
    bootstrap_platform_model(model_db)
    response = model_client.put("/api/admin/settings", json={"agent_profile_id": profile_id})
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION"
    assert model_db.get(Setting, "agent_profile_id").value == PLATFORM_MODEL_PROFILE_ID


def test_retaining_builtin_default_does_not_write_aliases(model_client, model_db, monkeypatch):
    """提交已有内置默认 ID 不会把服务器凭据复制进页面可写的别名。"""
    from app.routers import admin

    bootstrap_platform_model(model_db)
    monkeypatch.setattr(admin, "write_profile_env", lambda *a, **kw: pytest.fail("内置默认不能写全局别名"))
    response = model_client.put("/api/admin/settings", json={"agent_profile_id": PLATFORM_MODEL_PROFILE_ID})
    assert response.status_code == 200
