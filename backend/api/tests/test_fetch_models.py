"""模型目录探测端点与统一适配单测。"""

import json
from unittest.mock import patch
from urllib.error import HTTPError

from app.adapters import fetch_remote_models


class _Response:
    """分块响应替身：模拟 HTTPResponse.read1 且支持 with 上下文。"""

    def __init__(self, payload: bytes) -> None:
        """保存待返回的一次完整响应体。"""
        self._chunks = [payload] if payload else []

    def __enter__(self) -> "_Response":
        """进入 with 上下文。"""
        return self

    def __exit__(self, *_args) -> bool:
        """退出时不吞异常。"""
        return False

    def read1(self, _size: int = -1) -> bytes:
        """单次返回下一块数据，读完返回空字节。"""
        return self._chunks.pop(0) if self._chunks else b""


def _response(payload: dict) -> _Response:
    """把 JSON 字典包装为响应替身。"""
    return _Response(json.dumps(payload).encode("utf-8"))


def test_fetch_remote_models_openai_format():
    """测试解析标准 OpenAI /v1/models 格式。"""
    mock_data = {
        "data": [
            {"id": "gpt-4o", "owned_by": "openai"},
            {"id": "mimo-v2.5-pro", "owned_by": "xiaomi"},
        ]
    }
    mock_resp = _response(mock_data)

    with patch("app.adapters_models.urlopen", return_value=mock_resp):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
        )
        assert len(models) == 2
        assert models[0]["id"] == "gpt-4o"
        assert models[1]["id"] == "mimo-v2.5-pro"


def test_fetch_remote_models_preserves_cursorapi_parameters():
    """CursorAPI 模型目录的参数维度必须原样交给前端构造模型规格。"""
    mock_data = {
        "data": [
            {
                "id": "grok-4.6",
                "display_name": "Cursor Grok 4.6",
                "owned_by": "cursorapi",
                "parameters": [
                    {"id": "effort", "values": ["Low", "Medium", "High"]},
                    {"id": "fast", "values": ["false", "true"]},
                ],
            }
        ]
    }
    mock_resp = _response(mock_data)

    with patch("app.adapters_models.urlopen", return_value=mock_resp):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://cursorapi.example.com/v1",
            api_key="sk-test",
        )

    assert models == [
        {
            "id": "grok-4.6",
            "name": "Cursor Grok 4.6",
            "owned_by": "cursorapi",
            "parameters": [
                {"id": "effort", "values": ["Low", "Medium", "High"]},
                {"id": "fast", "values": ["false", "true"]},
            ],
        }
    ]


def test_fetch_remote_models_ollama_format():
    """测试解析 Ollama /api/tags 格式。"""
    mock_data = {
        "models": [
            {"name": "llama3:latest"},
            {"name": "qwen2.5:7b"},
        ]
    }
    mock_resp = _response(mock_data)

    with patch("app.adapters_models.urlopen", return_value=mock_resp):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="http://localhost:11434",
        )
        assert len(models) == 2
        assert models[0]["id"] == "llama3:latest"
        assert models[1]["id"] == "qwen2.5:7b"


def test_fetch_remote_models_anthropic_format():
    """测试解析真实 Anthropic /v1/models 格式（含 display_name 与 id）。"""
    mock_data = {
        "data": [
            {
                "type": "model",
                "id": "claude-3-7-sonnet-20250219",
                "display_name": "Claude 3.7 Sonnet",
                "created_at": "2025-02-19T00:00:00Z",
            },
            {
                "type": "model",
                "id": "claude-3-5-haiku-20241022",
                "display_name": "Claude 3.5 Haiku",
                "created_at": "2024-10-22T00:00:00Z",
            },
        ],
        "has_more": False,
    }
    mock_resp = _response(mock_data)

    with patch("app.adapters_models.urlopen", return_value=mock_resp):
        models = fetch_remote_models(
            protocol="anthropic_messages",
            base_url="https://api.anthropic.com",
            api_key="sk-ant-test",
        )
        assert len(models) == 2
        assert models[0]["id"] == "claude-3-5-haiku-20241022"
        assert models[0]["name"] == "Claude 3.5 Haiku"
        assert models[0]["owned_by"] == "anthropic"
        assert models[1]["id"] == "claude-3-7-sonnet-20250219"
        assert models[1]["name"] == "Claude 3.7 Sonnet"
        assert models[1]["owned_by"] == "anthropic"


