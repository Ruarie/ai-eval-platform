"""Worker 两类协议调用器的协议地址规范化回归测试。"""

import pytest

from app import protocol


def test_post_json_rejects_oversized_response(monkeypatch):
    """超大响应必须在读入内存前被拒绝，避免打爆 Worker 容器。"""
    class _Response:
        def __init__(self) -> None:
            self.sent = False

        def read1(self, _size: int) -> bytes:
            if self.sent:
                return b""
            self.sent = True
            return b"x" * (protocol._MAX_RESPONSE_BYTES + 1)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(protocol, "open_no_redirect", lambda _request, timeout: _Response())
    with pytest.raises(protocol.ProtocolCallError, match="响应体超过上限"):
        protocol._post_json("https://unit.invalid", {}, {}, 5)


def test_responses_worker_wire_usage_and_failure(monkeypatch):
    """评测发送 Responses 字段，记录真实用量，拒绝 HTTP 200 的截断输出。"""
    captured = []
    payload = {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "output_text", "text": "完成"}]}],
        "usage": {"input_tokens": 12, "output_tokens": 8,
                  "output_tokens_details": {"reasoning_tokens": 3}}}

    def post(url, body, headers, timeout_s):
        """替换外部网络，保留协议请求和响应解析。"""
        captured.append((url, body, headers))
        return payload

    monkeypatch.setattr(protocol, "_post_json", post)
    args = dict(protocol="openai_responses", base_url="https://unit.invalid/v1/responses",
                model="gpt-5.4", api_key="unit", system="简短回答", messages=[{"role": "user", "content": "问"}])
    result = protocol.call_protocol(**args)
    assert result.text == "完成" and result.usage["total_tokens"] == 20
    assert result.usage["reasoning_tokens"] == 3
    url, body, headers = captured[0]
    assert url == args["base_url"]
    assert body["input"] == args["messages"] and body["instructions"] == args["system"]
    assert body["max_output_tokens"] == 1024 and body["store"] is False
    assert "temperature" not in body and "messages" not in body
    assert headers["Authorization"] == "Bearer unit"
    payload["status"] = "incomplete"
    with pytest.raises(protocol.ProtocolCallError, match="UPSTREAM"):
        protocol.call_protocol(**args)


@pytest.mark.parametrize("kind", ["openai_chat", "anthropic_messages"])
def test_full_endpoint_is_used_unchanged(monkeypatch, kind):
    """Worker 完整 URL 与 API 行为一致，不追加资源后缀。"""
    from app import protocol

    captured = []

    def post(url, body, headers, timeout_s):
        """记录最终 URL，使用固定协议响应。"""
        captured.append(url)
        return {"choices": [{"message": {"content": "ok"}}],
                "content": [{"type": "text", "text": "ok"}]}

    monkeypatch.setattr(protocol, "_post_json", post)
    url = "https://unit.invalid/run/?region=cn"
    protocol.call_protocol(protocol=kind, base_url=url, full_url=True,
                           model="unit", api_key="unit", messages=[])
    assert captured == [url]


def test_worker_call_protocol_applies_custom_headers(monkeypatch):
    """Worker 协议调用必须携带已保存的自定义请求头，同时保留协议默认头。"""
    captured = []

    def post(url, body, headers, timeout_s):
        captured.append(headers)
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(protocol, "_post_json", post)
    result = protocol.call_protocol(
        protocol="openai_chat",
        base_url="https://unit.invalid/v1",
        model="unit",
        api_key="unit-key",
        messages=[{"role": "user", "content": "hi"}],
        custom_headers={"X-Tenant-Id": "team-a"},
    )
    assert result.text == "ok"
    assert captured[0]["Authorization"] == "Bearer unit-key"
    assert captured[0]["X-Tenant-Id"] == "team-a"

    with pytest.raises(protocol.ProtocolCallError, match="不允许自定义"):
        protocol.call_protocol(
            protocol="openai_chat",
            base_url="https://unit.invalid/v1",
            model="unit",
            api_key="unit-key",
            messages=[],
            custom_headers={"Host": "evil.example"},
        )


@pytest.mark.parametrize(
    "protocol_name,payload,endpoint",
    [
        ("openai_chat", {"choices": [{"message": {"content": "ok"}}]}, "/v1/chat/completions"),
        (
            "anthropic_messages",
            {"content": [{"type": "text", "text": "ok"}]},
            "/v1/messages",
        ),
    ],
)
@pytest.mark.parametrize("suffix", ["/v1", "/v1/"])
def test_worker_protocol_url_accepts_optional_v1_suffix(monkeypatch, protocol_name, payload, endpoint, suffix):
    """真实评测调用与 API 侧一致，不会将 ``/v1`` 重复拼接。"""
    seen: dict[str, str] = {}

    def fake_post(url, body, headers, timeout_s):
        seen["url"] = url
        return payload

    monkeypatch.setattr(protocol, "_post_json", fake_post)
    protocol.call_protocol(
        protocol=protocol_name,
        base_url=f"https://upstream.example.com{suffix}",
        model="test-model",
        api_key="sk-test",
        messages=[{"role": "user", "content": "ping"}],
    )

    assert seen["url"] == f"https://upstream.example.com{endpoint}"


