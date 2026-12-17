"""数据集计数与保存/上传响应的 SQL 行为回归（真实 SQLite ORM）。

验证计数只用 SQL 聚合而不加载 2 万行正文，保存响应在提交前构造且不再全表回查，
上传响应的 version/row_count 与审计明细口径保持契约。不连接生产数据库或网络。
"""

import asyncio
from io import BytesIO
from types import SimpleNamespace

from fastapi import UploadFile
from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    create_engine,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import AuditLog, Dataset, DatasetRow, User
from app.routers import datasets
from app.schemas import RowsPayload


def _sqlite_factory():
    """建立计数/保存/上传所需最小 SQLite 表（JSONB→JSON、清除外键、共享单连接）。"""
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
    return engine, sessionmaker(engine, autoflush=False)


def _track_sql(engine) -> list[str]:
    """记录引擎发出的 SQL 语句，供断言不加载正文/不重查全表。"""
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        """before_cursor_execute 钩子：仅收集语句文本。"""
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    return statements


def test_refresh_dataset_counters_uses_sql_counts_only():
    """计数重算只发两条主键 COUNT 聚合，不读取 question/reference/context 正文。"""
    engine, factory = _sqlite_factory()
    statements = _track_sql(engine)
    try:
        with factory.begin() as db:
            db.add(Dataset(id="ds", name="计数集", version=1, row_count=0, pending_complete_count=0))
            db.add_all([
                DatasetRow(dataset_id="ds", row_no=1, question="问1", reference="答1", pending_complete=False),
                DatasetRow(dataset_id="ds", row_no=2, question="", reference="答2", pending_complete=True),
                DatasetRow(dataset_id="ds", row_no=3, question="问3", reference="", pending_complete=True),
            ])
        with factory() as db:
            dataset = db.get(Dataset, "ds")
            statements.clear()
            datasets._refresh_dataset_counters(db, dataset)
            assert dataset.row_count == 3
            assert dataset.pending_complete_count == 2
            assert len(statements) == 2
            for sql in statements:
                lowered = sql.lower()
                assert "count(" in lowered and "dataset_rows" in lowered
                for column in ("question", "reference", "context"):
                    assert column not in lowered
            db.commit()
            # 删除一条待补全行后，按实际写入路径重新读取数据集并再次计数。
            db.query(DatasetRow).filter(DatasetRow.row_no == 2).delete()
            db.commit()
            dataset = db.get(Dataset, "ds")
            statements.clear()
            datasets._refresh_dataset_counters(db, dataset)
            assert dataset.row_count == 2
            assert dataset.pending_complete_count == 1
            assert len(statements) == 2
            db.commit()
    finally:
        engine.dispose()


def test_save_dataset_rows_builds_items_without_full_table_reread():
    """保存响应按 row_no 排序并在提交前构造，不执行 ORDER BY 全表重查。"""
    engine, factory = _sqlite_factory()
    statements = _track_sql(engine)
    try:
        with factory.begin() as db:
            db.add(User(id="u", username="u", password_hash="x"))
            db.add(Dataset(id="ds-save", name="保存集", version=1, row_count=2, pending_complete_count=0))
            db.add_all([
                DatasetRow(
                    dataset_id="ds-save", row_no=1, question="旧问", reference="旧答",
                    context="旧上下文", extras={"owner": "张三"},
                ),
                DatasetRow(
                    dataset_id="ds-save", row_no=2, question="待删问", reference="待删答", extras={},
                ),
            ])
        # 载荷乱序：第 3 行新增缺 reference，第 1 行省略 r/c 保留旧值，第 2 行被删除。
        payload = RowsPayload(rows=[
            {"row_no": 3, "q": "新问3", "r": "", "owner": "李四"},
            {"row_no": 1, "q": "新问", "owner": "王五"},
        ])
        with factory() as db:
            statements.clear()
            result = datasets.save_dataset_rows(
                "ds-save", payload, db, SimpleNamespace(id="u"), expected_version=1,
            )
            assert result == {
                "items": [
                    {
                        "row_no": 1, "question": "新问", "reference": "旧答", "context": "旧上下文",
                        "pending_complete": False, "source_case_id": None, "owner": "王五",
                    },
                    {
                        "row_no": 3, "question": "新问3", "reference": "", "context": None,
                        "pending_complete": True, "source_case_id": None, "owner": "李四",
                    },
                ],
                "total": 2,
                "version": 2,
            }
            lowered = [sql.lower() for sql in statements]
            assert not any("order by" in sql and "dataset_rows" in sql for sql in lowered)
            row_selects = [
                sql for sql in lowered
                if sql.lstrip().startswith("select") and "dataset_rows" in sql
            ]
            # 1 次既有行加载（保留/删除语义所需） + 2 次计数聚合；提交后不再全表重查。
            assert len(row_selects) == 3
            assert sum("count(" in sql for sql in row_selects) == 2
            for sql in row_selects:
                if "count(" in sql:
                    for column in ("question", "reference", "context"):
                        assert column not in sql
        with factory() as db:
            dataset = db.get(Dataset, "ds-save")
            assert dataset.version == 2
            assert dataset.row_count == 2
            assert dataset.pending_complete_count == 1
            rows = db.query(DatasetRow).order_by(DatasetRow.row_no).all()
            assert [
                (row.row_no, row.question, row.reference, row.context, row.pending_complete, row.extras)
                for row in rows
            ] == [
                (1, "新问", "旧答", "旧上下文", False, {"owner": "王五"}),
                (3, "新问3", "", None, True, {"owner": "李四"}),
            ]
    finally:
        engine.dispose()


def test_upload_dataset_file_returns_counters_and_writes_audit():
    """JSONL 上传推进版本并按聚合计数写响应与审计，空 reference 记入待补全。"""
    engine, factory = _sqlite_factory()
    statements = _track_sql(engine)
    try:
        with factory.begin() as db:
            db.add(User(id="u", username="u", password_hash="x"))
            db.add(Dataset(id="ds-up", name="上传集", version=1, row_count=0, pending_complete_count=0))
        content = (
            b'{"question":"Q1","reference":"R1","tags":"a"}\n'
            b'{"question":"Q2","reference":""}\n'
            b'{"q":"Q3","r":"R3","context":"C3"}\n'
        )
        with factory() as db:
            statements.clear()
            result = asyncio.run(datasets.upload_dataset_file(
                "ds-up",
                SimpleNamespace(client=None),
                UploadFile(file=BytesIO(content), filename="up.jsonl"),
                db,
                SimpleNamespace(id="u"),
            ))
            assert result == {"version": 2, "row_count": 3}
            row_selects = [
                sql for sql in statements
                if sql.lstrip().lower().startswith("select") and "dataset_rows" in sql.lower()
            ]
            assert len(row_selects) == 2
            for sql in row_selects:
                assert "count(" in sql.lower()
                for column in ("question", "reference", "context"):
                    assert column not in sql.lower()
        with factory() as db:
            dataset = db.get(Dataset, "ds-up")
            assert dataset.version == 2
            assert dataset.row_count == 3
            assert dataset.pending_complete_count == 1
            rows = db.query(DatasetRow).order_by(DatasetRow.row_no).all()
            assert [(row.question, row.reference, row.pending_complete) for row in rows] == [
                ("Q1", "R1", False),
                ("Q2", "", True),
                ("Q3", "R3", False),
            ]
            audit = db.query(AuditLog).filter_by(action="dataset_upload").one()
            assert audit.detail == {
                "filename": "up.jsonl", "row_count": 3, "version": 2, "actor_role": None,
            }
    finally:
        engine.dispose()