def test_fetch_remote_models_error_raising():
    """测试当端点网络或服务异常时抛出 AppError 而非假数据。"""
    import pytest

    from app.errors import AppError, ErrorCode

    with patch("app.adapters_models.urlopen", side_effect=Exception("connection refused")):
        with pytest.raises(AppError) as exc_info:
            fetch_remote_models(
                protocol="anthropic_messages",
                base_url="https://api.anthropic.com",
                api_key="sk-ant-test",
            )
        assert exc_info.value.code == ErrorCode.UPSTREAM


def test_service_base_url_suffix_stripping():
    """测试 _service_base_url 智能剥离 /v1/models、/models、/chat/completions 等后缀。"""
    from app.adapters import _service_base_url

    assert _service_base_url("https://api.anthropic.com/v1/models") == "https://api.anthropic.com"
    assert _service_base_url("https://api.anthropic.com/v1/models/") == "https://api.anthropic.com"
    assert _service_base_url("https://api.anthropic.com/models") == "https://api.anthropic.com"
    assert _service_base_url("https://api.anthropic.com/v1/messages") == "https://api.anthropic.com"
    assert _service_base_url("https://api.openai.com/v1/chat/completions") == "https://api.openai.com"
    assert _service_base_url("https://api.openai.com/v1/models") == "https://api.openai.com"
    assert _service_base_url("https://api.openai.com/v1") == "https://api.openai.com"
    assert _service_base_url("https://dashscope.aliyuncs.com/compatible-mode/v1") == "https://dashscope.aliyuncs.com/compatible-mode"
    # DeepSeek 官方 Anthropic 兼容端点：子路径必须保留，仅剥离端点级后缀
    assert _service_base_url("https://api.deepseek.com/anthropic") == "https://api.deepseek.com/anthropic"
    assert _service_base_url("https://api.deepseek.com/anthropic/v1/messages") == "https://api.deepseek.com/anthropic"


def test_anthropic_model_list_roots():
    """测试 Anthropic 子路径网关的宿主根候选推导（DeepSeek / 智谱形态）。"""
    from app.adapters import _anthropic_model_list_roots

    assert _anthropic_model_list_roots("https://api.deepseek.com/anthropic") == [
        "https://api.deepseek.com"
    ]
    assert _anthropic_model_list_roots("https://open.bigmodel.cn/api/anthropic") == [
        "https://open.bigmodel.cn/api",
        "https://open.bigmodel.cn",
    ]
    # 已是宿主根时不产生额外候选
    assert _anthropic_model_list_roots("https://api.anthropic.com") == []


def test_model_list_candidates_version_segment_and_compat_suffixes():
    """版本段候选优先命中正确路径，Anthropic 子路径可回退宿主根。"""
    from app.adapters_models import _model_list_candidates

    zhipu = _model_list_candidates(
        "openai_chat", "https://open.bigmodel.cn/api/coding/paas/v4"
    )
    assert zhipu[:2] == [
        "https://open.bigmodel.cn/api/coding/paas/v4/models",
        "https://open.bigmodel.cn/api/coding/paas/v4/v1/models",
    ]

    deepseek = _model_list_candidates(
        "anthropic_messages", "https://api.deepseek.com/anthropic"
    )
    assert deepseek[0] == "https://api.deepseek.com/anthropic/v1/models"
    assert "https://api.deepseek.com/v1/models" in deepseek

    zhipu_anthropic = _model_list_candidates(
        "anthropic_messages", "https://open.bigmodel.cn/api/anthropic"
    )
    assert "https://open.bigmodel.cn/v1/models" in zhipu_anthropic
    assert "https://open.bigmodel.cn/models" in zhipu_anthropic


def test_model_list_candidates_models_url_override_is_exact():
    """显式目录地址只返回自身，不再追加猜测候选。"""
    from app.adapters_models import _model_list_candidates

    override = " https://api.example.com/custom/models?pageSize=1000 "
    assert _model_list_candidates(
        "openai_chat", "https://api.example.com/v1", override
    ) == ["https://api.example.com/custom/models?pageSize=1000"]


