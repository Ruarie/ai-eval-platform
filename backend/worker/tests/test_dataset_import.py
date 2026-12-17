"""受控数据集导入的纯函数回归测试。"""

import hashlib
import json
import time
from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import dataset_import
from app.dataset_import import (
    ImportFailure,
    _assert_safe_download_url,
    _is_selected,
    _normalise_row,
    _parse_artifact,
)


def test_jsonl_parser_and_frozen_filters_keep_matching_row():
    """JSONL 解析后必须按冻结 split/筛选条件保留且保留原始扩展字段。"""
    rows = _parse_artifact(
        b'{"split":"test","question":"Q","reference":"A","difficulty":"hard"}\n',
        "jsonl",
    )

    assert _is_selected(rows[0], {}, {"splits": ["test"], "filters": {"difficulty": "hard"}})
    row = _normalise_row(rows[0], 1, {"artifact_name": "unit"})
    assert row.question == "Q"
    assert row.reference == "A"
    assert row.extras == {"split": "test", "difficulty": "hard"}
    assert len(row.content_sha256) == 64


def test_invalid_jsonl_is_validation_failure():
    """来源格式损坏必须整体拒绝，不能静默跳过失真的样本。"""
    with pytest.raises(ImportFailure, match="合法 JSON") as exc_info:
        _parse_artifact(b"not-json\n", "jsonl")

    assert exc_info.value.code == "VALIDATION"


def test_private_source_address_is_rejected_before_download():
    """即使域名位于目录允许清单，私网 IP 也不得由 Worker 访问。"""
    with pytest.raises(ImportFailure, match="不安全网络地址") as exc_info:
        _assert_safe_download_url("https://127.0.0.1/artifact.jsonl", {"127.0.0.1"})

    assert exc_info.value.code == "VALIDATION"


def test_row_without_split_is_rejected_before_staging():
    """导入请求已选择 split 时，来源行不能以缺失 split 绕过冻结筛选。"""
    with pytest.raises(ImportFailure, match="缺少可验证的 split") as exc_info:
        _is_selected({"question": "Q", "reference": "A"}, {}, {"splits": ["test"]})

    assert exc_info.value.code == "VALIDATION"


def test_reserved_source_columns_do_not_override_platform_fields():
    """来源自带的 id/row_no/warnings 等列不能进入 extras 覆盖平台稳定字段。"""
    row = _normalise_row(
        {
            "question": "Q",
            "reference": "A",
            "id": "source-id",
            "row_no": 99,
            "warnings": ["source-warning"],
            "provenance": {"source": "unit"},
            "difficulty": "hard",
        },
        1,
        {"artifact_name": "unit"},
    )
    assert row.extras == {"difficulty": "hard"}


def test_run_dataset_import_renews_lease_per_artifact(tmp_path, monkeypatch):
    """多制品导入逐件续租，并在最终写入前复核租约后完成 review_ready。"""
    from app.models import (
        DatasetImport,
        DatasetImportAttempt,
        DatasetImportRow,
        DatasetSourceArtifact,
        User,
        utcnow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'import.db'}")
    for model in (User, DatasetImport, DatasetImportAttempt, DatasetImportRow, DatasetSourceArtifact):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    artifacts = []
    payloads = {}
    for name, question in (("a", "第一问"), ("b", "第二问")):
        content = (json.dumps({"split": "test", "question": question, "reference": "答案"}, ensure_ascii=False) + "\n").encode()
        digest = hashlib.sha256(content).hexdigest()
        url = f"https://data.example/{name}.jsonl"
        payloads[url] = content
        artifacts.append({"url": url, "sha256": digest, "name": name, "split": "test"})
    manifest = {
        "parser_id": "jsonl-qa-v1",
        "release_manifest_hash": "hash",
        "splits": ["test"],
        "filters": {},
        "release_manifest": {"artifacts": artifacts},
        "catalog_entry": {"allowed_domains": ["data.example"]},
    }
    with factory.begin() as db:
        db.add(User(id="owner", username="owner", password_hash="x", role="owner"))
        db.add(DatasetImport(
            id="import-1", dataset_id="ds", catalog_release_id="rel",
            request_fingerprint="fp", manifest=manifest, manifest_hash="hash",
            status="downloading", stage="downloading", attempt=1,
            lease_token="token", lease_owner="worker", lease_expires_at=utcnow() + timedelta(minutes=15),
            created_by="owner",
        ))
        db.add(DatasetImportAttempt(
            import_id="import-1", attempt_no=1, lease_token="token", worker_id="worker", stage="downloading",
        ))
    calls = []
    original_update = dataset_import._update_lease

    def tracking_update(db, job, lease_token, *, stage):
        """记录每次续租阶段，再执行真实租约更新。"""
        calls.append(stage)
        return original_update(db, job, lease_token, stage=stage)

    monkeypatch.setattr(dataset_import, "SessionLocal", factory)
    monkeypatch.setattr(dataset_import, "_download_artifact", lambda url, _allowed: payloads[url])
    monkeypatch.setattr(dataset_import, "_update_lease", tracking_update)

    dataset_import.run_dataset_import("import-1", "token")

    with factory() as db:
        job = db.get(DatasetImport, "import-1")
        assert job.status == "review_ready" and job.stage == "review_ready"
        assert job.staging_revision == 1 and job.lease_token is None
        assert db.query(DatasetImportRow).filter(DatasetImportRow.import_id == "import-1").count() == 2
        assert db.query(DatasetSourceArtifact).filter(DatasetSourceArtifact.import_id == "import-1").count() == 2
        assert calls == ["downloading", "downloading", "validating", "parsing"]
    engine.dispose()


