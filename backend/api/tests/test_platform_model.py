"""环境内置模型与三字段个人模型回归；仅使用临时文件、SQLite 和虚构凭据。"""

import json
from contextlib import contextmanager, nullcontext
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


def test_custom_headers_are_write_only_and_reach_authorized_snapshot(model_client, model_db):
    """自定义请求头值不回显，但会写入受控环境文件并进入模型调用配置快照。"""
    response = model_client.post("/api/profiles", json={
        "base_url": _URL, "api_key": "unit-header-key", "model": "my-header-model",
        "custom_headers": {"X-Tenant-Id": "team-a"},
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["custom_header_names"] == ["X-Tenant-Id"]
    assert "team-a" not in response.text
    profile_id = body["id"]
    assert read_profile_env(profile_id).custom_headers == {"X-Tenant-Id": "team-a"}
    snapshot, _window = authorized_profile(model_db, {"profile_id": profile_id})
    assert snapshot.config.custom_headers == {"X-Tenant-Id": "team-a"}

    updated = model_client.put(f"/api/profiles/{profile_id}", json={"custom_headers": {"X-Tenant-Id": "team-b"}})
    assert updated.status_code == 200, updated.text
    assert updated.json()["custom_header_names"] == ["X-Tenant-Id"]
    assert "team-b" not in updated.text
    assert read_profile_env(profile_id).custom_headers == {"X-Tenant-Id": "team-b"}

    cleared = model_client.put(f"/api/profiles/{profile_id}", json={"custom_headers": {}})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["custom_header_names"] == []
    assert read_profile_env(profile_id).custom_headers == {}

    invalid = model_client.put(f"/api/profiles/{profile_id}", json={"custom_headers": {"Host": "evil.example"}})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "VALIDATION"


@pytest.mark.parametrize("visibility", ["personal", "platform"])
def test_discovery_does_not_borrow_another_profiles_key(model_env, model_db, monkeypatch, visibility):
    """同一个网关也不能按 URL 扫描另一个成员的密钥，内置 Key 只属于内置 ID。"""
    profile = _legacy_profile("without-key", visibility)
    model_db.add(profile)
    model_db.commit()
    model_env.write_text(f"AI_PROFILE_OTHER_BASE_URL={_URL}\nAI_PROFILE_OTHER_API_KEY=unit-other-secret\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(profiles, "fetch_remote_models", lambda **kw: seen.append(kw) or [])
    # 目录请求已接入同步模型并发闸门；单元测试隔离查库读取名额的部分。
    monkeypatch.setattr(profiles, "_model_call_slot", nullcontext)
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


@pytest.mark.parametrize("method,path,body", [
    ("post", f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/check", None),
    ("get", f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/models", None),
    ("post", "/api/profiles/models", {"profile_id": PLATFORM_MODEL_PROFILE_ID}),
    ("post", "/api/profiles/fetch-models", {"profile_id": PLATFORM_MODEL_PROFILE_ID}),
])
def test_member_cannot_run_diagnostics_on_platform_profile(
    model_client, model_db, model_env, monkeypatch, method, path, body
):
    """普通成员对平台模型发起探活/拉目录返回 403，且不读连接、不占名额、不出站。"""
    bootstrap_platform_model(model_db)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="unit-member", username="unit-member", role="member", disabled=False
    )
    monkeypatch.setattr(profiles, "_profile_connection", lambda *a, **k: pytest.fail("越权请求不能读取协议档连接"))
    monkeypatch.setattr(profiles, "_model_call_slot", lambda: pytest.fail("越权请求不能占用模型名额"))
    monkeypatch.setattr(profiles, "check_model_connection", lambda *a, **k: pytest.fail("越权请求不能探活"))
    monkeypatch.setattr(profiles, "fetch_remote_models", lambda **k: pytest.fail("越权请求不能拉取模型目录"))

    response = model_client.request(method, path, json=body)
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "DENIED"


def test_owner_and_admin_can_use_diagnostics_while_other_member_sees_not_found(
    model_client, model_db, model_env, monkeypatch
):
    """属主/管理员可探活和拉目录，其他成员对个人模型按不存在处理；自带 Key 仍放行。"""
    bootstrap_platform_model(model_db)
    seen: list[tuple[str, str]] = []
    member = SimpleNamespace(id="unit-user", username="unit-user", role="member", disabled=False)
    other = SimpleNamespace(id="unit-other", username="unit-other", role="member", disabled=False)
    monkeypatch.setattr(profiles, "_validate_profile_url", lambda *a, **k: None)
    monkeypatch.setattr(profiles, "_model_call_slot", nullcontext)
    monkeypatch.setattr(
        profiles, "check_model_connection",
        lambda config: seen.append(("check", config.model)) or {"ok": True, "latency_ms": 1, "model": config.model},
    )
    monkeypatch.setattr(
        profiles, "fetch_remote_models",
        lambda **kw: seen.append(("models", kw["base_url"])) or ["m1"],
    )

    # 成员创建个人模型后，属主本人可以探活与拉取模型目录。
    app.dependency_overrides[get_current_user] = lambda: member
    created = model_client.post("/api/profiles", json={
        "base_url": _URL, "api_key": "unit-personal-key", "model": "my-model",
    })
    assert created.status_code == 201, created.text
    personal_id = created.json()["id"]
    checked = model_client.post(f"/api/profiles/{personal_id}/check")
    assert checked.status_code == 200, checked.text
    listed = model_client.get(f"/api/profiles/{personal_id}/models")
    assert listed.status_code == 200 and listed.json()["models"] == ["m1"]

    # 未指定 profile_id 时成员自带 Key/地址的目录请求仍允许。
    direct = model_client.post("/api/profiles/models", json={
        "base_url": _URL, "api_key": "unit-own-key", "protocol": "openai_chat",
    })
    assert direct.status_code == 200, direct.text

    # 其他成员对个人模型四类诊断入口均按不存在处理，且不产生出站调用。
    app.dependency_overrides[get_current_user] = lambda: other
    before_other = len(seen)
    assert model_client.post(f"/api/profiles/{personal_id}/check").status_code == 404
    assert model_client.get(f"/api/profiles/{personal_id}/models").status_code == 404
    assert model_client.post("/api/profiles/models", json={"profile_id": personal_id}).status_code == 404
    assert model_client.post("/api/profiles/fetch-models", json={"profile_id": personal_id}).status_code == 404
    assert len(seen) == before_other

    # Admin 只能读取他人个人模型的归属/模型元数据，不读取端点、Key 状态或触发探活。
    other_admin = SimpleNamespace(
        id="unit-admin", username="unit-admin", role="admin", disabled=False
    )
    app.dependency_overrides[get_current_user] = lambda: other_admin
    before_admin = len(seen)
    metadata = model_client.get(f"/api/profiles/{personal_id}")
    assert metadata.status_code == 200, metadata.text
    item = metadata.json()
    assert item["owner_username"] == "unit-user"
    assert item["model"] == "my-model"
    assert item["visibility"] == "personal"
    assert item["base_url"] == ""
    assert item["has_api_key"] is False
    assert item["can_use"] is False
    assert item["can_check"] is False
    assert item["can_manage"] is False
    listed_admin = model_client.get("/api/profiles").json()["items"]
    listed_item = next(row for row in listed_admin if row["id"] == personal_id)
    assert listed_item["base_url"] == "" and listed_item["has_api_key"] is False
    assert model_client.post(f"/api/profiles/{personal_id}/check").status_code == 403
    assert len(seen) == before_admin

    # 管理员可探活内置平台模型并拉取目录；内置档仍不可改删。
    app.dependency_overrides[get_current_user] = lambda: _USER
    assert model_client.post(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/check").status_code == 200
    assert model_client.get(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/models").status_code == 200
    assert any(kind == "check" and model == _MODEL for kind, model in seen)


def test_profile_diagnostics_acquire_and_release_model_slot(model_client, model_db, model_env, monkeypatch):
    """探活在真实出站阶段占用并发名额，上游异常时同样释放名额。"""
    bootstrap_platform_model(model_db)
    events: list[str] = []

    @contextmanager
    def fake_slot():
        """记录名额占用与释放顺序。"""
        events.append("enter")
        try:
            yield
        finally:
            events.append("exit")

    monkeypatch.setattr(profiles, "_model_call_slot", fake_slot)
    monkeypatch.setattr(profiles, "_validate_profile_url", lambda *a, **k: None)
    monkeypatch.setattr(
        profiles, "check_model_connection",
        lambda config: {"ok": True, "latency_ms": 1, "model": config.model},
    )

    response = model_client.post(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/check")
    assert response.status_code == 200, response.text
    assert events == ["enter", "exit"]

    events.clear()

    def boom(_config):
        """模拟上游调用抛出非业务异常。"""
        raise RuntimeError("upstream crash")

    monkeypatch.setattr(profiles, "check_model_connection", boom)
    builtin = model_db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID)
    with pytest.raises(RuntimeError):
        profiles.check_profile(builtin.id, model_db, _USER)
    assert events == ["enter", "exit"]


def test_profile_diagnostics_return_429_when_slots_exhausted_before_outbound(
    model_client, model_db, model_env, monkeypatch
):
    """并发名额耗尽时探活返回 429 且不出站；越权请求仍先返回 403 而非 429。"""
    from app import llm_client

    bootstrap_platform_model(model_db)
    monkeypatch.setattr(profiles, "_validate_profile_url", lambda *a, **k: None)
    monkeypatch.setattr(profiles, "check_model_connection", lambda *a, **k: pytest.fail("无名额不应发起探活"))
    monkeypatch.setattr(profiles, "fetch_remote_models", lambda **k: pytest.fail("无名额不应拉取模型目录"))
    monkeypatch.setattr(llm_client, "inflight_model_call_limit", lambda: 0)
    monkeypatch.setattr(llm_client, "_SYNC_MODEL_WAIT_S", 0.01)

    response = model_client.post(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/check")
    assert response.status_code == 429, response.text
    assert response.json()["code"] == "RATE_LIMITED"

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="unit-member", role="member", disabled=False
    )
    member_response = model_client.post(f"/api/profiles/{PLATFORM_MODEL_PROFILE_ID}/check")
    assert member_response.status_code == 403, member_response.text
    assert member_response.json()["code"] == "DENIED"


@pytest.mark.parametrize("field", [
    "name", "protocol", "base_url", "model", "usages",
    "context_window", "max_output_tokens", "tool_call_mode",
])
def test_profile_update_rejects_null_required_fields(
    model_client, model_db, model_env, monkeypatch, field
):
    """必填字段显式传 null 返回 400 VALIDATION，不写环境文件也不改数据库。"""
    monkeypatch.setattr(profiles, "_validate_profile_url", lambda *a, **k: None)
    created = model_client.post("/api/profiles", json={
        "base_url": _URL, "api_key": "unit-personal-key", "model": "my-model",
    })
    assert created.status_code == 201, created.text
    profile_id = created.json()["id"]
    columns = ("name", "protocol", "base_url", "model", "usages", "context_window",
               "max_output_tokens", "tool_call_mode", "updated_at")
    before = {column: getattr(model_db.get(ProtocolProfile, profile_id), column) for column in columns}
    env_before = model_env.read_text(encoding="utf-8")
    audit_before = model_db.query(AuditLog).count()
    monkeypatch.setattr(profiles, "write_profile_env", lambda *a, **kw: pytest.fail("非法更新不应写环境文件"))

    response = model_client.put(f"/api/profiles/{profile_id}", json={field: None})
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "VALIDATION"

    model_db.expire_all()
    after = {column: getattr(model_db.get(ProtocolProfile, profile_id), column) for column in columns}
    assert after == before
    assert model_env.read_text(encoding="utf-8") == env_before
    assert model_db.query(AuditLog).count() == audit_before


def test_profile_update_keeps_optional_null_fields_compatible(
    model_client, model_db, model_env, monkeypatch
):
    """清空思考模板、Anthropic 版本、空 Key 与辅助端点仍保持原有 200 语义。"""
    monkeypatch.setattr(profiles, "_validate_profile_url", lambda *a, **k: None)
    created = model_client.post("/api/profiles", json={
        "base_url": _URL, "api_key": "unit-personal-key", "model": "my-model",
    })
    assert created.status_code == 201, created.text
    profile_id = created.json()["id"]

    response = model_client.put(f"/api/profiles/{profile_id}", json={
        "reasoning_template_id": None,
        "anthropic_version": None,
        "api_key": "",
        "full_url": None,
        "embedding_base_url": None,
        "embedding_model": None,
        "reranker_base_url": None,
        "reranker_model": None,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["has_api_key"]
    assert body["reasoning_template_id"] is None and body["anthropic_version"] is None
    assert read_profile_env(profile_id).api_key == "unit-personal-key"
