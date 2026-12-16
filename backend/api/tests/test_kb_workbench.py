"""知识库工作台 HTTP/ORM 与真实格式回归；只使用临时 SQLite 和内存上游。

不连接生产数据库、LightRAG 或真实模型。格式样例复用共享提取器已有的真实
ZIP/XML/PDF 构造器，验证本次上传路由确实使用解析结果而不是二进制解码。
"""

import io
import json
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
import shared.kb as retrieval
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.errors import AppError, ErrorCode
from app.external_chat import parse_external_chat_response
from app.main import app
from app.models import AuditLog, GoldQa, GoldQaItem, KbDocument, KnowledgeBase, User
from app.routers import kb as router
from tests.test_document_text import _docx, _pdf, _xlsx


@pytest.fixture
def kb_case(tmp_path, monkeypatch):
    """真实路由与独立最小表集合；所有上游调用均替换成内存结果。"""
    metadata = MetaData()
    for model in (User, KnowledgeBase, KbDocument, GoldQa, GoldQaItem, AuditLog):
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                column.type = Integer()
            column.foreign_keys.clear()
        table.constraints = {
            c for c in table.constraints if c.__class__.__name__ != "ForeignKeyConstraint"
        }
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        db.add(User(id="kb-unit-user", username="知识库隔离成员", password_hash="not-a-real-login", role="member"))
        db.add_all([
            KnowledgeBase(id="kb-a", name="知识库 A", kind="lightrag"),
            KnowledgeBase(id="kb-b", name="知识库 B", kind="lightrag"),
            KnowledgeBase(id="kb-external", name="外部库", kind="external_chat"),
        ])

    def database():
        """每个 HTTP 请求建立独立会话，不跨线程传递 ORM 对象。"""
        with factory() as db:
            yield db

    index_calls = []

    def index(kb_id, doc_id, filename, text):
        """记录交给索引的真实正文，只受理不执行模型。"""
        index_calls.append((kb_id, doc_id, filename, text))
        return {"accepted": True, "status": "indexing"}

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    monkeypatch.setattr(router, "index_document", index)
    monkeypatch.setattr(router, "_cached_statuses", lambda ids: {})
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: {"contexts": []})
    old_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="kb-unit-user", username="知识库隔离成员", role="member")
    client = TestClient(app)
    try:
        yield SimpleNamespace(client=client, factory=factory, index_calls=index_calls, root=tmp_path)
    finally:
        client.close()
        app.dependency_overrides = old_overrides
        engine.dispose()


def _gold(case, rows, kb_id="kb-a", name="已审核问答"):
    """用原上传端点创建参考集，测试不直接伪造 HTTP 的评估响应。"""
    response = case.client.post(f"/api/kb/{kb_id}/gold-qa", data={"name": name},
        files={"file": ("gold.json", json.dumps(rows, ensure_ascii=False).encode(), "application/json")})
    assert response.status_code == 201, response.text
    return response.json()


def _query(case, query="退款到账", kb_id="kb-a", **options):
    """查询只经过被替换的内存引擎，不调用真实模型。"""
    response = case.client.post(f"/api/kb/{kb_id}/query", json={"query": query, **options})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("filename,content,tail", [
    ("业务规则.DOCX", _docx(["需求概述", "FR-001 正常登录"], table=True), "FR-099 | 错误密码返回 403 | P0"),
    ("业务规则.xlsx", _xlsx(), "FR-200 上传过大返回 413 P0"),
    ("业务规则.xlsm", _xlsx(), "FR-200 上传过大返回 413 P0"),
    ("业务规则.pdf", _pdf(["FR-001 normal 200", "FR-099 negative 415"]), "FR-099 negative 415"),
    ("业务规则.md", "第一段\n末尾要求 403".encode(), "末尾要求 403"),
    ("业务规则.txt", "GBK 兼容正文".encode("gbk"), "GBK 兼容正文"),
])
def test_upload_parses_original_format_and_keeps_original(kb_case, filename, content, tail):
    """无扩展名存储路径不影响原始格式解析，入库/索引/预览都使用同一真实正文。"""
    response = kb_case.client.post("/api/kb/kb-a/documents", files={"file": (filename, content)})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "indexing" and body["failure_reason"] is None
    with kb_case.factory() as db:
        doc = db.get(KbDocument, body["doc_id"])
        assert tail in doc.text and doc.status == "indexing"
        assert Path(doc.storage_path).read_bytes() == content
        assert Path(doc.storage_path).suffix == ""
        assert kb_case.index_calls[0] == ("kb-a", doc.id, filename, doc.text)
    preview = kb_case.client.get(f"/api/kb/kb-a/documents/{body['doc_id']}/chunks", params={"chunk_size": 24000, "overlap": 0})
    assert preview.status_code == 200 and tail in preview.json()["items"][-1]["text"]