def test_worker_protocol_disables_thinking_on_aliyun_maas(monkeypatch):
    """阿里云 MaaS 网关的推理模型默认输出 thinking 块，小预算下正文为空；
    与 xiaomimimo 一致，显式关闭思考保证评测与裁判能拿到 text 正文。"""
    seen: dict = {}

    def fake_post(url, body, headers, timeout_s):
        seen["body"] = body
        return {"content": [{"type": "text", "text": "ok"}]}

    monkeypatch.setattr(protocol, "_post_json", fake_post)
    protocol.call_protocol(
        protocol="anthropic_messages",
        base_url="https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic",
        model="glm-5.2",
        api_key="sk-test",
        messages=[{"role": "user", "content": "ping"}],
    )
    assert seen["body"]["thinking"] == {"type": "disabled"}


def test_call_protocol_normalizes_finish_reason(monkeypatch):
    """截断要能从结果上判断，否则只能报「输出无法解析」。"""
    payloads = {
        "openai_chat": {"choices": [{"message": {"content": "半截"}, "finish_reason": "length"}]},
        "anthropic_messages": {"content": [{"type": "text", "text": "半截"}], "stop_reason": "max_tokens"},
    }
    for protocol_name, payload in payloads.items():
        monkeypatch.setattr(protocol, "_post_json", lambda *a, _payload=payload, **k: _payload)
        result = protocol.call_protocol(
            protocol=protocol_name, base_url="https://unit.invalid", model="m",
            api_key="k", messages=[{"role": "user", "content": "q"}],
        )
        assert result.finish_reason == "length"


def test_post_json_enforces_wall_clock_deadline(monkeypatch):
    """上游慢速吐字时 socket 超时永不触发；墙钟时限必须让调用按超时结束。"""
    clock = iter([0.0, 0.0, 5.0, 11.0, 11.0])

    class SlowResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read(self, _size):
            return b"{"

    monkeypatch.setattr(protocol, "open_no_redirect", lambda *_a, **_k: SlowResponse())
    monkeypatch.setattr(protocol.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError):
        protocol._post_json("https://unit.invalid", {}, {}, timeout_s=10.0)


def test_connection_reset_mid_body_is_upstream(monkeypatch):
    """响应体读到一半断开属于上游问题，不能变成 INTERNAL。"""
    from http.client import IncompleteRead

    def broken(*_args, **_kwargs):
        raise IncompleteRead(b"")

    monkeypatch.setattr(protocol, "_post_json", broken)
    with pytest.raises(protocol.ProtocolCallError) as error:
        protocol.call_protocol(protocol="openai_chat", base_url="https://unit.invalid",
                               model="unit", api_key="unit", messages=[])
    assert error.value.code == "UPSTREAM"


def test_call_protocol_rejects_link_local_endpoint_before_network(monkeypatch):
    """协议档端点指向云元数据/链路本地地址时在发请求前拒绝。"""
    def fail_post(*_args, **_kwargs):
        raise AssertionError("链路本地目标不应发起请求")

    monkeypatch.setattr(protocol, "_post_json", fail_post)
    with pytest.raises(protocol.ProtocolCallError) as error:
        protocol.call_protocol(protocol="openai_chat", base_url="http://169.254.169.254",
                               model="unit", api_key="unit", messages=[])
    assert error.value.code == "VALIDATION"


def test_worker_strict_ssrf_mode_rejects_private_and_honors_allowlist(monkeypatch):
    """与 API 相同的严格开关：Worker 拒绝回环/内网；白名单内主机放行到请求阶段。"""
    monkeypatch.setenv("MODEL_BLOCK_PRIVATE_ENDPOINTS", "true")
    monkeypatch.delenv("MODEL_ALLOWED_PRIVATE_HOSTS", raising=False)
    monkeypatch.setattr(
        protocol, "_post_json",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("内网目标不应发起请求")),
    )
    with pytest.raises(protocol.ProtocolCallError) as error:
        protocol.call_protocol(protocol="openai_chat", base_url="http://10.0.0.8:11434",
                               model="unit", api_key="unit", messages=[])
    assert error.value.code == "VALIDATION"

    monkeypatch.setenv("MODEL_ALLOWED_PRIVATE_HOSTS", "10.0.0.8")
    monkeypatch.setattr(
        protocol, "_post_json",
        lambda *_a, **_k: {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 1, "completion_tokens": 1}},
    )
    result = protocol.call_protocol(protocol="openai_chat", base_url="http://10.0.0.8:11434",
                                    model="unit", api_key="unit", messages=[])
    assert result.text == "ok"
