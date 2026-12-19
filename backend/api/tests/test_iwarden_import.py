"""iWarden 知识库导入工具：归一化校验、幂等与失败收敛（不访问真实 API）。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from urllib.parse import urlparse

import pytest

_TOOL_PATH = Path(__file__).resolve().parents[3] / "tools" / "iwarden" / "import_kb.py"


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("iwarden_import_kb", _TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


def _write_export(tmp_path: Path, text: str = "# QQbot 用法\n\n查询指令与配置说明。\n") -> Path:
    export = tmp_path / "export"
    rag_dir = export / "reuse-candidates" / "rag" / "QQbot代码库"
    rag_dir.mkdir(parents=True)
    (rag_dir / "doc.md").write_bytes(text.encode("utf-8"))
    normalized_dir = export / "normalized"
    normalized_dir.mkdir()
    characters = len(text.rstrip("\n"))
    (normalized_dir / "knowledge-bases.json").write_text(json.dumps([
        {
            "name": "Forgeax_code代码库",
            "compatibility": {"corpusState": "metadata_only", "normalizedDocuments": []},
        },
        {
            "name": "QQbot代码库",
            "compatibility": {
                "corpusState": "normalized_text_candidate",
                "normalizedDocuments": [{
                    "file": "../reuse-candidates/rag/QQbot代码库/doc.md",
                    "characters": characters,
                }],
            },
        },
    ], ensure_ascii=False), encoding="utf-8")
    (rag_dir / "manifest.json").write_text(json.dumps([
        {"outputFile": "doc.md", "characters": characters},
    ], ensure_ascii=False), encoding="utf-8")
    return export


class FakeClient:
    """只模拟导入工具使用的五个 API 方法，不访问网络或数据库。"""

    def __init__(self, *, upload_status: str = "indexing") -> None:
        self.kbs: list[dict] = []
        self.docs: dict[str, list[dict]] = {}
        self.create_calls = 0
        self.upload_calls: list[tuple[str, str]] = []
        self.upload_status = upload_status
        self._seq = 0

    def list_kbs(self) -> list[dict]:
        return [dict(item) for item in self.kbs]

    def create_kb(self, name: str) -> dict:
        self.create_calls += 1
        kb = {"id": f"kb-{self.create_calls}", "name": name, "kind": "lightrag"}
        self.kbs.append(kb)
        self.docs.setdefault(kb["id"], [])
        return dict(kb)

    def list_docs(self, kb_id: str) -> list[dict]:
        return [dict(item) for item in self.docs.get(kb_id, [])]

    def upload_doc(self, kb_id: str, filename: str, content: bytes) -> dict:
        self._seq += 1
        self.upload_calls.append((filename, hashlib.sha256(content).hexdigest()))
        doc = {
            "doc_id": f"doc-{self._seq}",
            "filename": filename,
            "status": self.upload_status,
            "failure_reason": "索引失败" if self.upload_status == "failed" else None,
        }
        self.docs.setdefault(kb_id, []).append(doc)
        return dict(doc)


def test_build_plan_validates_normalized_files_and_skips_metadata_only(tmp_path: Path) -> None:
    text = "# QQbot 用法\n\n查询指令与配置说明。\n"
    export = _write_export(tmp_path, text)
    plan = tool.build_import_plan(export)

    assert [item.kb_name for item in plan.plans] == ["QQbot代码库"]
    document = plan.plans[0].documents[0]
    assert document.filename == "doc.md"
    assert document.characters == len(text.rstrip("\n"))
    assert document.sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert list(plan.skipped) == [{
        "name": "Forgeax_code代码库",
        "corpusState": "metadata_only",
        "reason": "无可用归一化语料，不创建空知识库",
    }]


def test_build_plan_rejects_character_mismatch_and_path_escape(tmp_path: Path) -> None:
    export = _write_export(tmp_path)
    metadata_path = export / "normalized" / "knowledge-bases.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata[1]["compatibility"]["normalizedDocuments"][0]["characters"] = 999
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(tool.ImportPlanError, match="字符数与清单不一致"):
        tool.build_import_plan(export)

    valid_chars = len("# QQbot 用法\n\n查询指令与配置说明。")
    metadata[1]["compatibility"]["normalizedDocuments"][0]["characters"] = valid_chars
    metadata[1]["compatibility"]["normalizedDocuments"][0]["file"] = "../../outside.md"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(tool.ImportPlanError, match="越出导出目录"):
        tool.build_import_plan(export)


def test_build_plan_rejects_missing_rag_manifest_character_mismatch(tmp_path: Path) -> None:
    export = _write_export(tmp_path)
    manifest_path = export / "reuse-candidates" / "rag" / "QQbot代码库" / "manifest.json"
    manifest_path.write_text(json.dumps([
        {"outputFile": "doc.md", "characters": 1},
    ], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(tool.ImportPlanError, match="RAG 语料清单字符数"):
        tool.build_import_plan(export)


def test_build_plan_accepts_utf16_manifest_character_count(tmp_path: Path) -> None:
    """清单若按 JavaScript UTF-16 码元计数，含增补平面字符时也能通过校验。"""
    text = "# 标题 😀\n内容 🚀\n"
    normalized = text.rstrip("\n")
    utf16_units = len(normalized.encode("utf-16-le")) // 2
    assert utf16_units != len(normalized)
    export = _write_export(tmp_path, text)
    metadata_path = export / "normalized" / "knowledge-bases.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata[1]["compatibility"]["normalizedDocuments"][0]["characters"] = utf16_units
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    manifest_path = export / "reuse-candidates" / "rag" / "QQbot代码库" / "manifest.json"
    manifest_path.write_text(
        json.dumps([{"outputFile": "doc.md", "characters": utf16_units}], ensure_ascii=False),
        encoding="utf-8",
    )

    plan = tool.build_import_plan(export)
    assert plan.plans[0].documents[0].characters == utf16_units


def test_import_is_idempotent_and_persists_state(tmp_path: Path) -> None:
    plan = tool.build_import_plan(_write_export(tmp_path))
    state_path = tmp_path / "kb-import-state.json"
    client = FakeClient()

    first_state = tool.load_state(state_path)
    first = tool.import_kb(client, plan.plans[0], first_state, state_path)
    assert first["kb_action"] == "created"
    assert first["failed"] == 0
    assert first["results"][0]["action"] == "uploaded"
    assert first["results"][0]["status"] == "indexing"
    assert client.create_calls == 1 and len(client.upload_calls) == 1

    saved = json.loads(state_path.read_text(encoding="utf-8"))
    key = "QQbot代码库/doc.md"
    assert saved["documents"][key]["sha256"] == hashlib.sha256(
        (plan.export_dir / "reuse-candidates" / "rag" / "QQbot代码库" / "doc.md").read_bytes()
    ).hexdigest()

    second_state = tool.load_state(state_path)
    second = tool.import_kb(client, plan.plans[0], second_state, state_path)
    assert second["kb_action"] == "reused"
    assert second["results"][0]["action"] == "skipped_unchanged"
    assert second["failed"] == 0
    assert client.create_calls == 1 and len(client.upload_calls) == 1


def test_import_skips_existing_untracked_document_without_duplicate(tmp_path: Path) -> None:
    plan = tool.build_import_plan(_write_export(tmp_path))
    state_path = tmp_path / "kb-import-state.json"
    client = FakeClient()
    kb = client.create_kb("QQbot代码库")
    client.docs[kb["id"]].append({
        "doc_id": "doc-existing", "filename": "doc.md", "status": "indexed",
    })

    summary = tool.import_kb(client, plan.plans[0], tool.load_state(state_path), state_path)
    assert summary["kb_action"] == "reused"
    assert summary["results"][0]["action"] == "skipped_existing_untracked"
    assert summary["results"][0]["doc_id"] == "doc-existing"
    assert summary["failed"] == 0
    assert client.upload_calls == []


def test_import_marks_failed_upload_and_requires_attention(tmp_path: Path) -> None:
    plan = tool.build_import_plan(_write_export(tmp_path))
    state_path = tmp_path / "kb-import-state.json"
    client = FakeClient(upload_status="failed")

    first = tool.import_kb(client, plan.plans[0], tool.load_state(state_path), state_path)
    assert first["failed"] == 1
    assert first["results"][0]["action"] == "uploaded"
    assert first["results"][0]["failure_reason"] == "索引失败"

    second = tool.import_kb(client, plan.plans[0], tool.load_state(state_path), state_path)
    assert second["failed"] == 1
    assert second["results"][0]["action"] == "needs_attention"
    assert len(client.upload_calls) == 1


def test_api_client_import_round_trip_against_local_http_server(tmp_path: Path) -> None:
    """用本地回环假平台验证 Cookie 登录、JSON API 与 multipart 上传的真实 HTTP 交互。"""
    state: dict = {"kbs": [], "docs": {}, "uploaded": []}

    class Handler(BaseHTTPRequestHandler):
        """只实现导入工具用到的五个端点，不接触外部网络。"""

        def log_message(self, *_args) -> None:
            """测试不打印访问日志。"""

        def _json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            return "aieval_session=test-cookie" in self.headers.get("Cookie", "")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            path = urlparse(self.path).path
            if path == "/api/auth/login":
                payload = json.loads(body.decode("utf-8"))
                if payload.get("username") == "admin" and payload.get("password") == "secret":
                    response = json.dumps({"id": "u1", "username": "admin"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Set-Cookie", "aieval_session=test-cookie; HttpOnly; Path=/")
                    self.send_header("Content-Length", str(len(response)))
                    self.end_headers()
                    self.wfile.write(response)
                else:
                    self._json(401, {"code": "UNAUTHORIZED", "message": "用户名或密码错误"})
                return
            if not self._authorized():
                self._json(401, {"code": "UNAUTHORIZED", "message": "未登录"})
                return
            if path == "/api/kb":
                payload = json.loads(body.decode("utf-8"))
                kb = {
                    "id": f"kb-{len(state['kbs']) + 1}",
                    "name": payload["name"],
                    "kind": payload["kind"],
                }
                state["kbs"].append(kb)
                state["docs"][kb["id"]] = []
                self._json(201, kb)
                return
            if path.startswith("/api/kb/") and path.endswith("/documents"):
                kb_id = path.split("/")[3]
                content_type = self.headers.get("Content-Type", "")
                if not content_type.startswith("multipart/form-data; boundary="):
                    self._json(400, {"code": "VALIDATION", "message": "不是 multipart"})
                    return
                if b'name="file"' not in body or b'filename="doc.md"' not in body:
                    self._json(400, {"code": "VALIDATION", "message": "缺少文件字段"})
                    return
                state["uploaded"].append(body)
                doc = {
                    "doc_id": f"doc-{len(state['uploaded'])}",
                    "filename": "doc.md",
                    "status": "indexing",
                    "size": "0 B",
                    "failure_reason": None,
                }
                state["docs"].setdefault(kb_id, []).append(doc)
                self._json(201, doc)
                return
            self._json(404, {"code": "NOT_FOUND", "message": "not found"})

        def do_GET(self) -> None:
            if not self._authorized():
                self._json(401, {"code": "UNAUTHORIZED", "message": "未登录"})
                return
            path = urlparse(self.path).path
            if path == "/api/kb":
                self._json(200, {"items": state["kbs"], "total": len(state["kbs"])})
                return
            if path.startswith("/api/kb/") and path.endswith("/documents"):
                kb_id = path.split("/")[3]
                items = state["docs"].get(kb_id, [])
                self._json(200, {"items": items, "total": len(items)})
                return
            self._json(404, {"code": "NOT_FOUND", "message": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        plan = tool.build_import_plan(_write_export(tmp_path))
        state_path = tmp_path / "kb-import-state.json"
        client = tool.ApiClient(base_url)
        client.login("admin", "secret")
        first = tool.import_kb(client, plan.plans[0], tool.load_state(state_path), state_path)
        assert first["kb_action"] == "created"
        assert first["results"][0]["status"] == "indexing"
        assert len(state["uploaded"]) == 1 and b"# QQbot" in state["uploaded"][0]

        second_client = tool.ApiClient(base_url)
        second_client.login("admin", "secret")
        second = tool.import_kb(
            second_client, plan.plans[0], tool.load_state(state_path), state_path,
        )
        assert second["kb_action"] == "reused"
        assert second["results"][0]["action"] == "skipped_unchanged"
        assert len(state["uploaded"]) == 1 and len(state["kbs"]) == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