@pytest.mark.parametrize("filename,content,reason", [
    ("扫描.pdf", _pdf([""]), "OCR"),
    ("加密.pdf", _pdf(["PRIVATE"], encrypted=True), "加密"),
    ("损坏.docx", b"private-parser-body", "解析"),
    ("伪文本.txt", b"private\x00body", "正文"),
    ("旧版本.doc", b"private-parser-body", "不支持"),
    ("空白.md", b" \n\t", "正文"),
])
def test_upload_failure_is_explicit_preserves_original_without_index(kb_case, filename, content, reason):
    """解析失败有明确安全原因，原件与 failed 记录保留，不调用索引。"""
    response = kb_case.client.post("/api/kb/kb-a/documents", files={"file": (filename, content)})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "failed" and reason in body["failure_reason"]
    assert "private-parser-body" not in body["failure_reason"]
    assert kb_case.index_calls == []
    with kb_case.factory() as db:
        doc = db.get(KbDocument, body["doc_id"])
        assert doc.status == "failed" and doc.text == ""
        assert Path(doc.storage_path).read_bytes() == content
    listing = kb_case.client.get("/api/kb/kb-a/documents").json()
    assert listing["items"][0]["status"] == "failed"
    assert listing["items"][0]["failure_reason"] is None


def test_upload_index_rejection_has_safe_reason_not_success(kb_case, monkeypatch):
    """正文可读但索引拒绝受理仍为 failed，不用预览成功冒充索引成功。"""
    monkeypatch.setattr(router, "index_document", lambda *a: {"accepted": False, "status": "failed"})
    response = kb_case.client.post("/api/kb/kb-a/documents", files={"file": ("规则.md", "退款 3 天到账".encode())})
    assert response.status_code == 201
    assert response.json()["status"] == "failed" and "LightRAG" in response.json()["failure_reason"]
    with kb_case.factory() as db:
        doc = db.get(KbDocument, response.json()["doc_id"])
        assert doc.status == "failed" and "退款" in doc.text


@pytest.mark.parametrize("kb_id,content", [("kb-a", b""), ("kb-external", b"text")])
def test_empty_or_external_upload_rejected_before_persistence(kb_case, kb_id, content):
    """空文档和外部库上传不创建文件、记录或索引。"""
    response = kb_case.client.post(f"/api/kb/{kb_id}/documents", files={"file": ("规则.md", content)})
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION"
    with kb_case.factory() as db:
        assert db.query(KbDocument).count() == 0
    assert not (kb_case.root / "kb").exists() and kb_case.index_calls == []


def test_upload_byte_limit_is_not_silent_truncation(kb_case):
    """真实 20MiB+1 输入在保存前拒绝，不能只保存上限以内的前半包。"""
    response = kb_case.client.post("/api/kb/kb-a/documents", files={"file": ("规则.md", b"x" * (20 * 1024 * 1024 + 1))})
    assert response.status_code == 400 and "20MiB" in response.json()["message"]
    assert not (kb_case.root / "kb").exists() and kb_case.index_calls == []


def test_query_without_gold_is_unknown_not_zero(kb_case):
    """真实空召回来自 LightRAG，缺参考时所有指标未知，不发起本地兜底。"""
    body = _query(kb_case, "  退款到账  ")
    assert body["query"] == "退款到账" and body["items"] == []
    assert body["engine"] == "lightrag" and body["degraded"] is False
    assert body["evaluation"]["match"] == "none"
    assert body["metrics"] == dict.fromkeys(("hit_rate", "mrr", "recall", "contain"))