def test_fetch_remote_models_exact_models_url_override():
    """传入 models_url 时只请求覆盖地址，并由调用方完成同源/SSRF 校验。"""
    seen: list[str] = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        return _response({"data": [{"id": "custom-chat"}]})

    with patch("app.adapters_models.urlopen", side_effect=fake_urlopen):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://api.example.com/v1",
            api_key="sk-test",
            models_url="https://api.example.com/custom/models?pageSize=1000",
        )

    assert [m["id"] for m in models] == ["custom-chat"]
    assert seen == ["https://api.example.com/custom/models?pageSize=1000"]


def test_fetch_remote_models_deepseek_anthropic_subpath_fallback():
    """Anthropic 子路径无模型列表时，回退宿主根 /v1/models 获取（DeepSeek /anthropic 场景）。"""
    mock_data = {
        "data": [
            {"id": "deepseek-v4-pro", "owned_by": "deepseek"},
            {"id": "deepseek-v4-flash", "owned_by": "deepseek"},
        ]
    }
    seen: list[str] = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        if "/anthropic" in req.full_url:
            raise HTTPError(url=req.full_url, code=404, msg="Not Found", hdrs={}, fp=None)
        return _response(mock_data)

    with patch("app.adapters_models.urlopen", side_effect=fake_urlopen):
        models = fetch_remote_models(
            protocol="anthropic_messages",
            base_url="https://api.deepseek.com/anthropic",
            api_key="sk-ds-test",
        )

    assert {m["id"] for m in models} == {"deepseek-v4-pro", "deepseek-v4-flash"}
    # 子路径候选失败后必须尝试宿主根
    assert any(url.endswith("/anthropic/v1/models") for url in seen)
    assert "https://api.deepseek.com/v1/models" in seen


def test_fetch_remote_models_aliyun_maas_anthropic_uses_compatible_catalog():
    """阿里云 MaaS / Token Plan 的 Anthropic 网关回退到同源 compatible-mode 模型目录。"""
    mock_data = {
        "data": [
            {"id": "qwen3.8-max", "owned_by": "system"},
            {"id": "qwen3.8-flash", "owned_by": "system"},
        ]
    }
    seen: list[str] = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        if req.full_url.endswith("/compatible-mode/v1/models"):
            return _response(mock_data)
        raise HTTPError(url=req.full_url, code=404, msg="Not Found", hdrs={}, fp=None)

    base_url = "https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic"
    with patch("app.adapters_models.urlopen", side_effect=fake_urlopen):
        models = fetch_remote_models(
            protocol="anthropic_messages",
            base_url=base_url,
            api_key="sk-sp-test",
        )

    assert [m["id"] for m in models] == ["qwen3.8-flash", "qwen3.8-max"]
    # 先尝试 Anthropic 子路径，全部 404 后才回退同源兼容目录；不跨源转发凭据。
    assert seen[0] == f"{base_url}/v1/models"
    assert seen[-1] == "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/models"


def test_fetch_remote_models_non_aliyun_host_has_no_compatible_catalog_fallback():
    """兼容目录回退只针对阿里云模型网关，其他厂商不得被多打同源路径。"""
    from app.adapters_models import _aliyun_anthropic_catalog_url

    assert _aliyun_anthropic_catalog_url("https://api.deepseek.com/anthropic") is None
    assert _aliyun_anthropic_catalog_url("https://dashscope.aliyuncs.com/apps/anthropic") == (
        "https://dashscope.aliyuncs.com/compatible-mode/v1/models"
    )
    assert _aliyun_anthropic_catalog_url("https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic") == (
        "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/models"
    )
    for host in (
        "token-plan.maas.qianwenaiapi.com",
        "token-plan.maas.qwencloudapi.com",
        "ap-southeast-1.maas.qwencloudapi.com",
        "coding.dashscope.aliyuncs.com",
    ):
        assert _aliyun_anthropic_catalog_url(f"https://{host}/apps/anthropic") == (
            f"https://{host}/compatible-mode/v1/models"
        )


