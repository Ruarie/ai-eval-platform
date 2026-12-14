"""候选采纳的持久幂等回执；调用方负责同事务提交与回滚。"""

import hashlib
import json

from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..errors import AppError, ErrorCode
from ..models import CaseAdoptionReceipt, utcnow, uuid_str


def reserve_intent(db: Session, user_id: str, intent_id: str | None, operation: str,
                   target_id: str | None, body: BaseModel) -> tuple[CaseAdoptionReceipt | None, bool]:
    """同用户标识仅允许同操作、目标和规范化载荷；并发写入由唯一约束等待。"""
    if intent_id is None:
        return None, False
    try:
        payload = json.dumps(body.model_dump(mode="json", exclude={"save_intent_id"}),
                             sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError) as exc:
        raise AppError(ErrorCode.VALIDATION, "保存内容无法序列化") from exc
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    dialect = db.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise RuntimeError("采纳意图仅支持 PostgreSQL 或隔离 SQLite")
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    row_id = uuid_str()
    stmt = (insert(CaseAdoptionReceipt).values(
        id=row_id, user_id=user_id, intent_id=intent_id, operation=operation,
        target_id=target_id, payload_sha256=digest, created_at=utcnow(),
    ).on_conflict_do_nothing(index_elements=["user_id", "intent_id"]).returning(CaseAdoptionReceipt.id))
    created = db.execute(stmt).scalar_one_or_none()
    existing = (db.query(CaseAdoptionReceipt)
                .filter_by(user_id=user_id, intent_id=intent_id).first())
    if existing is None:
        raise RuntimeError("保存意图回执不可读取")
    if created:
        return existing, False
    if (existing.operation != operation or existing.target_id != target_id
            or existing.payload_sha256 != digest):
        raise AppError(ErrorCode.CONCURRENCY, "此保存意图已用于不同内容，请核对后使用新的保存意图")
    if existing.result is None or existing.result_set_id is None:
        raise AppError(ErrorCode.CONCURRENCY, "保存回执不完整，请联系管理员核对")
    return existing, True