def test_query_real_zero_and_gold_identity_are_preserved(kb_case):
    """有完整参考但未命中才是零分，并暴露实际参考集/版本/问题而不是假统计。"""
    gold = _gold(kb_case, [{"question": "退款到账", "reference": "3 天到账", "expected_doc_ids": ["doc-a"]}])
    body = _query(kb_case)
    assert body["metrics"] == {"hit_rate": 0, "mrr": 0, "recall": 0, "contain": 0}
    basis = body["evaluation"]
    assert basis["match"] == "exact" and basis["gold_qa_id"] == gold["id"]
    assert basis["gold_qa_name"] == gold["name"] and basis["gold_qa_version"] == 1
    assert basis["question"] == "退款到账" and basis["reference"] == "3 天到账"


def test_query_metrics_use_actual_order_and_source_not_chunk_prefix(kb_case, monkeypatch):
    """期望文档在第二条召回时 MRR=0.5，切块 hash 不冒充来源文档。"""
    _gold(kb_case, [{"question": "退款到账", "reference": "3 天到账", "expected_doc_ids": ["doc-a", "doc-c"]}])
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: {"contexts": [
        {"id": "hash-b", "doc_id": "doc-b", "text": "无匹配"},
        {"id": "hash-a", "doc_id": "doc-a", "doc_name": "业务规则.md", "text": "3 天到账", "similarity": 0},
    ]})
    body = _query(kb_case)
    assert body["metrics"] == {"hit_rate": 1, "mrr": .5, "recall": .5, "contain": 1}
    assert [row["hit"] for row in body["items"]] == [False, True]
    assert body["items"][1]["doc_id"] == "doc-a" and body["items"][1]["similarity"] == 0


@pytest.mark.parametrize("reference,expected,unknown", [
    ("3 天到账", [], ("hit_rate", "mrr", "recall")),
    ("", ["doc-a"], ("contain",)),
])
def test_missing_metric_denominators_are_independent(kb_case, reference, expected, unknown):
    """缺期望文档和缺参考答案分别处理，不抹掉另一组真实零分。"""
    _gold(kb_case, [{"question": "退款到账", "reference": reference, "expected_doc_ids": expected}])
    body = _query(kb_case)
    for key in body["metrics"]:
        assert body["metrics"][key] is None if key in unknown else body["metrics"][key] == 0


def test_legacy_whitespace_reference_remains_unknown(kb_case):
    """历史空白参考不计算 contain，不把空白匹配当答案正确。"""
    gold = _gold(kb_case, [{"question": "退款到账", "expected_doc_ids": []}])
    with kb_case.factory.begin() as db:
        db.query(GoldQaItem).filter(GoldQaItem.gold_qa_id == gold["id"]).update({"reference": " \t\n "})
    body = _query(kb_case)
    assert body["evaluation"]["reference"] is None and body["metrics"]["contain"] is None


def test_gold_exact_priority_contains_and_ambiguity(kb_case):
    """精确匹配优先；多条不同参考不能任意挑选并给分。"""
    _gold(kb_case, [
        {"question": "退款到账", "reference": "3 天", "expected_doc_ids": ["doc-a"]},
        {"question": "退款到账时间", "reference": "7 天", "expected_doc_ids": ["doc-b"]},
    ])
    assert _query(kb_case)["evaluation"]["match"] == "exact"
    assert _query(kb_case, "请问退款到账时间是多久")["evaluation"]["match"] == "ambiguous"
    assert _query(kb_case, "时间")["evaluation"]["match"] == "contains"
    _gold(kb_case, [{"question": "退款到账", "reference": "7 天"}], name="第二套问答")
    body = _query(kb_case)
    assert body["evaluation"]["match"] == "ambiguous"
    assert all(value is None for value in body["metrics"].values())


def test_duplicate_equivalent_gold_and_other_library_do_not_create_ambiguity(kb_case):
    """相同依据可复用，其他库同问题不参与本库评分。"""
    for name in ("问答一", "问答二"):
        _gold(kb_case, [{"question": "退款到账", "reference": "3 天", "expected_doc_ids": ["b", "a", "a"]}], name=name)
    _gold(kb_case, [{"question": "退款到账", "reference": "不同规则"}], kb_id="kb-b")
    body = _query(kb_case)
    assert body["evaluation"]["match"] == "exact"
    assert body["evaluation"]["expected_doc_ids"] == ["b", "a"]


