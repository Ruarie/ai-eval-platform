"""只读盘点终态、删除或到期集合中仍挂起的人工评审请求。

运行前显式设置 CASE_REVIEW_INVENTORY_DATABASE_URL。输出 JSON Lines，仅含
标识、状态和时间，不输出需求、用例或评审正文；数据库事务强制只读。
"""

import json
import os
import sys
from datetime import datetime

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, make_url


def iter_orphans(conn: Connection):
    """逐条输出可核实的孤立状态，来源由关联任务和删除/截止事实说明。"""
    query = text("""
        SELECT r.id AS request_id, r.created_at AS requested_at,
               s.id AS case_set_id, s.status AS case_set_status,
               s.deleted_at, s.expires_at, s.task_id, t.status AS task_status,
               (s.expires_at IS NOT NULL AND s.expires_at <= CURRENT_TIMESTAMP) AS expired
          FROM case_review_requests r
          JOIN case_sets s ON s.id = r.case_set_id
          LEFT JOIN tasks t ON t.id = s.task_id
         WHERE r.status = 'pending'
           AND (s.deleted_at IS NOT NULL OR s.status <> 'generated'
                OR (s.expires_at IS NOT NULL AND s.expires_at <= CURRENT_TIMESTAMP)
                OR t.status IN ('cancelled', 'failed', 'succeeded'))
         ORDER BY r.created_at, r.id
    """)
    for row in conn.execution_options(stream_results=True).execute(query).mappings():
        facts = dict(row)
        reasons = []
        if facts["deleted_at"] is not None:
            reasons.append("集合已软删除")
        if facts["case_set_status"] != "generated":
            reasons.append("集合已结束")
        if facts.pop("expired"):
            reasons.append("集合已到期")
        if facts["task_status"] in {"cancelled", "failed", "succeeded"}:
            reasons.append("关联任务已结束")
        yield {"record_type": "request", **facts, "reasons": reasons}


def main() -> int:
    """不使用默认连接，避免误连；只读事务结束时回滚并释放连接。"""
    url = os.environ.get("CASE_REVIEW_INVENTORY_DATABASE_URL")
    if not url:
        print("请设置 CASE_REVIEW_INVENTORY_DATABASE_URL", file=sys.stderr)
        return 2
    try:
        if not make_url(url).drivername.startswith("postgresql"):
            raise ValueError("只支持 PostgreSQL")
        engine = create_engine(url, connect_args={"connect_timeout": 5})
        try:
            with engine.connect() as conn:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                count = 0
                for record in iter_orphans(conn):
                    print(json.dumps(record, ensure_ascii=False, default=lambda value: value.isoformat()
                                     if isinstance(value, datetime) else str(value)))
                    count += 1
                print(json.dumps({"record_type": "summary", "total": count}, ensure_ascii=False))
                conn.rollback()
        finally:
            engine.dispose()
    except Exception:
        # 连接异常可能包含凭据或网络位置；终端只返回安全的固定文案。
        print("只读盘点失败，请检查连接及表权限。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