def test_run_dataset_import_heartbeat_keeps_lease_alive_during_download(tmp_path, monkeypatch):
    """单制品长时间下载期间后台心跳持续续租，避免租约在下载中被回收。"""
    from app.models import (
        DatasetImport,
        DatasetImportAttempt,
        DatasetImportRow,
        DatasetSourceArtifact,
        User,
        utcnow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'heartbeat.db'}")
    for model in (User, DatasetImport, DatasetImportAttempt, DatasetImportRow, DatasetSourceArtifact):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    content = (json.dumps({"split": "test", "question": "慢下载", "reference": "答案"}, ensure_ascii=False) + "\n").encode()
    digest = hashlib.sha256(content).hexdigest()
    url = "https://data.example/slow.jsonl"
    manifest = {
        "parser_id": "jsonl-qa-v1",
        "release_manifest_hash": "hash",
        "splits": ["test"],
        "filters": {},
        "release_manifest": {"artifacts": [{"url": url, "sha256": digest, "name": "slow", "split": "test"}]},
        "catalog_entry": {"allowed_domains": ["data.example"]},
    }
    with factory.begin() as db:
        db.add(User(id="owner", username="owner", password_hash="x", role="owner"))
        db.add(DatasetImport(
            id="import-hb", dataset_id="ds", catalog_release_id="rel",
            request_fingerprint="fp", manifest=manifest, manifest_hash="hash",
            status="downloading", stage="downloading", attempt=1,
            lease_token="token", lease_owner="worker", lease_expires_at=utcnow() + timedelta(minutes=15),
            created_by="owner",
        ))
        db.add(DatasetImportAttempt(
            import_id="import-hb", attempt_no=1, lease_token="token", worker_id="worker", stage="downloading",
        ))
    beats = []
    original_heartbeat = dataset_import._heartbeat_lease

    def tracking_heartbeat(import_id, lease_token):
        """记录后台续租调用，再执行真实更新。"""
        beats.append((import_id, lease_token))
        return original_heartbeat(import_id, lease_token)

    def slow_download(_url, _allowed):
        """模拟长时间单制品下载，等待后台心跳至少完成一次再返回。"""
        deadline = time.monotonic() + 2.0
        while not beats and time.monotonic() < deadline:
            time.sleep(0.005)
        assert beats, "下载期间后台心跳未触发"
        return content

    monkeypatch.setattr(dataset_import, "SessionLocal", factory)
    monkeypatch.setattr(dataset_import, "_download_artifact", slow_download)
    monkeypatch.setattr(dataset_import, "_heartbeat_lease", tracking_heartbeat)
    monkeypatch.setattr(dataset_import, "IMPORT_LEASE_HEARTBEAT_SECONDS", 0.005)

    dataset_import.run_dataset_import("import-hb", "token")

    assert beats and all(item == ("import-hb", "token") for item in beats)
    with factory() as db:
        job = db.get(DatasetImport, "import-hb")
        assert job.status == "review_ready" and job.lease_token is None
        assert db.query(DatasetImportRow).filter(DatasetImportRow.import_id == "import-hb").count() == 1
    engine.dispose()