def test_real_local_fallback_is_labelled_and_library_scoped(kb_case, monkeypatch):
    """未配置引擎时实际执行本地 SQL/切块，不混入另一个库的同名文档。"""
    with kb_case.factory.begin() as db:
        for library in ("kb-a", "kb-b"):
            db.add(KbDocument(id=library + "-doc", kb_id=library, filename="同名.md", text="退款到账 3 天", status="indexed"))
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: None)
    body = _query(kb_case)
    assert body["engine"] == "local" and body["degraded"] is True
    assert body["items"] and {item["doc_id"] for item in body["items"]} == {"kb-a-doc"}


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 429])
def test_upstream_client_errors_fail_safely_without_local_fallback(kb_case, monkeypatch, status):
    """上游 4xx 不是不可达，错误映射安全 UPSTREAM 而不伪装检索成功。"""
    monkeypatch.setattr(retrieval, "_lightrag_base_url", lambda: "http://127.0.0.1:18999")
    monkeypatch.setattr(retrieval, "_lightrag_post", _REAL_POST)

    def rejected(*args, **kwargs):
        """只在内存抛 HTTPError，不向地址发送请求。"""
        raise urllib.error.HTTPError("http://127.0.0.1:18999/query", status, "private-error", {}, io.BytesIO(b"private-upstream-body"))

    monkeypatch.setattr(retrieval.urllib.request, "urlopen", rejected)
    response = kb_case.client.post("/api/kb/kb-a/query", json={"query": "退款到账"})
    assert response.status_code == 502 and response.json()["code"] == "UPSTREAM"
    assert "private" not in response.text


# 在夹具替换前保留生产函数，HTTP 故障测试仍实际经过共享客户端的错误映射。
_REAL_POST = retrieval._lightrag_post


@pytest.mark.parametrize("content", [b"null", b"{private-broken-json}", b"\xff"])
def test_actual_upstream_null_bad_json_or_encoding_is_safe_failure(kb_case, monkeypatch, content):
    """实际共享 HTTP 解码链路拒绝空 JSON 根及坏编码，不能用本地成功掩盖坏响应。"""
    monkeypatch.setattr(retrieval, "_lightrag_base_url", lambda: "http://127.0.0.1:18999")
    monkeypatch.setattr(retrieval, "_lightrag_post", _REAL_POST)
    monkeypatch.setattr(retrieval.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(content))
    response = kb_case.client.post("/api/kb/kb-a/query", json={"query": "退款到账"})
    assert response.status_code == 502 and response.json()["code"] == "UPSTREAM"
    assert "private" not in response.text


@pytest.mark.parametrize("kind", ["unconfigured", "http500", "http503", "url", "timeout"])
def test_actual_unavailable_upstream_uses_labelled_local_fallback(kb_case, monkeypatch, kind):
    """未配置/不可达/5xx 的原有兜底仍可用，实际 HTTP 故障链路不连接任何服务。"""
    with kb_case.factory.begin() as db:
        db.add(KbDocument(id="local-doc", kb_id="kb-a", filename="退款.md", text="退款到账 3 天", status="indexed"))
    monkeypatch.setattr(retrieval, "_lightrag_base_url", lambda: "" if kind == "unconfigured" else "http://127.0.0.1:18999")
    monkeypatch.setattr(retrieval, "_lightrag_post", _REAL_POST)

    def unavailable(*args, **kwargs):
        """内存抛出指定故障，不发送网络请求或回显故障原文。"""
        if kind.startswith("http"):
            raise urllib.error.HTTPError("http://127.0.0.1:18999/query", int(kind[4:]), "private-error", {}, io.BytesIO(b"private-body"))
        if kind == "url":
            raise urllib.error.URLError("private-connect-error")
        if kind == "timeout":
            raise TimeoutError("private-timeout-error")
        pytest.fail("未配置引擎不应发送请求")

    monkeypatch.setattr(retrieval.urllib.request, "urlopen", unavailable)
    body = _query(kb_case)
    assert body["engine"] == "local" and body["degraded"] is True
    assert body["items"] and {row["doc_id"] for row in body["items"]} == {"local-doc"}


@pytest.mark.parametrize("payload", [[], {}, {"contexts": None}, {"contexts": ["bad"]}, {"contexts": [{}]}, {"contexts": [{"id": "x", "text": []}]}])
def test_malformed_upstream_is_failure_not_empty_search(kb_case, monkeypatch, payload):
    """结构异常不能降级或变成正常未命中，便于用户区分引擎故障。"""
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: payload)
    response = kb_case.client.post("/api/kb/kb-a/query", json={"query": "退款到账"})
    assert response.status_code == 502 and response.json()["code"] == "UPSTREAM"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.1, 1.1, True, "0.9", pytest.param(10**1000, id="oversized-integer")])