def test_fetch_remote_models_codex_slug_and_gemini_prefix_formats():
    """Codex models[].slug、Gemini models/<id> 与 Ollama name 均能解析。"""
    mock_data = {
        "models": [
            {"slug": "deepseek-v4-pro", "display_name": "DeepSeek V4 Pro"},
            {"id": "fallback-id", "name": "Fallback Name"},
            {"name": "models/gemini-2.5-flash"},
            {"name": "llama3:latest"},
        ]
    }

    with patch("app.adapters_models.urlopen", return_value=_response(mock_data)):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://gateway.example.com/v1",
            api_key="sk-test",
        )

    assert [m["id"] for m in models] == [
        "deepseek-v4-pro",
        "fallback-id",
        "gemini-2.5-flash",
        "llama3:latest",
    ]
    by_id = {m["id"]: m for m in models}
    assert by_id["deepseek-v4-pro"]["name"] == "DeepSeek V4 Pro"
    assert by_id["gemini-2.5-flash"]["name"] == "gemini-2.5-flash"


def test_fetch_remote_models_filters_newapi_non_chat_models():
    """new-api 声明主类型为图片/视频/向量/重排时默认过滤，可显式保留。"""
    mock_data = {
        "data": [
            {"id": "deepseek-flash", "supported_endpoint_types": ["openai"]},
            {"id": "gemini-image", "supported_endpoint_types": ["image-generation", "gemini"]},
            {"id": "dreamina-video", "supported_endpoint_types": ["openai-video"]},
            {"id": "text-embedding-3-small", "supported_endpoint_types": ["embeddings"]},
            {"id": "jina-rerank", "supported_endpoint_types": ["jina-rerank"]},
            {"id": "claude-sonnet", "supported_endpoint_types": ["anthropic", "openai"]},
            {"id": "odd-shape", "supported_endpoint_types": "image-generation"},
            {"id": "empty-types", "supported_endpoint_types": []},
            {"id": "unknown-type", "supported_endpoint_types": ["future-type"]},
        ]
    }

    with patch("app.adapters_models.urlopen", return_value=_response(mock_data)):
        default_models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://newapi.example.com/v1",
            api_key="sk-test",
        )
    assert [m["id"] for m in default_models] == [
        "claude-sonnet",
        "deepseek-flash",
        "empty-types",
        "odd-shape",
        "unknown-type",
    ]

    with patch("app.adapters_models.urlopen", return_value=_response(mock_data)):
        all_models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://newapi.example.com/v1",
            api_key="sk-test",
            include_non_chat_models=True,
        )
    assert len(all_models) == len(mock_data["data"])


def test_fetch_remote_models_all_filtered_returns_empty_catalog():
    """目录全部由非对话模型组成时返回空列表，交给前端提示手工输入。"""
    mock_data = {
        "data": [
            {"id": "text-embedding-3-small", "supported_endpoint_types": ["embeddings"]},
        ]
    }
    with patch("app.adapters_models.urlopen", return_value=_response(mock_data)):
        models = fetch_remote_models(
            protocol="openai_chat",
            base_url="https://newapi.example.com/v1",
            api_key="sk-test",
        )
    assert models == []


def test_fetch_remote_models_fails_fast_on_non_fallback_http_status():
    """429/5xx 等真实上游错误立即暴露，不能继续尝试并被 404 覆盖。"""
    import pytest

    from app.errors import AppError, ErrorCode

    seen: list[str] = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        raise HTTPError(url=req.full_url, code=502, msg="Bad Gateway", hdrs={}, fp=None)

    with patch("app.adapters_models.urlopen", side_effect=fake_urlopen):
        with pytest.raises(AppError) as exc_info:
            fetch_remote_models(
                protocol="openai_chat",
                base_url="https://api.example.com/v1",
                api_key="sk-test",
            )
    assert exc_info.value.code == ErrorCode.UPSTREAM
    assert len(seen) == 1


def test_fetch_remote_models_404_not_found():
    """测试当端点返回 404 时抛出 NOT_FOUND 并附带友好提示。"""
    from urllib.error import HTTPError

    import pytest

    from app.errors import AppError, ErrorCode

    err = HTTPError(url="https://api.example.com/v1/models", code=404, msg="Not Found", hdrs={}, fp=None)
    with patch("app.adapters_models.urlopen", side_effect=err):
        with pytest.raises(AppError) as exc_info:
            fetch_remote_models(
                protocol="openai_chat",
                base_url="https://api.example.com/v1/models",
                api_key="sk-test",
            )
        assert exc_info.value.code == ErrorCode.NOT_FOUND
        assert "404" in exc_info.value.message


