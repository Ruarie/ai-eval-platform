"""外部 Chat 知识库的响应解析与错误归一。"""

import json
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from app.errors import AppError, ErrorCode
from app.external_chat import ask_external_chat, parse_external_chat_response


def _payload(message: dict) -> dict:
    return {"choices": [{"message": message}]}


def test_parse_contexts_objects_and_ignores_plain_context_when_array_present():
    answer, items = parse_external_chat_response(
        _payload({
            "content": "三个工作日到账",
            "context": "这条不该被采用",
            "contexts": [
                {"id": "doc-1#c01", "doc_id": "doc-1", "doc_name": "手册", "text": "退款三个工作日"},
                "纯文本上下文",
                {"text": ""},
            ],
        }),
        limit=5,
    )
    assert answer == "三个工作日到账"
    assert [item["chunk_id"] for item in items] == ["doc-1#c01", "c02"]
    assert items[0]["doc_id"] == "doc-1"
    assert items[0]["doc_name"] == "手册"
    assert items[1]["text"] == "纯文本上下文"


def test_parse_falls_back_to_context_string():
    answer, items = parse_external_chat_response(
        _payload({"content": [{"type": "text", "text": "答案"}], "context": "整段上下文"}),
        limit=5,
    )
    assert answer == "答案"
    assert items == [{
        "chunk_id": "context",
        "doc_id": None,
        "doc_name": "",
        "text": "整段上下文",
        "similarity": None,
    }]


def test_parse_limits_context_rows():
    answer, items = parse_external_chat_response(
        _payload({"content": "答案", "contexts": [f"第{index}条" for index in range(4)]}),
        limit=2,
    )
    assert answer == "答案"
    assert len(items) == 2


def test_parse_rejects_missing_choices():
    with pytest.raises(ValueError):
        parse_external_chat_response({"choices": []}, limit=5)


def test_ask_rejects_non_http_before_network(monkeypatch):
    def fail_open(*_args, **_kwargs):
        raise AssertionError("非法地址不应发出请求")

    monkeypatch.setattr("app.external_chat.open_no_redirect", fail_open)
    with pytest.raises(AppError) as caught:
        ask_external_chat("file:///tmp/rag", "m", "secret", "问题")
    assert caught.value.code == ErrorCode.VALIDATION


def test_ask_hides_upstream_body(monkeypatch):
    def fail_open(*_args, **_kwargs):
        raise HTTPError(
            "https://rag.example/v1/chat/completions",
            502,
            "bad",
            hdrs=None,
            fp=BytesIO(b"secret-body"),
        )

    monkeypatch.setattr("app.external_chat.open_no_redirect", fail_open)
    with pytest.raises(AppError) as caught:
        ask_external_chat("https://rag.example/v1", "m", "secret", "问题")
    assert caught.value.code == ErrorCode.UPSTREAM
    assert "secret" not in caught.value.message


def test_ask_reads_contexts_from_response(monkeypatch):
    class _Response:
        def read(self, _limit):
            return json.dumps(_payload({
                "content": "到账说明",
                "contexts": [{"id": "a", "text": "三个工作日"}],
            })).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.external_chat.open_no_redirect", lambda *_args, **_kwargs: _Response())
    answer, items = ask_external_chat("https://rag.example/v1", "m", "secret", "退款多久")
    assert answer == "到账说明"
    assert items[0]["text"] == "三个工作日"


def test_ask_maps_timeout(monkeypatch):
    def fail_open(*_args, **_kwargs):
        raise URLError(TimeoutError())

    monkeypatch.setattr("app.external_chat.open_no_redirect", fail_open)
    with pytest.raises(AppError) as caught:
        ask_external_chat("https://rag.example", "m", "secret", "问题")
    assert caught.value.code == ErrorCode.TIMEOUT


def test_ask_rejects_link_local_and_redirects_are_not_followed(monkeypatch):
    """外部问答拒绝链路本地目标，且安全 opener 不跟随重定向泄露凭据。"""
    from urllib.request import Request

    from shared.safe_http import NoRedirectHandler, assert_not_link_local

    with pytest.raises(ValueError):
        assert_not_link_local("169.254.169.254")
    with pytest.raises(AppError) as caught:
        ask_external_chat("http://169.254.169.254", "m", "secret", "问题")
    assert caught.value.code == ErrorCode.VALIDATION
    handler = NoRedirectHandler()
    assert handler.redirect_request(
        Request("https://rag.example/v1/chat/completions"), None, 302, "Found", {},
        "http://169.254.169.254/latest/meta-data/",
    ) is None