def test_invalid_similarity_is_unknown_not_zero(kb_case, monkeypatch, value):
    """NaN/无穷/越界/布尔/数字字符串全部保留未知，HTTP JSON 不输出非法数值。"""
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: {"contexts": [{"id": "hash", "text": "正文", "similarity": value}]})
    body = _query(kb_case)
    assert body["items"][0]["similarity"] is None
    assert body["items"][0]["doc_id"] is None


def test_query_top_k_enforced_even_if_upstream_returns_more(kb_case, monkeypatch):
    """上游多返回不能悄悄扩大 Top-K 的评分范围。"""
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: {"contexts": [{"id": f"hash-{i}", "text": "正文"} for i in range(8)]})
    body = _query(kb_case, k=1, mode="naive")
    assert len(body["items"]) == 1 and body["mode"] == "naive"


@pytest.mark.parametrize("body", [{"query": "  "}, {"query": "q", "k": 0}, {"query": "q", "k": 21}, {"query": "q", "mode": "other"}])
def test_invalid_query_rejected_before_retrieval(kb_case, monkeypatch, body):
    """空白/模式/条数由真实 Schema 拒绝，不依赖前端禁用控件。"""
    monkeypatch.setattr(retrieval, "_lightrag_post", lambda *a, **k: pytest.fail("非法输入不应检索"))
    response = kb_case.client.post("/api/kb/kb-a/query", json=body)
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION"


def test_external_chat_reports_source_and_answer_containment(kb_case, monkeypatch):
    """外部服务答案可参与 contain，来源明确且绝不本地兜底。"""
    _gold(kb_case, [{"question": "退款到账", "reference": "3 天到账"}], kb_id="kb-external")
    monkeypatch.setattr(router, "_query_external_chat", lambda *a: ("退款 3 天到账", []))
    body = _query(kb_case, kb_id="kb-external")
    assert body["engine"] == "external_chat" and body["degraded"] is False
    assert body["metrics"]["contain"] == 1 and body["metrics"]["hit_rate"] is None


@pytest.mark.parametrize("message,chunk_id,doc_name", [
    ({"content": "退款 3 天到账", "context": "原始上下文"}, "context", ""),
    ({"content": "退款 3 天到账", "contexts": ["原始上下文"]}, "c01", ""),
    ({"content": "退款 3 天到账", "contexts": [{"id": "gateway-hash", "text": "原始上下文"}]}, "gateway-hash", ""),
    ({"content": "退款 3 天到账", "contexts": [{"id": "gateway-hash", "text": "原始上下文", "source": "真实来源.md"}]}, "gateway-hash", "真实来源.md"),
])
def test_external_context_without_document_id_remains_readable(kb_case, monkeypatch, message, chunk_id, doc_name):
    """真实外部解析结果经过 HTTP 投影，来源未知不能报错或冒充期望文档命中。"""
    _gold(kb_case, [{"question": "退款到账", "reference": "3 天到账", "expected_doc_ids": [chunk_id]}], kb_id="kb-external")
    monkeypatch.setattr(router, "_query_external_chat", lambda *a: parse_external_chat_response(
        {"choices": [{"message": message}]}, limit=5,
    ))
    body = _query(kb_case, kb_id="kb-external")
    assert body["engine"] == "external_chat" and body["degraded"] is False
    assert body["items"][0]["chunk_id"] == chunk_id
    assert body["items"][0]["doc_id"] is None
    assert body["items"][0]["doc_name"] == doc_name
    assert body["items"][0]["text"] == "原始上下文"
    assert body["items"][0]["hit"] is False
    assert body["metrics"] == {"hit_rate": 0.0, "mrr": 0.0, "recall": 0.0, "contain": 1.0}


def test_gold_rows_over_limit_rejected_without_replacing_existing(kb_case):
    """真实 10,001 有效行完整拒绝，同名旧集版本与条目不被改写。"""
    gold = _gold(kb_case, [{"question": "原问题", "reference": "原答案"}])
    data = b'{"question":"q"}\n' * 10001
    response = kb_case.client.post("/api/kb/kb-a/gold-qa", data={"name": gold["name"]}, files={"file": ("gold.jsonl", data)})
    assert response.status_code == 400 and "10000" in response.json()["message"]
    with kb_case.factory() as db:
        assert db.get(GoldQa, gold["id"]).version == 1
        assert db.query(GoldQaItem).one().question == "原问题"


