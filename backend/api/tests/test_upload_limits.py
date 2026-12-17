"""上传大小、行数与并发闸门回归（不依赖真实数据库/服务）。

覆盖有界读取、上传并发闸门、数据集行数提前拒绝，以及上传路由在超限/损坏
CSV 下不读取、不写库且保留旧数据的行为。所有样例均为内存/临时 SQLite。
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, BigInteger, ForeignKeyConstraint, Integer, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import get_current_user
from app.errors import AppError, ErrorCode
from app.main import app
from app.models import AuditLog, Dataset, DatasetRow, User
from app.routers import cases, datasets
from app.upload_guard import UploadGate, read_upload_limited, upload_slot


class _FakeUpload:
    """最小 UploadFile 替身：记录 read 入参并返回预置字节。"""

    def __init__(self, content: bytes = b"", size: int | None = None, filename: str = "f.csv"):
        self._content = content
        self.size = size
        self.filename = filename
        self.read_calls: list[int] = []

    async def read(self, n: int = -1) -> bytes:
        """按上传契约最多返回 n 字节，并记录调用参数。"""
        self.read_calls.append(n)
        return self._content[:n] if n >= 0 else self._content


def _request():
    """上传测试不需要真实客户端地址。"""
    return SimpleNamespace(client=None)


@pytest.fixture(autouse=True)
def _reset_default_gate():
    """确认默认上传闸门在每个用例前后都处于空闲状态，避免用例互相影响。"""
    yield
    # 默认闸门容量为 1；若上一用例异常遗留占用，可通过一次成功进入/退出确认并释放。
    with upload_slot():
        pass


def _sqlite_factory():
    """建立上传路由所需最小 SQLite 表（JSONB→JSON、清除外键、共享单连接）。"""
    metadata = MetaData()
    for model in (User, Dataset, DatasetRow, AuditLog):
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                column.type = Integer()
            column.foreign_keys.clear()
        table.constraints = {
            constraint
            for constraint in table.constraints
            if not isinstance(constraint, ForeignKeyConstraint)
        }
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    return engine, sessionmaker(engine)


# ─── read_upload_limited ─────────────────────────────────────────────────


def test_read_upload_limited_rejects_declared_oversize_without_read():
    """声明大小已超限时不调用 read，直接抛出调用方原文案。"""
    upload = _FakeUpload(content=b"x" * 100, size=100)
    with pytest.raises(AppError) as error:
        asyncio.run(read_upload_limited(upload, 10, "文件过大"))
    assert error.value.code == ErrorCode.VALIDATION
    assert error.value.message == "文件过大"
    assert upload.read_calls == []


def test_read_upload_limited_reads_at_most_limit_plus_one():
    """大小未知时只读 limit+1 字节判超限，不整包读取。"""
    upload = _FakeUpload(content=b"x" * 11, size=None)
    with pytest.raises(AppError) as error:
        asyncio.run(read_upload_limited(upload, 10, "文件过大"))
    assert error.value.code == ErrorCode.VALIDATION
    assert upload.read_calls == [11]


def test_read_upload_limited_accepts_exact_limit():
    """恰好等于上限的文件应完整通过。"""
    upload = _FakeUpload(content=b"0123456789", size=None)
    assert asyncio.run(read_upload_limited(upload, 10, "文件过大")) == b"0123456789"
    assert upload.read_calls == [11]


# ─── UploadGate ──────────────────────────────────────────────────────────


def test_upload_gate_exhausted_and_released_after_exception():
    """闸门满额立即 RATE_LIMITED；异常退出后释放名额，可再次获取。"""
    gate = UploadGate(capacity=1)
    with gate.slot():
        with pytest.raises(AppError) as error:
            with gate.slot():
                pytest.fail("满额时不应进入第二个上传槽位")
        assert error.value.code == ErrorCode.RATE_LIMITED
        assert error.value.status_code == 429
    try:
        with gate.slot():
            raise RuntimeError("业务失败")
    except RuntimeError:
        pass
    with gate.slot():
        pass


def test_upload_slot_works_across_asyncio_runs():
    """默认闸门基于线程锁，可跨不同事件循环获取、拒绝与释放。"""

    async def use_once():
        """在一个独立事件循环内验证占用、拒绝与释放。"""
        with upload_slot():
            with pytest.raises(AppError) as error:
                with upload_slot():
                    pytest.fail("满额时不应进入第二个上传槽位")
            assert error.value.code == ErrorCode.RATE_LIMITED

    asyncio.run(use_once())
    asyncio.run(use_once())


# ─── 行数提前拒绝 ────────────────────────────────────────────────────────


def test_parse_upload_rows_rejects_rows_as_soon_as_limit_exceeded(monkeypatch):
    """达到行数上限立即拒绝，不继续解析后续行；空文件与坏 JSON 保持原口径。"""
    monkeypatch.setattr(datasets, "_UPLOAD_MAX_ROWS", 2)
    csv_content = b"question,reference\nq1,r1\nq2,r2\nq3,r3\n"
    with pytest.raises(AppError, match="行数超过上限") as csv_error:
        datasets._parse_upload_rows("ds.csv", csv_content)
    assert csv_error.value.code == ErrorCode.VALIDATION
    jsonl_content = (
        b'{"question":"q1","reference":"r1"}\n'
        b'{"question":"q2","reference":"r2"}\n'
        b'{"question":"q3","reference":"r3"}\n'
    )
    with pytest.raises(AppError, match="行数超过上限") as jsonl_error:
        datasets._parse_upload_rows("ds.jsonl", jsonl_content)
    assert jsonl_error.value.code == ErrorCode.VALIDATION
    with pytest.raises(AppError, match="文件内容为空"):
        datasets._parse_upload_rows("ds.jsonl", b"\n\n")
    with pytest.raises(AppError, match="不是合法 JSON"):
        datasets._parse_upload_rows("ds.jsonl", b"not-json\n")


# ─── 上传路由：超限与闸门满额 ────────────────────────────────────────────


def test_dataset_upload_rejects_oversized_before_parse(monkeypatch):
    """数据集上传超过限制时 400 VALIDATION，不解析、不触达数据库写入。"""
    parsed: list = []
    monkeypatch.setattr(datasets, "_get_dataset_or_404", lambda db, dataset_id: SimpleNamespace(
        id=dataset_id, active_version_id=None,
    ))
    monkeypatch.setattr(datasets, "_UPLOAD_MAX_BYTES", 16)
    monkeypatch.setattr(datasets, "_parse_upload_rows", lambda *args, **kwargs: parsed.append(args) or [])
    upload = _FakeUpload(content=b"x" * 32, size=None, filename="big.jsonl")
    with pytest.raises(AppError) as error:
        asyncio.run(datasets.upload_dataset_file(
            "ds-1", _request(), upload, db=object(), user=SimpleNamespace(id="u"),
        ))
    assert error.value.code == ErrorCode.VALIDATION
    assert error.value.message == "文件大小超过 50MB 上限"
    assert upload.read_calls == [17]
    assert parsed == []


def test_dataset_upload_gate_full_returns_429_without_read(monkeypatch):
    """并发闸门已满时立即 429 RATE_LIMITED，不读取上传流；测试替身隔离前置查库。"""
    monkeypatch.setattr(datasets, "_get_dataset_or_404", lambda db, dataset_id: SimpleNamespace(
        id=dataset_id, active_version_id=None,
    ))
    upload = _FakeUpload(content=b"{}", size=2, filename="a.jsonl")
    with upload_slot():
        with pytest.raises(AppError) as error:
            asyncio.run(datasets.upload_dataset_file(
                "ds-1", _request(), upload, db=object(), user=SimpleNamespace(id="u"),
            ))
    assert error.value.code == ErrorCode.RATE_LIMITED
    assert error.value.status_code == 429
    assert upload.read_calls == []


def test_case_import_rejects_oversized_before_parse(monkeypatch):
    """用例 Excel 导入超过限制时 400 VALIDATION，不调用解析器、不写库。"""
    parsed: list = []
    monkeypatch.setattr(cases, "IMPORT_MAX_BYTES", 16)
    monkeypatch.setattr(cases, "parse_cases_xlsx", lambda content: parsed.append(content) or ([], "xlsx", 0))
    upload = _FakeUpload(content=b"x" * 32, size=None, filename="cases.xlsx")
    with pytest.raises(AppError) as error:
        asyncio.run(cases.create_case_set_from_excel(
            None, upload, "新集", None, db=None, user=SimpleNamespace(id="u"),
        ))
    assert error.value.code == ErrorCode.VALIDATION
    assert error.value.message == "文件大小超过 10MB 上限"
    assert upload.read_calls == [17]
    assert parsed == []


def test_case_import_gate_full_returns_429_without_read():
    """用例导入在闸门满额时返回 429 且不读取文件。"""
    upload = _FakeUpload(content=b"x", size=1, filename="cases.xlsx")
    with upload_slot():
        with pytest.raises(AppError) as error:
            asyncio.run(cases.create_case_set_from_excel(
                None, upload, "新集", None, db=None, user=SimpleNamespace(id="u"),
            ))
    assert error.value.code == ErrorCode.RATE_LIMITED
    assert upload.read_calls == []


# ─── 损坏 CSV 不覆盖旧数据 ───────────────────────────────────────────────


def test_dataset_upload_rejects_malformed_csv_and_keeps_existing_rows():
    """损坏 CSV 返回 400 且旧行/版本/审计不变、不泄露内容；合法 CSV 仍能覆盖。"""
    engine, factory = _sqlite_factory()
    with factory.begin() as db:
        db.add(User(id="u", username="u", password_hash="x"))
        db.add(Dataset(id="ds-1", name="数据集", version=3, row_count=1, pending_complete_count=0))
        db.add(DatasetRow(dataset_id="ds-1", row_no=1, question="旧问", reference="旧答"))

    old_overrides = dict(app.dependency_overrides)

    def database():
        """每个请求独立会话，共享内存 SQLite 单连接。"""
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u")
    try:
        client = TestClient(app)
        bad = client.post(
            "/api/datasets/ds-1/upload",
            files={"file": ("bad.csv", b'question,reference\n"secret-unclosed,secret-answer\n', "text/csv")},
        )
        assert bad.status_code == 400, bad.text
        body = bad.json()
        assert body["code"] == "VALIDATION"
        assert "CSV 格式无效" in body["message"]
        assert "secret" not in body["message"]
        with factory() as db:
            dataset = db.get(Dataset, "ds-1")
            assert dataset.version == 3 and dataset.row_count == 1
            assert [(row.question, row.reference) for row in db.query(DatasetRow).all()] == [("旧问", "旧答")]
            assert db.query(AuditLog).count() == 0

        good = client.post(
            "/api/datasets/ds-1/upload",
            files={
                "file": (
                    "ok.csv",
                    'question,reference,context\n新问,新答,"逗号,换行\n第二行"\n'.encode(),
                    "text/csv",
                )
            },
        )
        assert good.status_code == 200, good.text
        assert good.json() == {"version": 4, "row_count": 1}
        with factory() as db:
            dataset = db.get(Dataset, "ds-1")
            assert dataset.version == 4 and dataset.row_count == 1
            rows = db.query(DatasetRow).all()
            assert [(row.question, row.reference, row.context) for row in rows] == [
                ("新问", "新答", "逗号,换行\n第二行")
            ]
            audit = db.query(AuditLog).filter_by(action="dataset_upload").one()
            assert audit.detail == {
                "filename": "ok.csv", "row_count": 1, "version": 4, "actor_role": None,
            }
    finally:
        app.dependency_overrides = old_overrides
        engine.dispose()
