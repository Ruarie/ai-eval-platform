"""Worker 后台思考参数必须进入真实请求体，并由任务快照一路传到协议层。"""

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from shared.reasoning_templates import get_template

from app import case_ai, protocol, testcase
from app.models import CaseSet, ProtocolProfile, Setting, Task, utcnow


def probe(template_id, efforts):
    """只构造当前版本已验证回执，不读取生产配置。"""
    return {"status": "passed", "template_id": template_id,
            "template_version": get_template(template_id).version, "supported_efforts": efforts}


@pytest.mark.parametrize("protocol_name,model,template_id,efforts,expected,token_key,budget", [
    ("openai_chat", "hy4", "newapi-chat-effort-v1", ["off", "high"], {"reasoning_effort": "none"}, "max_tokens", 8192),
    ("openai_chat", "hy4", "newapi-chat-effort-v1", ["high", "medium"], {"reasoning_effort": "medium"}, "max_tokens", 16384),
    ("openai_responses", "hy4", "newapi-responses-effort-v1", ["off", "high"], {"reasoning": {"effort": "none"}}, "max_output_tokens", 8192),
    ("openai_chat", "gpt-5.4", "openai-reasoning-effort-v1", ["off", "high"], {"reasoning_effort": "none"}, "max_completion_tokens", 8192),
    ("anthropic_messages", "claude-opus-4-6", "anthropic-adaptive-effort-v1", ["off", "high"], {"thinking": {"type": "disabled"}}, "max_tokens", 8192),
    ("anthropic_messages", "claude-opus-4-6", "anthropic-adaptive-effort-v1", ["low", "high"], {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}}, "max_tokens", 16384),
    ("anthropic_messages", "hy4", "newapi-messages-budget-v1", ["low", "high"], {"thinking": {"type": "enabled", "budget_tokens": 1638}}, "max_tokens", 8192),
    ("openai_chat", "gemini-3-pro", "google-gemini-level-v1", ["low", "high"], {"extra_body": {"google": {"thinking_config": {"thinking_level": "low", "include_thoughts": True}}}}, "max_tokens", 16384),
    ("openai_chat", "minimax-m2", "minimax-m2-fixed-v1", ["high"], {"reasoning_split": True}, "max_tokens", 16384),
])
def test_worker_background_reasoning_wire(monkeypatch, protocol_name, model, template_id, efforts, expected, token_key, budget):
    """后台关闭档及不能关闭模型的低档/预算都按已验证模板生成。"""
    captured = []

    def post(_url, body, _headers, _timeout):
        """只替换网络请求，不跳过参数组装。"""
        captured.append(body)
        return {"choices": [{"message": {"content": "完成"}}], "content": [{"type": "text", "text": "完成"}],
                "status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "完成"}]}]}

    monkeypatch.setattr(protocol, "_post_json", post)
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai" if model.startswith("gemini") else "https://unit.invalid"
    result = protocol.call_protocol(protocol=protocol_name, base_url=base_url, model=model,
                                    api_key="unit-key", messages=[], max_tokens=8192,
                                    reasoning_template_id=template_id, reasoning_probe=probe(template_id, efforts))
    assert result.text == "完成" and len(captured) == 1
    body = captured[0]
    assert body[token_key] == budget and "temperature" not in body
    assert all(body.get(key) == value for key, value in expected.items())
    assert "omit_temperature" not in body and "max_tokens_parameter" not in body
    if protocol_name == "openai_responses":
        assert "reasoning_effort" not in body and "max_tokens" not in body
    if token_key == "max_completion_tokens":
        assert "max_tokens" not in body


@pytest.mark.parametrize("invalid", [None, {}, {"status": "failed"},
    {"status": "passed", "template_id": "newapi-chat-effort-v1", "template_version": 0, "supported_efforts": ["off"]},
])
def test_worker_rejects_invalid_probe_before_network(monkeypatch, invalid):
    """失效配置必须返回 VALIDATION，不能悄悄重走只思考无正文的旧请求。"""
    def reject_network(*_args):
        """任何网络调用都说明模板门禁被绕过。"""
        pytest.fail("失效探测不得调用模型")

    monkeypatch.setattr(protocol, "_post_json", reject_network)
    with pytest.raises(protocol.ProtocolCallError) as error:
        protocol.call_protocol(protocol="openai_chat", base_url="https://unit.invalid", model="hy4", api_key="unit-key",
                               messages=[], reasoning_template_id="newapi-chat-effort-v1", reasoning_probe=invalid)
    assert error.value.code == "VALIDATION"


def test_worker_snapshot_and_caller_preserve_reasoning_and_scope(monkeypatch):
    """页面生成/对比/评审的调用闭包使用独立探测快照，并保留个人凭据边界。"""
    template_id = "newapi-chat-effort-v1"
    original = SimpleNamespace(id="personal", name="本人模型", model="hy4", protocol="openai_chat", anthropic_version=None,
                               visibility="personal", base_url="https://unit.invalid", encrypted_key=None,
                               reasoning_template_id=template_id, reasoning_probe=probe(template_id, ["off", "high"]))
    snapshot = case_ai._snapshot(original)
    aliases, captured = [], []

    def connection(_profile, *, allow_global_alias):
        """捕获别名开关，无真实连接参数。"""
        aliases.append(allow_global_alias)
        return "https://unit.invalid", "hy4", "unit-key"

    monkeypatch.setattr(case_ai, "profile_connection", connection)
    monkeypatch.setattr(case_ai, "read_profile_env", lambda _id: SimpleNamespace(full_url=True))
    monkeypatch.setattr(case_ai, "call_protocol", lambda **kwargs: captured.append(kwargs))
    caller = case_ai._caller(snapshot)
    original.reasoning_probe["supported_efforts"].clear()
    snapshot.reasoning_probe["supported_efforts"].clear()
    caller("生成用例", "需求", max_tokens=8192)
    assert aliases == [False] and captured[0]["full_url"] is True
    assert captured[0]["reasoning_template_id"] == template_id
    assert captured[0]["reasoning_probe"]["supported_efforts"] == ["off", "high"]


def test_task_executor_uses_selected_model_and_verified_off(worker_db_factory, monkeypatch):
    """真实任务执行器固化模板传参，不因 effort 模式改用另一个模型。"""
    template_id = "newapi-chat-effort-v1"
    with worker_db_factory() as db:
        db.add_all([
            ProtocolProfile(id="selected", name="本人 hy4", protocol="openai_chat", model="hy4", base_url="https://unit.invalid",
                            usages=["agent"], visibility="personal", owner_id="owner", reasoning_template_id=template_id,
                            reasoning_probe=probe(template_id, ["off", "high"])),
            ProtocolProfile(id="default", name="默认", protocol="openai_chat", model="unit", base_url="https://unit.invalid"),
            Setting(key="agent_profile_id", value="default"),
            Task(id="task", kind="testcase", status="running", created_by="owner", claimed_by_worker_id="worker",
                 claim_expires_at=utcnow() + timedelta(minutes=1), config={"profile_ids": ["selected"],
                 "case_source": {"text": "FR-301 登录成功后进入工作台 P0"}, "max_count": 1, "strategy_weights": {"positive": 100}}),
        ])
        db.commit()
    captured, aliases = [], []

    def connection(profile, *, allow_global_alias):
        """只应读取用户在任务中选定的模型。"""
        assert profile.id == "selected"
        aliases.append(allow_global_alias)
        return "https://unit.invalid", "hy4", "unit-key"

    def post(_url, body, _headers, _timeout):
        """返回一条完整功能测试，真实协议层必须发送关闭思考参数。"""
        captured.append(body)
        output = [{"name": "FR-301 登录进入工作台", "feature_point": "FR-301 登录", "strategy": "正向", "priority": "HX",
                   "steps": "1. 填写正确账号\n2. 提交登录", "expected": "进入工作台且显示本人账号"}]
        return {"choices": [{"message": {"content": json.dumps(output, ensure_ascii=False)}, "finish_reason": "stop"}]}

    monkeypatch.setattr(testcase, "profile_connection", connection)
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    monkeypatch.setattr(protocol, "_post_json", post)
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        assert db.query(CaseSet).one().generated_count == 1
    assert aliases == [False] and len(captured) == 1
    assert captured[0]["model"] == "hy4" and captured[0]["reasoning_effort"] == "none"
    assert "temperature" not in captured[0]
