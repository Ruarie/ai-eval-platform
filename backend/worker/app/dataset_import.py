"""基准数据集受控导入 Worker（M3）。

导入不复用 ``Task`` 队列：每次领取均写入独立租约和尝试记录；来源制品只能
来自 API 已冻结的 release manifest。当前只支持受控 JSONL/CSV 问答解析器，
其它 parser 会显式失败，绝不执行目录或浏览器提交的任意代码。
"""

from __future__ import annotations

import csv
import hashlib
import http.client
import io
import ipaddress
import json
import secrets
import socket
import ssl
import threading
import time
from datetime import timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from shared.authz import ROLE_OWNER, has_role
from shared.dataset_import import (
    DATASET_IMPORT_MAX_ARTIFACTS,
    DATASET_IMPORT_RUNNING_STATUSES,
    SUPPORTED_DATASET_IMPORT_PARSERS,
)
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import (
    DatasetImport,
    DatasetImportAttempt,
    DatasetImportRow,
    DatasetSourceArtifact,
    Setting,
    User,
    utcnow,
)

# 并发与单制品大小均为保守默认；设置表只控制领取并发，不放宽安全边界。
DEFAULT_MAX_RUNNING_DATASET_IMPORTS = 1
IMPORT_LEASE_SECONDS = 15 * 60
IMPORT_MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
# 制品下载总时长上限：opener.open 的 timeout 只约束单次 socket 操作，
# 慢速滴流可绕过它让主循环线程永久阻塞。
IMPORT_DOWNLOAD_TIMEOUT_S = 120
# 域名解析单独设限，避免 socket.getaddrinfo 不受 socket timeout 约束。
IMPORT_DNS_TIMEOUT_S = 10
# 后台心跳间隔小于租约的三分之一，长下载/解析期间持续证明持有者存活。
IMPORT_LEASE_HEARTBEAT_SECONDS = max(1, min(60, IMPORT_LEASE_SECONDS // 3))
IMPORT_MAX_ROWS = 20_000
# 兼容已有测试与调用方；注册表唯一事实源在 backend/shared/dataset_import.py。
SUPPORTED_PARSERS = SUPPORTED_DATASET_IMPORT_PARSERS
IN_PROGRESS_STATUSES = DATASET_IMPORT_RUNNING_STATUSES


class ImportFailure(Exception):
    """受控导入的安全失败：仅携带可存储的统一错误码和中文摘要。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _max_running_dataset_imports(db: Session) -> int:
    """读取独立导入并发闸门；异常配置回退到 1，避免抢占评测资源。"""
    row = db.query(Setting).filter(Setting.key == "max_running_dataset_imports").first()
    value = row.value if row else None
    if isinstance(value, bool):
        return DEFAULT_MAX_RUNNING_DATASET_IMPORTS
    if isinstance(value, int | float) and value >= 1:
        return int(value)
    return DEFAULT_MAX_RUNNING_DATASET_IMPORTS


def _finish_attempt(
    db: Session,
    job: DatasetImport,
    *,
    error_code: str | None = None,
    error_summary: str | None = None,
) -> None:
    """结束当前租约的尝试记录；记录不保存上游正文、URL 或数据样本。"""
    if not job.lease_token:
        return
    attempt = (
        db.query(DatasetImportAttempt)
        .filter(
            DatasetImportAttempt.import_id == job.id,
            DatasetImportAttempt.lease_token == job.lease_token,
        )
        .first()
    )
    if attempt:
        attempt.stage = job.stage
        attempt.error_code = error_code
        attempt.error_summary = error_summary
        attempt.finished_at = utcnow()


def recover_expired_dataset_import_leases(db: Session) -> int:
    """回收过期租约：未超过尝试上限重新排队，超过上限以 TIMEOUT 失败收束。"""
    now = utcnow()
    jobs = (
        db.query(DatasetImport)
        .filter(
            DatasetImport.status.in_(IN_PROGRESS_STATUSES),
            DatasetImport.lease_expires_at.isnot(None),
            DatasetImport.lease_expires_at < now,
        )
        .with_for_update(skip_locked=True)
        .all()
    )
    for job in jobs:
        if job.attempt >= job.max_attempts:
            job.status = "failed"
            job.stage = "failed"
            job.error = {"code": "TIMEOUT", "message": "导入租约多次超时，已停止重试"}
            _finish_attempt(db, job, error_code="TIMEOUT", error_summary="导入租约超时")
        else:
            _finish_attempt(
                db, job, error_code="TIMEOUT", error_summary="导入租约超时，等待重试"
            )
            job.status = "queued"
            job.stage = "queued"
            job.error = {"code": "TIMEOUT", "message": "导入租约超时，已重新排队"}
        job.lease_token = None
        job.lease_owner = None
        job.lease_expires_at = None
    if jobs:
        db.commit()
    return len(jobs)


def claim_next_dataset_import(
    db: Session, worker_id: str = "dataset-import-worker"
) -> tuple[str, str] | None:
    """使用 SKIP LOCKED 原子领取一个作业并写入短租约；仅返回标量避免跨 Session ORM。"""
    # 并发上限是“先计数再领取”，多 Worker 下两个请求可能同时看到未满。
    # 在 PostgreSQL 上用事务级咨询锁把计数与领取串行化；SQLite 为单进程测试环境。
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(721905)"))
    running = (
        db.query(DatasetImport)
        .filter(DatasetImport.status.in_(IN_PROGRESS_STATUSES))
        .count()
    )
    if running >= _max_running_dataset_imports(db):
        return None
    job = (
        db.query(DatasetImport)
        .filter(DatasetImport.status == "queued")
        .order_by(DatasetImport.created_at.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if not job:
        return None
    if job.attempt >= job.max_attempts:
        job.status = "failed"
        job.stage = "failed"
        job.error = {"code": "TIMEOUT", "message": "导入作业已达到最大尝试次数"}
        db.commit()
        return None
    lease_token = secrets.token_hex(24)
    job.attempt += 1
    job.status = "downloading"
    job.stage = "downloading"
    job.lease_token = lease_token
    job.lease_owner = worker_id
    job.lease_expires_at = utcnow() + timedelta(seconds=IMPORT_LEASE_SECONDS)
    job.error = {}
    db.add(
        DatasetImportAttempt(
            import_id=job.id,
            attempt_no=job.attempt,
            worker_id=worker_id,
            lease_token=lease_token,
            stage="downloading",
        )
    )
    db.commit()
    return job.id, lease_token


def _resolve_addresses(hostname: str, timeout_s: float) -> list[Any]:
    """限时解析域名；解析卡住时按 TIMEOUT 失败而不是无限占用 Worker。"""
    result: dict[str, Any] = {}

    def resolve() -> None:
        try:
            result["addresses"] = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        except Exception as exc:
            result["error"] = exc

    thread = threading.Thread(target=resolve, daemon=True)
    thread.start()
    thread.join(max(0.001, timeout_s))
    if thread.is_alive():
        raise ImportFailure("TIMEOUT", "来源域名解析超时")
    if "error" in result:
        raise ImportFailure("UPSTREAM", "来源域名无法解析") from result["error"]
    return list(result.get("addresses") or [])


def _validate_download_url(value: str, allowed_domains: set[str]) -> str:
    """校验下载地址语法与允许域名并返回主机名，不触发 DNS 解析。"""
    parsed = urlparse(value)
    hostname = parsed.hostname.lower() if parsed.hostname else None
    if parsed.scheme != "https" or not hostname or parsed.username or parsed.password:
        raise ImportFailure("VALIDATION", "来源制品地址不符合 HTTPS 安全要求")
    if hostname not in allowed_domains:
        raise ImportFailure("VALIDATION", "来源制品地址不在已批准域名清单")
    return hostname


def _resolve_safe_download_target(
    value: str, allowed_domains: set[str], *, timeout_s: float = IMPORT_DNS_TIMEOUT_S
) -> tuple[str, list[str]]:
    """解析并返回固定连接地址，后续 TLS 连接只使用本次核验过的 IP（防 DNS rebinding）。"""
    hostname = _validate_download_url(value, allowed_domains)
    addresses = _resolve_addresses(hostname, timeout_s)
    pinned: list[str] = []
    for item in addresses:
        address = ipaddress.ip_address(item[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
        ):
            raise ImportFailure("VALIDATION", "来源域名解析到不安全网络地址")
        pinned.append(str(address))
    if not pinned:
        raise ImportFailure("UPSTREAM", "来源域名无法解析")
    return hostname, pinned


def _assert_safe_download_url(
    value: str, allowed_domains: set[str], *, timeout_s: float = IMPORT_DNS_TIMEOUT_S
) -> None:
    """在请求前检查 HTTPS、固定允许域名和非私网解析，降低导入 SSRF 风险。"""
    _resolve_safe_download_target(value, allowed_domains, timeout_s=timeout_s)


class _SafeRedirectHandler(HTTPRedirectHandler):
    """逐跳校验重定向目标，防止批准域名将 Worker 引向未审核位置。"""

    def __init__(self, allowed_domains: set[str], *, deadline: float | None = None) -> None:
        super().__init__()
        self.allowed_domains = allowed_domains
        self.deadline = (
            deadline if deadline is not None else time.monotonic() + IMPORT_DOWNLOAD_TIMEOUT_S
        )

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        """仅构造通过同一安全校验且未超过总时限的重定向请求。"""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ImportFailure("TIMEOUT", "下载来源制品超时")
        hostname, addresses = _resolve_safe_download_target(
            newurl, self.allowed_domains, timeout_s=min(IMPORT_DNS_TIMEOUT_S, remaining)
        )
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect is not None:
            # 将本跳已核验的 IP 固定到新请求，连接阶段不再二次解析域名。
            redirect._pinned_download_target = (hostname, addresses)  # type: ignore[attr-defined]
        return redirect


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """连接已核验 IP 并仍按原主机名校验证书，避免域名二次解析漂移。"""

    def __init__(self, host: str, *, addresses: list[str], **kwargs: Any) -> None:
        super().__init__(host, **kwargs)
        self._addresses = addresses

    def connect(self) -> None:
        """依次尝试已固定地址建立 TLS 连接；SNI 与证书校验沿用原主机名。"""
        last_error: OSError | None = None
        for address in self._addresses:
            try:
                self.sock = socket.create_connection(
                    (address, self.port), self.timeout, self.source_address
                )
                break
            except OSError as exc:
                last_error = exc
        else:
            raise last_error or OSError("来源域名无法连接")
        if self._tunnel_host:
            self._tunnel()
        server_hostname = self._tunnel_host or self.host
        self.sock = self._context.wrap_socket(self.sock, server_hostname=server_hostname)


class _SafeHTTPSHandler(HTTPSHandler):
    """只连接核验过的地址；每跳仅解析一次 DNS，并受下载总时限约束。"""

    def __init__(self, allowed_domains: set[str], *, deadline: float) -> None:
        super().__init__(context=ssl.create_default_context())
        self.allowed_domains = allowed_domains
        self.deadline = deadline

    def https_open(self, req):
        """为本次请求固定解析结果，阻止 urllib 建连时再次解析域名。"""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ImportFailure("TIMEOUT", "下载来源制品超时")
        hostname = _validate_download_url(req.full_url, self.allowed_domains)
        pinned = getattr(req, "_pinned_download_target", None)
        if isinstance(pinned, tuple) and pinned[0] == hostname:
            addresses = list(pinned[1])
        else:
            _, addresses = _resolve_safe_download_target(
                req.full_url, self.allowed_domains,
                timeout_s=min(IMPORT_DNS_TIMEOUT_S, remaining),
            )

        def connection_class(host: str, **kwargs: Any) -> _PinnedHTTPSConnection:
            return _PinnedHTTPSConnection(host, addresses=addresses, **kwargs)

        return self.do_open(connection_class, req, context=self._context)


def _download_artifact(url: str, allowed_domains: set[str]) -> bytes:
    """下载受限大小的单个制品，超限与网络异常按统一错误码归类。"""
    deadline = time.monotonic() + IMPORT_DOWNLOAD_TIMEOUT_S
    _validate_download_url(url, allowed_domains)
    request = Request(
        url, headers={"User-Agent": "ai-eval-platform-dataset-import/1.0"}
    )
    opener = build_opener(
        ProxyHandler({}),
        _SafeHTTPSHandler(allowed_domains, deadline=deadline),
        _SafeRedirectHandler(allowed_domains, deadline=deadline),
    )
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ImportFailure("TIMEOUT", "下载来源制品超时")
        with opener.open(request, timeout=min(30.0, remaining)) as response:
            chunks: list[bytes] = []
            total = 0
            # read1 有数据即返回，配合墙钟 deadline 防止慢速滴流绕过读超时。
            read_chunk = getattr(response, "read1", response.read)
            while True:
                if time.monotonic() > deadline:
                    raise ImportFailure("TIMEOUT", "下载来源制品超时")
                chunk = read_chunk(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > IMPORT_MAX_ARTIFACT_BYTES:
                    raise ImportFailure("VALIDATION", "来源制品超过 50MB 上限")
                chunks.append(chunk)
            content = b"".join(chunks)
    except ImportFailure:
        raise
    except TimeoutError as exc:
        raise ImportFailure("TIMEOUT", "下载来源制品超时") from exc
    except HTTPError as exc:
        raise ImportFailure("UPSTREAM", "来源制品服务返回异常状态") from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise ImportFailure("TIMEOUT", "下载来源制品超时") from exc
        raise ImportFailure("UPSTREAM", "无法获取来源制品") from exc
    except OSError as exc:
        raise ImportFailure("UPSTREAM", "无法获取来源制品") from exc
    if len(content) > IMPORT_MAX_ARTIFACT_BYTES:
        raise ImportFailure("VALIDATION", "来源制品超过 50MB 上限")
    return content


def _iter_artifact_rows(content: bytes, parser_kind: str):
    """逐行产出制品行，避免把最多 50MB 的 CSV/JSONL 整体物化成对象列表。"""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFailure("VALIDATION", "来源制品必须使用 UTF-8 编码") from exc
    emitted = 0
    if parser_kind == "jsonl":
        for line_no, line in enumerate(io.StringIO(text), start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ImportFailure(
                    "VALIDATION", f"来源制品第 {line_no} 行不是合法 JSON"
                ) from exc
            if not isinstance(value, dict):
                raise ImportFailure(
                    "VALIDATION", f"来源制品第 {line_no} 行必须是 JSON 对象"
                )
            emitted += 1
            yield value
    elif parser_kind == "csv":
        # 严格 CSV 语法：未闭合引号、引号后非法字符或超大单元格都拒绝整份制品，
        # 不能用宽松解析把损坏行合并后写入 staging。
        reader = csv.DictReader(io.StringIO(text), strict=True)
        try:
            if not reader.fieldnames:
                raise ImportFailure("VALIDATION", "来源 CSV 缺少表头")
            for row in reader:
                if None in row:
                    # 数据行列数多于表头时 DictReader 把溢出值放进 None 键，显式拒绝。
                    raise ImportFailure("VALIDATION", "来源 CSV 数据行列数超过表头列数")
                emitted += 1
                yield dict(row)
        except csv.Error as exc:
            raise ImportFailure(
                "VALIDATION", "来源 CSV 格式无效或单元格超过解析上限"
            ) from exc
    else:
        raise ImportFailure("VALIDATION", "未注册的受控解析器")
    if not emitted:
        raise ImportFailure("VALIDATION", "来源制品没有可导入行")


def _parse_artifact(content: bytes, parser_kind: str) -> list[dict[str, Any]]:
    """解析固定 JSONL/CSV 格式；格式错误整体拒绝，不静默丢弃问题行。

    保留列表返回供既有测试/调用方使用；导入主路径应使用 ``_iter_artifact_rows``
    流式消费，避免大制品在筛选前就展开成百万级 Python 对象。
    """
    return list(_iter_artifact_rows(content, parser_kind))


def _source_split(raw: dict[str, Any], artifact: dict[str, Any]) -> Any:
    """优先读取行级 split；缺失时使用制品级固定 split。"""
    return raw.get("split") if raw.get("split") is not None else artifact.get("split")


def _is_selected(
    raw: dict[str, Any], artifact: dict[str, Any], manifest: dict[str, Any]
) -> bool:
    """按冻结 split 和精确 filters 筛选行，筛选表达式不支持用户自定义代码。"""
    split = _source_split(raw, artifact)
    if not isinstance(split, str) or not split.strip():
        raise ImportFailure("VALIDATION", "来源制品行缺少可验证的 split")
    if split not in set(manifest.get("splits") or []):
        return False
    for key, expected in (manifest.get("filters") or {}).items():
        actual = raw.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def _normalise_row(
    raw: dict[str, Any], row_no: int, provenance: dict[str, Any]
) -> DatasetImportRow:
    """将不同公开问答字段规约为平台 staging 三元组并保留其它字段为 extras。"""
    question = str(raw.get("question") or raw.get("q") or raw.get("prompt") or "")
    reference_value = raw.get("reference", raw.get("answer", raw.get("r", "")))
    reference = str(reference_value if reference_value is not None else "")
    context_value = raw.get("context", raw.get("c"))
    context = str(context_value) if context_value is not None else None
    extras = {
        key: value
        for key, value in raw.items()
        if key
        not in {
            "question", "q", "prompt", "reference", "answer", "r", "context", "c",
            # 平台行字段不能由来源覆盖：staging id 是审核/发布的稳定主键，
            # row_status/warnings/provenance 由平台维护，来源同名业务列只保留在
            # 来源文件本身，不进入 extras。
            "id", "dataset_id", "row_no", "row_status", "warnings", "provenance",
            "pending_complete", "source_case_id",
        }
    }
    warnings: list[str] = []
    if not question.strip():
        warnings.append("question_missing")
    if not reference.strip():
        warnings.append("reference_missing")
    canonical = json.dumps(
        {
            "question": question,
            "reference": reference,
            "context": context,
            "extras": extras,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return DatasetImportRow(
        import_id="",
        row_no=row_no,
        question=question,
        reference=reference,
        context=context,
        extras=extras,
        provenance=provenance,
        warnings=warnings,
        content_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    )


def _update_lease(
    db: Session, job: DatasetImport, lease_token: str, *, stage: str
) -> None:
    """仅当前持有者可推进作业阶段或延长租约，防止恢复 Worker 覆盖新尝试。"""
    if job.lease_token != lease_token or job.status not in IN_PROGRESS_STATUSES:
        raise ImportFailure("CONCURRENCY", "导入租约已失效")
    job.stage = stage
    job.status = stage
    job.lease_expires_at = utcnow() + timedelta(seconds=IMPORT_LEASE_SECONDS)
    attempt = (
        db.query(DatasetImportAttempt)
        .filter(
            DatasetImportAttempt.import_id == job.id,
            DatasetImportAttempt.lease_token == lease_token,
        )
        .first()
    )
    if attempt:
        attempt.stage = stage
    db.commit()


def _heartbeat_lease(import_id: str, lease_token: str) -> bool:
    """单次延长当前租约；只更新仍由该令牌持有的进行中作业。"""
    db = SessionLocal()
    try:
        result = db.execute(
            update(DatasetImport)
            .where(
                DatasetImport.id == import_id,
                DatasetImport.lease_token == lease_token,
                DatasetImport.status.in_(IN_PROGRESS_STATUSES),
            )
            .values(lease_expires_at=utcnow() + timedelta(seconds=IMPORT_LEASE_SECONDS))
            .execution_options(synchronize_session=False)
        )
        db.commit()
        return (result.rowcount or 0) > 0
    except Exception as exc:
        db.rollback()
        print(
            f"[worker] dataset import heartbeat failed import={import_id} type={type(exc).__name__}",
            flush=True,
        )
        return True
    finally:
        db.close()


def _lease_heartbeat_loop(import_id: str, lease_token: str, stop: threading.Event) -> None:
    """下载/解析期间后台定时续租，租约失效后退出。"""
    while not stop.wait(IMPORT_LEASE_HEARTBEAT_SECONDS):
        if not _heartbeat_lease(import_id, lease_token):
            return


def _fail_dataset_import(
    import_id: str, lease_token: str, failure: ImportFailure
) -> None:
    """以租约令牌条件收束失败，避免旧 Worker 把已重试作业错误置失败。"""
    db = SessionLocal()
    try:
        job = (
            db.query(DatasetImport)
            .filter(
                DatasetImport.id == import_id, DatasetImport.lease_token == lease_token
            )
            .with_for_update()
            .first()
        )
        if not job:
            return
        job.status = "failed"
        job.stage = "failed"
        job.error = {"code": failure.code, "message": failure.message}
        _finish_attempt(db, job, error_code=failure.code, error_summary=failure.message)
        job.lease_token = None
        job.lease_owner = None
        job.lease_expires_at = None
        db.commit()
    finally:
        db.close()


def run_dataset_import(import_id: str, lease_token: str) -> None:
    """执行一次已领取导入：下载验真、解析筛选、写 staging，失败时安全收束。"""
    db = SessionLocal()
    stop_heartbeat = threading.Event()
    heartbeat_thread: threading.Thread | None = None
    try:
        job = (
            db.query(DatasetImport)
            .filter(
                DatasetImport.id == import_id, DatasetImport.lease_token == lease_token
            )
            .with_for_update()
            .first()
        )
        if not job:
            return
        # 消费前复查发起账号：与 testcase / 页面 AI 作业保持同一治理口径，
        # 账号停用或删除后排队/在途导入不得继续下载外部制品并写入 staging。
        actor = db.get(User, job.created_by)
        if actor is None or actor.disabled:
            raise ImportFailure("NOT_FOUND", "导入发起账号不可用，作业未执行")
        if job.required_capability != "dataset:import":
            raise ImportFailure("DENIED", "导入发起账号权限不足，作业未执行")
        if not has_role(actor, ROLE_OWNER):
            raise ImportFailure("DENIED", "导入发起账号权限不足，作业未执行")
        manifest = job.manifest or {}
        parser_kind = SUPPORTED_PARSERS.get(str(manifest.get("parser_id") or ""))
        if not parser_kind:
            raise ImportFailure("VALIDATION", "当前 release 未配置受支持的受控解析器")
        release_manifest = manifest.get("release_manifest")
        artifacts = (
            release_manifest.get("artifacts")
            if isinstance(release_manifest, dict)
            else None
        )
        if not isinstance(artifacts, list) or not artifacts:
            raise ImportFailure("VALIDATION", "冻结 manifest 缺少制品清单")
        if len(artifacts) > DATASET_IMPORT_MAX_ARTIFACTS:
            raise ImportFailure(
                "VALIDATION",
                f"冻结 manifest 制品数量超过上限（{DATASET_IMPORT_MAX_ARTIFACTS} 个）",
            )
        catalog_entry = manifest.get("catalog_entry")
        allowed_domains = (
            set(catalog_entry.get("allowed_domains") or [])
            if isinstance(catalog_entry, dict)
            else set()
        )
        if not allowed_domains:
            raise ImportFailure("VALIDATION", "冻结 manifest 缺少来源允许域名")
        _update_lease(db, job, lease_token, stage="downloading")
        heartbeat_thread = threading.Thread(
            target=_lease_heartbeat_loop,
            args=(import_id, lease_token, stop_heartbeat),
            daemon=True,
        )
        heartbeat_thread.start()
        parsed_rows: list[DatasetImportRow] = []
        artifact_records: list[tuple[str, str, int, str | None]] = []
        for artifact_index, artifact in enumerate(artifacts, start=1):
            if artifact_index > 1:
                # 每个制品下载最长 120s；多分片连续处理时逐件续租，避免健康作业
                # 在 15 分钟租约到期后被其他 Worker 重新排队或判超时。
                _update_lease(db, job, lease_token, stage="downloading")
            if not isinstance(artifact, dict) or not isinstance(
                artifact.get("url"), str
            ):
                raise ImportFailure("VALIDATION", "冻结 manifest 包含无效制品")
            content = _download_artifact(artifact["url"], allowed_domains)
            actual_sha256 = hashlib.sha256(content).hexdigest()
            if actual_sha256.lower() != str(artifact.get("sha256") or "").lower():
                raise ImportFailure("VALIDATION", "来源制品 SHA-256 校验失败")
            artifact_rows = _iter_artifact_rows(content, parser_kind)
            artifact_name = str(artifact.get("name") or f"artifact-{artifact_index}")
            artifact_records.append(
                (artifact_name, actual_sha256, len(content), artifact.get("media_type"))
            )
            for source_row_no, raw in enumerate(artifact_rows, start=1):
                if not _is_selected(raw, artifact, manifest):
                    continue
                if len(parsed_rows) >= IMPORT_MAX_ROWS:
                    raise ImportFailure("VALIDATION", "筛选后的导入行数超过 20000 上限")
                parsed_rows.append(
                    _normalise_row(
                        raw,
                        len(parsed_rows) + 1,
                        {
                            "artifact_name": artifact_name,
                            "artifact_sha256": actual_sha256,
                            "source_row_no": source_row_no,
                            # split 随来源快照冻结，staging 编辑不能伪造来源分组。
                            "split": _source_split(raw, artifact),
                            "release_manifest_hash": manifest.get(
                                "release_manifest_hash"
                            ),
                        },
                    )
                )
        if not parsed_rows:
            raise ImportFailure("VALIDATION", "筛选条件未产生可导入行")
        _update_lease(db, job, lease_token, stage="validating")
        _update_lease(db, job, lease_token, stage="parsing")
        # 解析完成后停止后台续租，最终写入阶段由主事务持锁核对租约后一次提交。
        stop_heartbeat.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=2)
        # 写 staging 前重新持行锁核对租约令牌，避免过期/被回收后的迟到结果覆盖新尝试。
        locked = (
            db.query(DatasetImport)
            .populate_existing()
            .filter(
                DatasetImport.id == import_id,
                DatasetImport.lease_token == lease_token,
                DatasetImport.status.in_(IN_PROGRESS_STATUSES),
            )
            .with_for_update()
            .first()
        )
        if locked is None:
            raise ImportFailure("CONCURRENCY", "导入租约已失效")
        job = locked
        # 下载/解析可能持续数分钟：最终落 staging 前持锁复查当前账号与角色，
        # 不能沿用消费前的内存对象，也不能在停用/降级后继续提交未审核数据。
        actor = (
            db.query(User)
            .filter(User.id == job.created_by)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if actor is None or actor.disabled:
            raise ImportFailure("NOT_FOUND", "导入发起账号不可用，作业未执行")
        if job.required_capability != "dataset:import" or not has_role(actor, ROLE_OWNER):
            raise ImportFailure("DENIED", "导入发起账号权限不足，作业未执行")
        db.query(DatasetImportRow).filter(DatasetImportRow.import_id == job.id).delete(
            synchronize_session=False
        )
        db.query(DatasetSourceArtifact).filter(
            DatasetSourceArtifact.import_id == job.id
        ).delete(synchronize_session=False)
        for artifact_name, digest, size_bytes, media_type in artifact_records:
            db.add(
                DatasetSourceArtifact(
                    import_id=job.id,
                    artifact_name=artifact_name,
                    sha256=digest,
                    size_bytes=size_bytes,
                    media_type=media_type,
                )
            )
        for row in parsed_rows:
            row.import_id = job.id
            db.add(row)
        job.status = "review_ready"
        job.stage = "review_ready"
        job.staging_revision += 1
        job.summary = {
            "source_rows": len(parsed_rows),
            "artifact_count": len(artifact_records),
            "warning_rows": sum(1 for row in parsed_rows if row.warnings),
        }
        _finish_attempt(db, job)
        job.lease_token = None
        job.lease_owner = None
        job.lease_expires_at = None
        db.commit()
    except ImportFailure as exc:
        db.rollback()
        _fail_dataset_import(import_id, lease_token, exc)
    except Exception as exc:
        db.rollback()
        _fail_dataset_import(
            import_id, lease_token, ImportFailure("INTERNAL", "导入执行失败")
        )
        print(
            f"[worker] dataset import failed import={import_id} type={type(exc).__name__}",
            flush=True,
        )
    finally:
        stop_heartbeat.set()
        if heartbeat_thread is not None and heartbeat_thread.is_alive():
            heartbeat_thread.join(timeout=2)
        db.close()
