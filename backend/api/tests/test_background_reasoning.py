"""后台模型请求使用真实 SDK 序列化，验证模板字段确实到达 HTTP 正文。"""

import json
from types import SimpleNamespace

import httpx
import pytest
from anthropic import Anthropic
from openai import OpenAI
from shared.reasoning_templates import get_template

from app import adapters, llm_client, responses_adapter
from app.errors import AppError, ErrorCode
from app.routers.cases import _profile_snapshot


def probe(template_id, efforts):
    """创建当前模板的合成验证回执，不读取真实供应商配置。"""
    return {"status": "passed", "template_id": template_id,
            "template_version": get_template(template_id).version, "supported_efforts": efforts}


@pytest.fixture
def wire(monkeypatch):
    """替换 SDK 的 HTTP 传输，仍运行其正式参数序列化与扩展合并。"""
    captured = []

    def handle(request):
        """按协议返回完整的固定正文，记录最终网络层 JSON。"""
        captured.append(json.loads(request.content))
        if request.url.path.endswith("/responses"):
            body = {"id": "resp-unit", "object": "response", "status": "completed",
                    "output": [{"type": "message", "id": "msg-unit", "role": "assistant",
                                "status": "completed", "content": [{"type": "output_text", "text": "完成", "annotations": []}]}],
                    "usage": {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}}
        elif request.url.path.endswith("/messages"):
            body = {"id": "msg-unit", "type": "message", "role": "assistant", "model": "unit",
                    "content": [{"type": "text", "text": "完成"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 4, "output_tokens": 2}}
        else:
            body = {"id": "chat-unit", "object": "chat.completion", "created": 0, "model": "unit",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "完成"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}}
        return httpx.Response(200, json=body)

    def openai_client(**kwargs):
        """使用真实 OpenAI SDK，但仅连接进程内传输替身。"""
        return OpenAI(api_key="unit-key", base_url="https://unit.invalid/v1", max_retries=0,
                      http_client=httpx.Client(transport=httpx.MockTransport(handle)))

    def anthropic_client(**kwargs):
        """使用真实 Anthropic SDK，检查 output_config 扩展合并。"""
        return Anthropic(api_key="unit-key", base_url="https://unit.invalid", max_retries=0,
                         http_client=httpx.Client(transport=httpx.MockTransport(handle)))

    monkeypatch.setattr(adapters, "_openai_client", openai_client)
    monkeypatch.setattr(adapters, "_anthropic_client", anthropic_client)
    monkeypatch.setattr(responses_adapter, "_client", lambda *_a, **_k: openai_client())
    return captured


@pytest.mark.parametrize("protocol_name,model,template_id,efforts,expected,token_key,budget,omit_temperature", [
    ("openai_chat", "hy4", "newapi-chat-effort-v1", ["off", "high"], {"reasoning_effort": "none"}, "max_tokens", 4096, True),
    ("openai_chat", "hy4", "newapi-chat-effort-v1", ["high", "medium"], {"reasoning_effort": "medium"}, "max_tokens", 16384, True),
    ("openai_responses", "hy4", "newapi-responses-effort-v1", ["off", "high"], {"reasoning": {"effort": "none"}}, "max_output_tokens", 4096, True),
    ("openai_chat", "gpt-5.4", "openai-reasoning-effort-v1", ["off", "high"], {"reasoning_effort": "none"}, "max_completion_tokens", 4096, True),
    ("anthropic_messages", "claude-opus-4-6", "anthropic-adaptive-effort-v1", ["off", "high"], {"thinking": {"type": "disabled"}}, "max_tokens", 4096, True),
    ("anthropic_messages", "claude-opus-4-6", "anthropic-adaptive-effort-v1", ["low", "high"], {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}}, "max_tokens", 16384, True),
    ("anthropic_messages", "hy4", "newapi-messages-budget-v1", ["low", "high"], {"thinking": {"type": "enabled", "budget_tokens": 1024}}, "max_tokens", 4096, True),
    ("openai_chat", "gemini-3-pro", "google-gemini-level-v1", ["low", "high"], {"extra_body": {"google": {"thinking_config": {"thinking_level": "low", "include_thoughts": True}}}}, "max_tokens", 16384, True),
    ("openai_chat", "qwen3", "qwen-openai-thinking-budget-v1", ["off", "high"], {"enable_thinking": False}, "max_tokens", 4096, False),
    ("openai_chat", "unit", "newapi-no-reasoning-v1", ["off"], {}, "max_tokens", 4096, False),
])
def test_background_template_reaches_real_sdk_http(wire, protocol_name, model, template_id, efforts, expected, token_key, budget, omit_temperature):
    """关闭、最低档、预算和供应商扩展遵守模板，内部标记不得发往上游。"""
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai" if model.startswith("gemini") else "https://unit.invalid/v1"
    result = adapters.call_protocol(protocol=protocol_name, base_url=base_url, model=model, api_key="unit-key",
                                    messages=[{"role": "user", "content": "生成用例"}], max_tokens=4096,
                                    reasoning_template_id=template_id, reasoning_probe=probe(template_id, efforts))
    assert result.text == "完成" and len(wire) == 1
    body = wire[0]
    assert all(body.get(key) == value for key, value in expected.items())
    assert body[token_key] == budget
    assert ("temperature" not in body) == omit_temperature
    assert "omit_temperature" not in body and "max_tokens_parameter" not in body
    assert "reasoning_template_id" not in body and "reasoning_probe" not in body
    if protocol_name == "openai_responses":
        assert "reasoning_effort" not in body and "max_tokens" not in body
    if token_key == "max_completion_tokens":
        assert "max_tokens" not in body