@pytest.mark.parametrize("filename,content", [("gold.jsonl", b'{"question":"q"}\n{broken}'), ("gold.csv", b"\xff"), ("gold.txt", b'{"question":"q"}')])
def test_gold_invalid_encoding_syntax_or_extension_rejected(kb_case, filename, content):
    """编码、语法或格式失败不创建半个问答集。"""
    response = kb_case.client.post("/api/kb/kb-a/gold-qa", data={"name": "无效上传"}, files={"file": (filename, content)})
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION"
    with kb_case.factory() as db:
        assert db.query(GoldQa).count() == 0


def test_gold_csv_parser_error_is_safe_validation():
    """超长 CSV 单元格触发底层解析上限时应转为安全错误，不冒泡原生 500。"""
    with pytest.raises(AppError) as caught:
        router._parse_gold_qa(("question,reference\nq," + "x" * 200_000).encode(), "gold.csv")
    assert caught.value.code == ErrorCode.VALIDATION


@pytest.mark.parametrize("bad_row", [b'q,"unterminated', b'q,"answer"trailing'])
def test_gold_csv_syntax_error_does_not_replace_previous_set(kb_case, bad_row):
    """CSV 未闭合引号或引号后非法字符整体拒绝，前缀有效行也不能覆盖旧集。"""
    gold = _gold(kb_case, [{"question": "原问题", "reference": "原答案"}])
    response = kb_case.client.post("/api/kb/kb-a/gold-qa", data={"name": gold["name"]},
        files={"file": ("gold.csv", b"question,reference\nnew,valid\n" + bad_row)})
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION"
    assert "CSV" in response.json()["message"]
    assert "unterminated" not in response.text and "trailing" not in response.text
    with kb_case.factory() as db:
        assert db.get(GoldQa, gold["id"]).version == 1
        row = db.query(GoldQaItem).one()
        assert row.question == "原问题" and row.reference == "原答案"


def test_gold_csv_valid_quoted_multiline_round_trip(kb_case):
    """严格语法校验仍保留合法引号字段中的逗号和换行，不拆成多条参考。"""
    response = kb_case.client.post("/api/kb/kb-a/gold-qa", data={"name": "合法多行 CSV"},
        files={"file": ("gold.csv", b'question,reference\n"first, question","first line\nsecond line"\n')})
    assert response.status_code == 201 and response.json()["row_count"] == 1
    with kb_case.factory() as db:
        row = db.query(GoldQaItem).one()
        assert row.question == "first, question" and row.reference == "first line\nsecond line"


def test_delete_kb_takes_same_kb_row_lock_as_gold_upload(kb_case, monkeypatch):
    """删除知识库先取得知识库行锁再删子表，避免与黄金 QA 上传反向锁序死锁。"""
    gold = _gold(kb_case, [{"question": "原问题", "reference": "原答案"}])
    monkeypatch.setattr(router, "delete_documents", lambda *_args: True)
    original = router._get_kb_or_404
    lock_calls = []

    def tracking(db, kb_id, *, lock=False):
        lock_calls.append(lock)
        return original(db, kb_id, lock=lock)

    monkeypatch.setattr(router, "_get_kb_or_404", tracking)
    response = kb_case.client.delete("/api/kb/kb-a")
    assert response.status_code in (200, 204), response.text
    assert lock_calls.count(True) >= 1
    with kb_case.factory() as db:
        assert db.get(GoldQa, gold["id"]) is None


def test_gold_byte_limit_rejected_before_parsing_and_persistence(kb_case):
    """参考文件超 20MiB 在解析前完整拒绝，不以截断的前缀覆盖旧集。"""
    response = kb_case.client.post("/api/kb/kb-a/gold-qa", data={"name": "超大上传"}, files={"file": ("gold.json", b"x" * (20 * 1024 * 1024 + 1))})
    assert response.status_code == 400 and "20MiB" in response.json()["message"]
    with kb_case.factory() as db:
        assert db.query(GoldQa).count() == 0
