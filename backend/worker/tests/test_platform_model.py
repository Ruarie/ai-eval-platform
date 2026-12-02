"""Worker 内置模型读取回归：共享服务器变量，不借用旧档案或全局 Key。"""

from types import SimpleNamespace

from shared.profile_env import PLATFORM_MODEL_PROFILE_ID

from app import profile_env


def test_worker_builtin_uses_dedicated_environment(tmp_path, monkeypatch):
    """Worker 与 API 使用同一份受控文件，完整端点与专用 Key 原样读取。"""
    path = tmp_path / "profiles.env"
    path.write_text(
        "PLATFORM_MODEL_BASE_URL=https://worker.unit.invalid/v1/chat/completions\n"
        "PLATFORM_MODEL_ID=unit-chat\nPLATFORM_MODEL_API_KEY=unit-builtin-key\n"
        "LLM_API_KEY=unit-legacy-key\nLLM_MODEL=wrong-model\n", encoding="utf-8",
    )
    monkeypatch.setenv("PROFILE_ENV_FILE", str(path))
    monkeypatch.setenv("PLATFORM_MODEL_API_KEY", "unit-stale-process-key")
    profile = SimpleNamespace(id=PLATFORM_MODEL_PROFILE_ID, protocol="openai_chat", encrypted_key="never-decrypt")

    def reject_decryption(*_args):
        """内置模型不应到达历史密文解密分支。"""
        raise AssertionError("内置模型不能解密旧密钥")

    monkeypatch.setattr(profile_env, "decrypt_secret", reject_decryption)
    assert profile_env.read_profile_env(profile.id).full_url
    assert profile_env.profile_connection(profile, allow_global_alias=True) == (
        "https://worker.unit.invalid/v1/chat/completions", "unit-chat", "unit-builtin-key",
    )


def test_worker_missing_builtin_key_does_not_fallback(tmp_path, monkeypatch):
    """显式清空专用 Key 时不得回退进程环境、历史密文或全局别名。"""
    path = tmp_path / "profiles.env"
    path.write_text(
        "PLATFORM_MODEL_API_KEY=\nPLATFORM_MODEL_BASE_URL=https://worker.unit.invalid/v1\n"
        "PLATFORM_MODEL_ID=unit-chat\nLLM_API_KEY=unit-legacy-key\n", encoding="utf-8",
    )
    monkeypatch.setenv("PROFILE_ENV_FILE", str(path))
    monkeypatch.setenv("PLATFORM_MODEL_API_KEY", "unit-stale-key")
    profile = SimpleNamespace(id=PLATFORM_MODEL_PROFILE_ID, protocol="openai_chat", encrypted_key="never-decrypt")
    assert profile_env.profile_connection(profile, allow_global_alias=True)[2] is None


def test_worker_personal_model_never_inherits_builtin_credentials(tmp_path, monkeypatch):
    """个人模型即使与内置模型同源，也只能读取自己的环境变量。"""
    monkeypatch.setenv("PROFILE_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.setenv("PLATFORM_MODEL_BASE_URL", "https://worker.unit.invalid/v1")
    monkeypatch.setenv("PLATFORM_MODEL_ID", "builtin-chat")
    monkeypatch.setenv("PLATFORM_MODEL_API_KEY", "unit-builtin-key")
    profile = SimpleNamespace(id="personal", protocol="openai_chat", encrypted_key=None,
                              base_url="https://worker.unit.invalid/v1", model="personal-chat")
    assert profile_env.profile_connection(profile) == (profile.base_url, "personal-chat", None)