@pytest.mark.parametrize("invalid", [None, {}, {"status": "failed"},
    {"status": "passed", "template_id": "newapi-chat-effort-v1", "template_version": 0, "supported_efforts": ["off"]},
    {"status": "passed", "template_id": "wrong", "template_version": 3, "supported_efforts": ["off"]},
])
def test_invalid_probe_is_rejected_before_http(wire, invalid):
    """缺失或过期验证不能被后台调用默默忽略。"""
    with pytest.raises(AppError) as error:
        adapters.call_protocol(protocol="openai_chat", base_url="https://unit.invalid", model="hy4",
                               api_key="unit-key", messages=[], reasoning_template_id="newapi-chat-effort-v1",
                               reasoning_probe=invalid)
    assert error.value.code == ErrorCode.VALIDATION and wire == []


def test_three_field_model_without_template_keeps_compatibility(wire):
    """普通三字段模型不强行添加思考方言或改变预算。"""
    adapters.call_protocol(protocol="openai_chat", base_url="https://unit.invalid", model="unit-model",
                           api_key="unit-key", messages=[], max_tokens=8192)
    assert wire[0]["max_tokens"] == 8192 and "reasoning_effort" not in wire[0]


def test_api_compare_snapshot_and_fill_preserve_probe_and_personal_scope(monkeypatch):
    """对比快照与同步补全均保留模板；重试不受原 ORM JSON 被修改影响。"""
    template_id = "newapi-chat-effort-v1"
    profile = SimpleNamespace(id="personal", name="本人模型", model="hy4", protocol="openai_chat",
                              base_url="https://unit.invalid", usages=["agent"], encrypted_key=None,
                              anthropic_version=None, visibility="personal", reasoning_template_id=template_id,
                              reasoning_probe=probe(template_id, ["off", "high"]))
    snapshot = _profile_snapshot(profile)
    profile.reasoning_probe["supported_efforts"].clear()
    assert snapshot.reasoning_probe["supported_efforts"] == ["off", "high"]
    aliases, calls = [], []

    def connection(_profile, *, allow_global_alias):
        """记录个人模型不得借用平台别名。"""
        aliases.append(allow_global_alias)
        return "https://unit.invalid", "hy4", "unit-key"

    def invoke(**kwargs):
        """截断重试仍使用同一份验证回执。"""
        calls.append(kwargs)
        snapshot.reasoning_probe["supported_efforts"].clear()
        return SimpleNamespace(text="完成", usage={}, finish_reason="length" if len(calls) == 1 else "stop")

    from app import profile_env
    monkeypatch.setattr(llm_client, "_profile_connection", connection)
    monkeypatch.setattr(profile_env, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    monkeypatch.setattr(llm_client, "call_protocol", invoke)
    assert llm_client.call_profile_model(snapshot, "生成用例", "需求", max_tokens=4096).text == "完成"
    assert aliases == [False] and len(calls) == 2
    assert all(call["reasoning_probe"]["supported_efforts"] == ["off", "high"] for call in calls)
    assert all(call["reasoning_template_id"] == template_id for call in calls)
