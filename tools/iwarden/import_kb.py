#!/usr/bin/env python3
"""iWarden 导出知识库的幂等导入工具（只通过现有 REST API）。

默认 dry-run，仅校验归一化文件并打印计划；传入 ``--apply`` 后登录并调用既有
``/api/kb``、``/api/kb/{id}/documents`` 上传与建索引。脚本不直接写数据库或
LightRAG 存储，也不上传没有语料的元数据条目（例如 Forgeax）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from getpass import getpass
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from uuid import uuid4

MAX_DOC_BYTES = 20 * 1024 * 1024
STATE_VERSION = 1
DEFAULT_EXPORT_DIR = Path("data") / "iwarden-export-20261219"


class ImportPlanError(ValueError):
    """导出目录结构或归一化文件校验失败。"""


class ImportStateError(ValueError):
    """本地幂等状态文件不可解析。"""


class ApiError(RuntimeError):
    """平台 API 返回非 2xx 或无法解析的响应。"""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True, slots=True)
class NormalizedDocument:
    filename: str
    path: Path
    sha256: str
    size: int
    characters: int


@dataclass(frozen=True, slots=True)
class KbImportPlan:
    kb_name: str
    documents: tuple[NormalizedDocument, ...]


@dataclass(frozen=True, slots=True)
class ImportPlan:
    export_dir: Path
    plans: tuple[KbImportPlan, ...]
    skipped: tuple[dict[str, str], ...]


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ImportPlanError(f"无法读取 JSON：{path}") from exc


def _load_rag_manifest(export_dir: Path, kb_name: str) -> dict[str, dict[str, Any]]:
    """读取可选的原始 RAG 清单，用于交叉校验归一化文档的字符数。"""
    path = export_dir / "reuse-candidates" / "rag" / kb_name / "manifest.json"
    if not path.is_file():
        return {}
    data = _read_json(path)
    if not isinstance(data, list):
        raise ImportPlanError(f"RAG 语料清单格式无效：{path.name}")
    result: dict[str, dict[str, Any]] = {}
    for item in data:
        if isinstance(item, dict) and isinstance(item.get("outputFile"), str):
            result[item["outputFile"]] = item
    return result


def build_import_plan(export_dir: Path) -> ImportPlan:
    """校验导出目录中的归一化知识库语料，返回可导入计划与跳过项。"""
    export_dir = export_dir.resolve()
    normalized_dir = export_dir / "normalized"
    metadata_path = normalized_dir / "knowledge-bases.json"
    if not metadata_path.is_file():
        raise ImportPlanError(f"缺少归一化知识库元数据：{metadata_path}")
    metadata = _read_json(metadata_path)
    if not isinstance(metadata, list):
        raise ImportPlanError("knowledge-bases.json 顶层必须是数组")

    plans: list[KbImportPlan] = []
    skipped: list[dict[str, str]] = []
    for entry in metadata:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"].strip():
            raise ImportPlanError("知识库元数据缺少有效 name")
        name = entry["name"].strip()
        raw_compatibility = entry.get("compatibility")
        compatibility: dict[str, Any] = (
            raw_compatibility if isinstance(raw_compatibility, dict) else {}
        )
        state = str(compatibility.get("corpusState") or "")
        documents = compatibility.get("normalizedDocuments")
        if state != "normalized_text_candidate" or not isinstance(documents, list) or not documents:
            skipped.append({
                "name": name,
                "corpusState": state or "unknown",
                "reason": "无可用归一化语料，不创建空知识库",
            })
            continue

        manifest_by_file = _load_rag_manifest(export_dir, name)
        parsed_docs: list[NormalizedDocument] = []
        for descriptor in documents:
            if not isinstance(descriptor, dict) or not isinstance(descriptor.get("file"), str):
                raise ImportPlanError(f"知识库 {name} 的归一化文档缺少 file")
            candidate = (normalized_dir / descriptor["file"]).resolve()
            if not candidate.is_relative_to(export_dir):
                raise ImportPlanError(f"归一化文档路径越出导出目录：{descriptor['file']}")
            if not candidate.is_file():
                raise ImportPlanError(f"归一化文档不存在：{descriptor['file']}")
            raw = candidate.read_bytes()
            if not raw:
                raise ImportPlanError(f"归一化文档为空：{candidate.name}")
            if len(raw) > MAX_DOC_BYTES:
                raise ImportPlanError(f"归一化文档超过 20MiB 上限：{candidate.name}")
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ImportPlanError(f"归一化文档不是有效 UTF-8：{candidate.name}") from exc
            normalized_text = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
            codepoints = len(normalized_text)
            utf16_units = len(normalized_text.encode("utf-16-le")) // 2
            expected_chars = descriptor.get("characters")
            if type(expected_chars) is int and expected_chars not in {codepoints, utf16_units}:
                raise ImportPlanError(
                    f"归一化文档字符数与清单不一致：{candidate.name} "
                    f"expected={expected_chars} codepoints={codepoints} utf16_units={utf16_units}"
                )
            manifest_entry = manifest_by_file.get(candidate.name)
            if manifest_entry is not None and isinstance(manifest_entry.get("characters"), int):
                if manifest_entry["characters"] not in {codepoints, utf16_units}:
                    raise ImportPlanError(f"RAG 语料清单字符数与归一化文档不一致：{candidate.name}")
            recorded_characters = expected_chars if type(expected_chars) is int else codepoints
            parsed_docs.append(NormalizedDocument(
                filename=candidate.name,
                path=candidate,
                sha256=hashlib.sha256(raw).hexdigest(),
                size=len(raw),
                characters=recorded_characters,
            ))
        if not parsed_docs:
            skipped.append({
                "name": name,
                "corpusState": state,
                "reason": "没有可导入文档，不创建空知识库",
            })
            continue
        plans.append(KbImportPlan(kb_name=name, documents=tuple(parsed_docs)))
    return ImportPlan(export_dir=export_dir, plans=tuple(plans), skipped=tuple(skipped))


def load_state(path: Path) -> dict[str, Any]:
    """读取本地幂等状态；损坏时拒绝覆盖，交由使用者决定如何处理。"""
    if not path.is_file():
        return {"version": STATE_VERSION, "kbs": {}, "documents": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ImportStateError(f"幂等状态文件无法读取或解析：{path}") from exc
    if (
        not isinstance(data, dict)
        or data.get("version") != STATE_VERSION
        or not isinstance(data.get("kbs"), dict)
        or not isinstance(data.get("documents"), dict)
    ):
        raise ImportStateError(f"幂等状态文件格式无效：{path}")
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    """原子替换状态文件，避免中断留下半写入 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    try:
        temp.write_text(
            json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


class ApiClient:
    """基于 Cookie 会话的最小平台 API 客户端；不记录请求体或凭据。"""

    def __init__(self, base_url: str, *, timeout: float = 120.0) -> None:
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base-url 必须是 http(s) 地址")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar())
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        data = body
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers=request_headers, method=method
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw_error = exc.read(4096)
            message = f"HTTP {exc.code}"
            code = None
            try:
                parsed_error = json.loads(raw_error.decode("utf-8"))
                if isinstance(parsed_error, dict):
                    if isinstance(parsed_error.get("code"), str):
                        code = parsed_error["code"]
                    if isinstance(parsed_error.get("message"), str) and parsed_error["message"].strip():
                        message = parsed_error["message"].strip()
            except (UnicodeDecodeError, ValueError):
                pass
            raise ApiError(f"{message}（HTTP {exc.code}）", status=exc.code, code=code) from None
        except urllib.error.URLError as exc:
            raise ApiError(f"无法连接平台 API：{exc.reason}") from None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ApiError("平台 API 返回了非 JSON 响应") from exc

    def login(self, username: str, password: str) -> None:
        self._request(
            "POST",
            "/api/auth/login",
            payload={"username": username, "password": password, "remember": False},
        )

    def list_kbs(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/api/kb")
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ApiError("知识库目录响应格式无效")
        return [item for item in items if isinstance(item, dict)]

    def create_kb(self, name: str) -> dict[str, Any]:
        data = self._request("POST", "/api/kb", payload={"name": name, "kind": "lightrag"})
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise ApiError("创建知识库响应缺少 id")
        return data

    def list_docs(self, kb_id: str) -> list[dict[str, Any]]:
        path = f"/api/kb/{urllib.parse.quote(kb_id, safe='')}/documents"
        data = self._request("GET", path)
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ApiError("知识库文档列表响应格式无效")
        return [item for item in items if isinstance(item, dict)]

    def upload_doc(self, kb_id: str, filename: str, content: bytes) -> dict[str, Any]:
        boundary = f"----iwarden-{uuid4().hex}"
        safe_filename = filename.replace('"', "_").replace("\r", "_").replace("\n", "_")
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{safe_filename}"\r\n'
            "Content-Type: text/markdown; charset=utf-8\r\n\r\n"
        ).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("ascii")
        path = f"/api/kb/{urllib.parse.quote(kb_id, safe='')}/documents"
        data = self._request(
            "POST",
            path,
            body=head + content + tail,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        if not isinstance(data, dict) or not isinstance(data.get("doc_id"), str):
            raise ApiError("上传响应缺少 doc_id")
        return data


def _state_key(kb_name: str, filename: str) -> str:
    return f"{kb_name}/{filename}"


def import_kb(
    client: ApiClient,
    plan: KbImportPlan,
    state: dict[str, Any],
    state_path: Path,
) -> dict[str, Any]:
    """按知识库名与本地状态做幂等导入；每次上传后立即落状态，便于中断续跑。"""
    kbs = client.list_kbs()
    existing_kb = next((item for item in kbs if item.get("name") == plan.kb_name), None)
    if existing_kb is not None:
        if existing_kb.get("kind") != "lightrag":
            raise ApiError(f"同名知识库 {plan.kb_name} 不是 lightrag 类型，拒绝导入")
        kb_id = str(existing_kb["id"])
        kb_action = "reused"
    else:
        created = client.create_kb(plan.kb_name)
        kb_id = str(created["id"])
        kb_action = "created"
    state["kbs"][plan.kb_name] = {"id": kb_id}
    save_state(state_path, state)

    existing_docs = {str(doc.get("filename")): doc for doc in client.list_docs(kb_id)}
    results: list[dict[str, Any]] = []
    failed = 0
    for document in plan.documents:
        key = _state_key(plan.kb_name, document.filename)
        raw_previous = state["documents"].get(key)
        previous = raw_previous if isinstance(raw_previous, dict) else None
        existing = existing_docs.get(document.filename)
        if previous and existing and previous.get("doc_id") == existing.get("doc_id"):
            status = str(existing.get("status") or previous.get("status") or "")
            if previous.get("sha256") != document.sha256:
                results.append({
                    "file": document.filename,
                    "action": "skipped_source_changed",
                    "doc_id": existing.get("doc_id"),
                    "status": status,
                    "warning": "源文件与首次导入时不同；请先在知识库页面删除旧文档再重新导入",
                })
            elif status == "failed":
                failed += 1
                results.append({
                    "file": document.filename,
                    "action": "needs_attention",
                    "doc_id": existing.get("doc_id"),
                    "status": status,
                    "warning": "上次上传或索引失败；请先删除失败文档后重新导入",
                })
            else:
                previous["status"] = status or previous.get("status", "")
                results.append({
                    "file": document.filename,
                    "action": "skipped_unchanged",
                    "doc_id": existing.get("doc_id"),
                    "status": status,
                })
            continue
        if existing is not None:
            results.append({
                "file": document.filename,
                "action": "skipped_existing_untracked",
                "doc_id": existing.get("doc_id"),
                "status": existing.get("status"),
                "warning": "知识库已有同名文档但缺少匹配的导入状态；为避免重复上传已跳过",
            })
            continue
        uploaded = client.upload_doc(kb_id, document.filename, document.path.read_bytes())
        status = str(uploaded.get("status") or "")
        doc_id = str(uploaded["doc_id"])
        state["documents"][key] = {
            "sha256": document.sha256,
            "size": document.size,
            "characters": document.characters,
            "doc_id": doc_id,
            "status": status,
        }
        save_state(state_path, state)
        existing_docs[document.filename] = {
            "doc_id": doc_id,
            "filename": document.filename,
            "status": status,
        }
        result: dict[str, Any] = {
            "file": document.filename,
            "action": "uploaded",
            "doc_id": doc_id,
            "status": status,
        }
        if status == "failed":
            failed += 1
            result["failure_reason"] = uploaded.get("failure_reason") or "索引失败"
        results.append(result)
    save_state(state_path, state)
    return {
        "kb_name": plan.kb_name,
        "kb_id": kb_id,
        "kb_action": kb_action,
        "results": results,
        "failed": failed,
    }


def dry_run_summary(plan: ImportPlan) -> dict[str, Any]:
    return {
        "mode": "dry-run",
        "exportDir": str(plan.export_dir),
        "plans": [
            {
                "kbName": item.kb_name,
                "documents": [
                    {
                        "filename": doc.filename,
                        "sha256": doc.sha256,
                        "size": doc.size,
                        "characters": doc.characters,
                    }
                    for doc in item.documents
                ],
            }
            for item in plan.plans
        ],
        "skipped": list(plan.skipped),
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="iWarden 归一化知识库幂等导入（默认 dry-run）")
    parser.add_argument(
        "--export-dir", type=Path, default=DEFAULT_EXPORT_DIR,
        help="导出目录（包含 normalized/ 与 reuse-candidates/）",
    )
    parser.add_argument(
        "--state-file", type=Path, default=None,
        help="幂等状态文件路径，默认 <export-dir>/kb-import-state.json",
    )
    parser.add_argument(
        "--base-url", default=os.getenv("AIEVAL_BASE_URL", "http://127.0.0.1:8000"),
        help="平台地址，也可用 AIEVAL_BASE_URL",
    )
    parser.add_argument(
        "--username", default=os.getenv("AIEVAL_IMPORT_USERNAME", ""),
        help="管理员账号，也可用 AIEVAL_IMPORT_USERNAME",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="真正登录并上传；缺省只校验并打印计划",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        plan = build_import_plan(args.export_dir)
    except ImportPlanError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    state_path = args.state_file or (plan.export_dir / "kb-import-state.json")
    if not args.apply:
        print(json.dumps({"ok": True, **dry_run_summary(plan)}, ensure_ascii=False, indent=2))
        return 0
    if not args.username.strip():
        print("需要 --username（或 AIEVAL_IMPORT_USERNAME）才能 --apply", file=sys.stderr)
        return 2
    password = os.getenv("AIEVAL_IMPORT_PASSWORD") or getpass("平台登录密码: ")
    if not password:
        print("未提供登录密码，已取消", file=sys.stderr)
        return 2
    try:
        state = load_state(state_path)
        client = ApiClient(args.base_url)
        client.login(args.username.strip(), password)
        summaries = [import_kb(client, item, state, state_path) for item in plan.plans]
    except (ImportStateError, ApiError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    failed = sum(item["failed"] for item in summaries)
    payload = {
        "ok": failed == 0,
        "mode": "apply",
        "kb": summaries,
        "skipped": list(plan.skipped),
        "stateFile": str(state_path.resolve()),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