def test_redirect_handler_revalidates_redirect_target():
    """重定向不能绕过端点校验跳往元数据/内网地址。"""
    from urllib.request import Request

    import pytest

    from app.adapters_models import _ValidatedRedirectHandler
    from app.errors import AppError, ErrorCode

    checked = []

    def validate(target: str) -> None:
        """记录重定向目标，模拟链路本地拦截。"""
        checked.append(target)
        if "169.254.169.254" in target:
            raise AppError(ErrorCode.VALIDATION, "禁止访问链路本地/元数据地址")

    handler = _ValidatedRedirectHandler(validate)
    request = Request("https://public.example/v1/models")
    # 跨源重定向（即使目标是元数据地址）直接在转发凭据前拒绝。
    with pytest.raises(AppError, match="跨源"):
        handler.redirect_request(
            request, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/"
        )
    # 同源重定向仍需重新执行链路本地/元数据校验。
    same_origin_request = Request("http://169.254.169.254/v1/models")
    with pytest.raises(AppError, match="链路本地"):
        handler.redirect_request(
            same_origin_request, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/"
        )
    assert checked == ["http://169.254.169.254/latest/meta-data/"]


def test_fetch_remote_models_rejects_oversized_response(monkeypatch):
    """模型目录响应超过上限即拒绝，不能无界读入内存。"""
    import pytest

    from app import adapters_models
    from app.errors import AppError, ErrorCode

    monkeypatch.setattr(adapters_models, "MAX_MODEL_LIST_BYTES", 32)
    payload = _Response(b'{"data":[{"id":"' + b"x" * 200 + b'"}]}')
    with patch("app.adapters_models.urlopen", return_value=payload):
        with pytest.raises(AppError) as exc_info:
            fetch_remote_models(protocol="openai_chat", base_url="https://api.example.com/v1")
    assert exc_info.value.code == ErrorCode.UPSTREAM


def test_fetch_remote_models_enforces_total_timeout():
    """慢速滴流也要受墙钟总时限约束并归为 TIMEOUT。"""
    import time

    import pytest

    from app.errors import AppError, ErrorCode

    class _SlowResponse(_Response):
        """读取时阻塞超过总时限，模拟慢速上游。"""

        def read1(self, _size: int = -1) -> bytes:
            """延迟返回数据，让下一轮截止检查触发超时。"""
            time.sleep(0.15)
            return super().read1(_size)

    with patch("app.adapters_models.urlopen", return_value=_SlowResponse(b'{"data":[]}')):
        with pytest.raises(AppError) as exc_info:
            fetch_remote_models(
                protocol="openai_chat",
                base_url="https://api.example.com/v1",
                total_timeout_s=0.01,
            )
    assert exc_info.value.code == ErrorCode.TIMEOUT


def test_resolve_env_api_key_for_url(tmp_path, monkeypatch):
    """测试根据 Base URL 与协议从 .env 解析 API Key。"""
    from app.profile_env import resolve_env_api_key_for_url, resolve_env_base_url

    env_file = tmp_path / ".env"
    env_file.write_text(
        'AI_PROFILE_MY_VENDOR_BASE_URL="https://my-vendor.example.com/v1"\n'
        'AI_PROFILE_MY_VENDOR_API_KEY="sk-vendor-12345"\n'
        'MIMO_API_KEY="mimo-token-abc"\n'
        'MIMO_BASE_URL="https://token-plan-cn.xiaomimimo.com"\n'
        'DEEPSEEK_API_KEY="deepseek-token-xyz"\n'
        'DEEPSEEK_BASE_URL="https://api.deepseek.com"\n'
        'OPENAI_BASE_URL="https://api.openai.com/v1"\n'
        'OPENAI_API_KEY="sk-openai-global"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("app.config.settings.profile_env_file", str(env_file))

    # 1. 匹配 profile Base URL
    key = resolve_env_api_key_for_url("https://my-vendor.example.com")
    assert key == "sk-vendor-12345"

    # 2. 匹配显式配置的 Xiaomi Mimo 端点，不再用域名子串猜测。
    key_mimo = resolve_env_api_key_for_url("https://token-plan-cn.xiaomimimo.com")
    assert key_mimo == "mimo-token-abc"

    # 3. 匹配显式配置的 DeepSeek 端点。
    key_ds = resolve_env_api_key_for_url("https://api.deepseek.com/v1")
    assert key_ds == "deepseek-token-xyz"

    # 4. 默认 Base URL
    base = resolve_env_base_url("openai_chat")
    assert base == "https://api.openai.com/v1"