def test_dns_resolution_timeout_is_import_timeout(monkeypatch):
    """域名解析挂起时按 TIMEOUT 安全失败，不能无限占用导入线程。"""

    def slow_resolve(*_args, **_kwargs):
        """模拟挂起的系统 DNS 解析。"""
        time.sleep(0.08)
        return []

    monkeypatch.setattr(dataset_import.socket, "getaddrinfo", slow_resolve)
    with pytest.raises(ImportFailure, match="解析超时") as exc_info:
        _assert_safe_download_url("https://slow.example/a.jsonl", {"slow.example"}, timeout_s=0.01)
    assert exc_info.value.code == "TIMEOUT"


def test_redirect_handler_rejects_link_local_and_expired(monkeypatch):
    """重定向目标复用私网校验，且超过总时限后直接按 TIMEOUT 拒绝。"""

    monkeypatch.setattr(
        dataset_import.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (dataset_import.socket.AF_INET, dataset_import.socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))
        ],
    )
    handler = dataset_import._SafeRedirectHandler({"metadata.example"})
    with pytest.raises(ImportFailure, match="不安全网络地址") as exc_info:
        handler.redirect_request(None, None, 302, "", {}, "https://metadata.example/latest")
    assert exc_info.value.code == "VALIDATION"
    expired = dataset_import._SafeRedirectHandler({"data.example"}, deadline=time.monotonic() - 1)
    with pytest.raises(ImportFailure, match="下载来源制品超时") as exc_info:
        expired.redirect_request(None, None, 302, "", {}, "https://data.example/next")
    assert exc_info.value.code == "TIMEOUT"


