"""协议档多模型端点配置的输入校验测试。"""

import pytest
from pydantic import ValidationError

from app.schemas import ProfileCreate, ProfileUpdate


def test_profile_create_accepts_only_three_connection_fields():
    """URL、Key、Model ID 足够，协议/名称/用途自动补齐。"""
    profile = ProfileCreate(base_url="https://models.unit.invalid/v1", api_key="unit-only", model="my-model")
    assert profile.name == "my-model"
    assert profile.protocol == "openai_chat" and profile.usages == ["agent"]
    assert profile.reasoning_template_id is None


def test_model_id_can_be_longer_than_generated_display_name():
    """自动名称按原有 128 字上限截断，不截断实际请求的模型标识。"""
    profile = ProfileCreate(base_url="https://models.unit.invalid", model="m" * 256)
    assert profile.name == "m" * 128
    assert profile.model == "m" * 256


@pytest.mark.parametrize("field", ["base_url", "model"])
def test_three_fields_reject_whitespace_only_required_values(field):
    """不把只有空白的连接字段登记为可用模型。"""
    values = {"base_url": "https://models.unit.invalid", "model": "unit"}
    values[field] = "  "
    with pytest.raises(ValidationError):
        ProfileCreate(**values)


def test_profile_url_rejects_link_local_metadata_target():
    """协议档保存/探测前无条件拒绝云元数据等链路本地地址。"""
    from app.errors import AppError
    from app.routers.profiles import _validate_profile_url

    with pytest.raises(AppError) as caught:
        _validate_profile_url("http://169.254.169.254/v1", "openai_chat", False)
    assert caught.value.code.value == "VALIDATION"


def test_profile_create_accepts_embedding_and_reranker_configs():
    """创建请求应同时接受 Embedding 与 Reranker 的三元连接参数。"""
    profile = ProfileCreate(
        name="rag-profile",
        protocol="openai_chat",
        base_url="https://chat.example.test/v1",
        model="chat-model",
        api_key="chat-secret",
        embedding_base_url="https://embed.example.test/v1",
        embedding_model="embed-model",
        embedding_api_key="embed-secret",
        reranker_base_url="https://rerank.example.test/v1",
        reranker_model="rerank-model",
        reranker_api_key="rerank-secret",
    )

    assert str(profile.embedding_base_url).rstrip("/") == "https://embed.example.test/v1"
    assert profile.embedding_model == "embed-model"
    assert str(profile.reranker_base_url).rstrip("/") == "https://rerank.example.test/v1"
    assert profile.reranker_model == "rerank-model"


def test_profile_update_keeps_endpoint_configs_optional():
    """更新请求可以只修改主模型，不能强制要求附加模型配置。"""
    profile = ProfileUpdate(model="chat-model-v2")

    assert profile.model == "chat-model-v2"
    assert profile.embedding_model is None
    assert profile.reranker_model is None


def test_profile_tool_call_mode_defaults_to_native_and_allows_legacy():
    """协议档默认原生 ToolCall；不支持工具调用的模型可显式切回受控 JSON 回退。"""
    profile = ProfileCreate(
        name="native-agent",
        protocol="openai_chat",
        base_url="https://gateway.example.test/v1",
        model="native-model",
    )
    assert profile.tool_call_mode == "native"
    assert ProfileUpdate(tool_call_mode="legacy").tool_call_mode == "legacy"
    with pytest.raises(ValidationError):
        ProfileUpdate(tool_call_mode="auto")