def test_redirect_handler_pins_validated_addresses(monkeypatch):
    """重定向跳只解析一次并固定 IP，后续请求无需再次解析域名。"""
    calls = []

    def fake_resolve(hostname, _timeout):
        """记录解析调用并返回固定测试地址。"""
        calls.append(hostname)
        return [(dataset_import.socket.AF_INET, dataset_import.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(dataset_import, "_resolve_addresses", fake_resolve)
    handler = dataset_import._SafeRedirectHandler({"data.example"})
    request = dataset_import.Request("https://data.example/start")
    redirect = handler.redirect_request(
        request, None, 302, "Found",
        {"Location": "https://data.example/next"}, "https://data.example/next",
    )
    assert calls == ["data.example"]
    assert redirect._pinned_download_target == ("data.example", ["93.184.216.34"])


def test_pinned_https_connection_uses_resolved_ip_and_original_sni(monkeypatch):
    """固定连接直接使用已核验 IP，TLS SNI/证书校验仍使用原主机名。"""
    events = []

    class FakeSocket:
        """最小 socket 替身，记录 TLS 包装。"""

        def close(self):
            """关闭替身无副作用。"""

    class FakeContext:
        """记录 server_hostname 的 TLS 上下文替身。"""

        def wrap_socket(self, sock, server_hostname=None):
            events.append(("tls", server_hostname))
            return sock

    def fake_create_connection(address, timeout=None, source_address=None):
        events.append(("connect", address, timeout, source_address))
        return FakeSocket()

    monkeypatch.setattr(dataset_import.socket, "create_connection", fake_create_connection)
    connection = dataset_import._PinnedHTTPSConnection(
        "data.example", addresses=["93.184.216.34"], context=FakeContext(), timeout=5,
    )
    connection.connect()
    assert events[0] == ("connect", ("93.184.216.34", 443), 5, None)
    assert events[1] == ("tls", "data.example")


@pytest.mark.parametrize(
    "content",
    [
        b'question,reference\n"unclosed,answer\n',
        b'question,reference\n"q"x,answer\n',
        b'"question,reference\nq,r\n',
        b"question,reference\nq," + b"a" * 131073 + b"\n",
    ],
    ids=["unclosed_quote", "trailing_char", "bad_header", "huge_cell"],
)
def test_malformed_csv_artifact_is_validation_failure(content: bytes):
    """来源 CSV 损坏引号、坏表头或超大单元格必须整份拒绝为 VALIDATION。"""
    with pytest.raises(ImportFailure) as exc_info:
        _parse_artifact(content, "csv")
    assert exc_info.value.code == "VALIDATION"


def test_overflow_csv_columns_are_rejected():
    """数据行列数多于表头时显式拒绝，不把溢出值放进 None 键。"""
    with pytest.raises(ImportFailure, match="列数超过表头") as exc_info:
        _parse_artifact(b"question,reference\nq,answer,extra\n", "csv")
    assert exc_info.value.code == "VALIDATION"


def test_valid_csv_artifact_keeps_multiline_quoted_fields():
    """合法引号内逗号、转义引号与换行仍完整保留。"""
    content = (
        "question,reference\n"
        '"问,带逗号","答 ""引号""\n第二行"\n'
        "普通问,普通答\n"
    ).encode()
    rows = _parse_artifact(content, "csv")
    assert rows == [
        {"question": "问,带逗号", "reference": '答 "引号"\n第二行'},
        {"question": "普通问", "reference": "普通答"},
    ]


def test_run_dataset_import_rejects_malformed_csv_without_staging(tmp_path, monkeypatch):
    """来源 CSV 损坏时作业收束为 failed/VALIDATION，不写入任何 staging 行或制品记录。"""
    from app.models import (
        DatasetImport,
        DatasetImportAttempt,
        DatasetImportRow,
        DatasetSourceArtifact,
        User,
        utcnow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'bad-csv.db'}")
    for model in (User, DatasetImport, DatasetImportAttempt, DatasetImportRow, DatasetSourceArtifact):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    content = b'question,reference\n"unclosed,answer\n'
    digest = hashlib.sha256(content).hexdigest()
    url = "https://data.example/bad.csv"
    manifest = {
        "parser_id": "csv-qa-v1",
        "release_manifest_hash": "hash",
        "splits": ["test"],
        "filters": {},
        "release_manifest": {
            "artifacts": [{"url": url, "sha256": digest, "name": "bad", "split": "test"}]
        },
        "catalog_entry": {"allowed_domains": ["data.example"]},
    }
    with factory.begin() as db:
        db.add(User(id="owner", username="owner", password_hash="x", role="owner"))
        db.add(DatasetImport(
            id="import-bad", dataset_id="ds", catalog_release_id="rel",
            request_fingerprint="fp", manifest=manifest, manifest_hash="hash",
            status="downloading", stage="downloading", attempt=1,
            lease_token="token", lease_owner="worker",
            lease_expires_at=utcnow() + timedelta(minutes=15),
            created_by="owner",
        ))
        db.add(DatasetImportAttempt(
            import_id="import-bad", attempt_no=1, lease_token="token",
            worker_id="worker", stage="downloading",
        ))
    monkeypatch.setattr(dataset_import, "SessionLocal", factory)
    monkeypatch.setattr(dataset_import, "_download_artifact", lambda _url, _allowed: content)

    dataset_import.run_dataset_import("import-bad", "token")

    with factory() as db:
        job = db.get(DatasetImport, "import-bad")
        assert job.status == "failed" and job.stage == "failed"
        assert job.error == {"code": "VALIDATION", "message": "来源 CSV 格式无效或单元格超过解析上限"}
        assert db.query(DatasetImportRow).filter(DatasetImportRow.import_id == "import-bad").count() == 0
        assert db.query(DatasetSourceArtifact).count() == 0
    engine.dispose()


@pytest.mark.parametrize("mutation", ["disabled", "missing-user", "wrong-capability"])
def test_run_dataset_import_stops_when_creator_unavailable(tmp_path, monkeypatch, mutation):
    """停用/缺失账号以 NOT_FOUND 收束；能力码不匹配以 DENIED 收束且都不产生副作用。"""
    from app.models import (
        DatasetImport,
        DatasetImportAttempt,
        DatasetImportRow,
        DatasetSourceArtifact,
        User,
        utcnow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / f'actor-{mutation}.db'}")
    for model in (User, DatasetImport, DatasetImportAttempt, DatasetImportRow, DatasetSourceArtifact):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    manifest = {
        "parser_id": "jsonl-qa-v1",
        "release_manifest_hash": "hash",
        "splits": ["test"],
        "filters": {},
        "release_manifest": {"artifacts": [{"url": "https://data.example/a.jsonl", "sha256": "x", "name": "a"}]},
        "catalog_entry": {"allowed_domains": ["data.example"]},
    }
    with factory.begin() as db:
        if mutation == "disabled":
            db.add(User(id="owner", username="owner", password_hash="x", disabled=True))
        elif mutation == "wrong-capability":
            db.add(User(id="owner", username="owner", password_hash="x", role="owner"))
        db.add(DatasetImport(
            id="import-actor", dataset_id="ds", catalog_release_id="rel",
            request_fingerprint="fp", manifest=manifest, manifest_hash="hash",
            status="downloading", stage="downloading", attempt=1,
            lease_token="token", lease_owner="worker",
            lease_expires_at=utcnow() + timedelta(minutes=15),
            created_by="owner",
            required_capability=(
                "account:active" if mutation == "wrong-capability" else "dataset:import"
            ),
        ))
        db.add(DatasetImportAttempt(
            import_id="import-actor", attempt_no=1, lease_token="token",
            worker_id="worker", stage="downloading",
        ))
    monkeypatch.setattr(dataset_import, "SessionLocal", factory)
    monkeypatch.setattr(
        dataset_import, "_download_artifact",
        lambda *_a, **_k: pytest.fail("不可用账号不得下载外部制品"),
    )

    dataset_import.run_dataset_import("import-actor", "token")

    with factory() as db:
        job = db.get(DatasetImport, "import-actor")
        assert job.status == "failed" and job.stage == "failed"
        expected_code = "DENIED" if mutation == "wrong-capability" else "NOT_FOUND"
        expected_message = "权限不足" if mutation == "wrong-capability" else "发起账号不可用"
        assert job.error and job.error["code"] == expected_code
        assert expected_message in job.error["message"]
        assert db.query(DatasetImportRow).filter(DatasetImportRow.import_id == "import-actor").count() == 0
        assert db.query(DatasetSourceArtifact).count() == 0
    engine.dispose()


def test_run_dataset_import_rechecks_creator_after_download_before_staging(tmp_path, monkeypatch):
    """下载期间发起账号被停用：最终落 staging 前必须以 NOT_FOUND 收束且不写行。"""
    from app.models import (
        DatasetImport,
        DatasetImportAttempt,
        DatasetImportRow,
        DatasetSourceArtifact,
        User,
        utcnow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'actor-late.db'}")
    for model in (User, DatasetImport, DatasetImportAttempt, DatasetImportRow, DatasetSourceArtifact):
        model.__table__.create(engine)
    factory = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    content = (
        json.dumps({"split": "test", "question": "延迟停用", "reference": "不应落库"}, ensure_ascii=False)
        + "\n"
    ).encode()
    digest = hashlib.sha256(content).hexdigest()
    manifest = {
        "parser_id": "jsonl-qa-v1",
        "release_manifest_hash": "hash",
        "splits": ["test"],
        "filters": {},
        "release_manifest": {
            "artifacts": [{
                "url": "https://data.example/late.jsonl",
                "sha256": digest,
                "name": "late",
                "split": "test",
            }]
        },
        "catalog_entry": {"allowed_domains": ["data.example"]},
    }
    with factory.begin() as db:
        db.add(User(id="owner", username="owner", password_hash="x", role="owner"))
        db.add(DatasetImport(
            id="import-late",
            dataset_id="ds",
            catalog_release_id="rel",
            request_fingerprint="fp",
            manifest=manifest,
            manifest_hash="hash",
            status="downloading",
            stage="downloading",
            attempt=1,
            lease_token="token",
            lease_owner="worker",
            lease_expires_at=utcnow() + timedelta(minutes=15),
            created_by="owner",
            required_capability="dataset:import",
        ))
        db.add(DatasetImportAttempt(
            import_id="import-late",
            attempt_no=1,
            lease_token="token",
            worker_id="worker",
            stage="downloading",
        ))

    def download_and_disable(_url, _allowed):
        with factory.begin() as other:
            other.get(User, "owner").disabled = True
        return content

    monkeypatch.setattr(dataset_import, "SessionLocal", factory)
    monkeypatch.setattr(dataset_import, "_download_artifact", download_and_disable)
    dataset_import.run_dataset_import("import-late", "token")

    with factory() as db:
        job = db.get(DatasetImport, "import-late")
        assert job.status == "failed" and job.error["code"] == "NOT_FOUND"
        assert db.query(DatasetImportRow).filter(DatasetImportRow.import_id == "import-late").count() == 0
        assert db.query(DatasetSourceArtifact).count() == 0
    engine.dispose()
