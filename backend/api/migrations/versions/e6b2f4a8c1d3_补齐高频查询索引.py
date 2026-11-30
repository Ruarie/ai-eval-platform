"""补齐审计、用量与用例集读取的高频查询索引。

Revision ID: e6b2f4a8c1d3
Revises: d1e7a3b9c5f2
Create Date: 2026-11-30

依据（均为每次请求都会执行、此前只能全表扫描或全量排序的查询）：
- ``audit_logs.ts``：审计页按时间倒序分页与区间过滤、管理概览 24h 计数；
- ``messages.created_at``：用量中心按时间窗口倒序取消息；
- ``agent_events(type, created_at)``：用量中心按类型 + 时间窗口统计助手消息；
- ``case_items(case_set_id, sort_order)``：用例集详情、保存与导出按顺序读整集。
"""

from typing import Sequence, Union

from alembic import op

revision: str = "e6b2f4a8c1d3"
down_revision: Union[str, None] = "d1e7a3b9c5f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES = (
    ("ix_audit_logs_ts", "audit_logs", ["ts"]),
    ("ix_messages_created_at", "messages", ["created_at"]),
    ("ix_agent_events_type_created_at", "agent_events", ["type", "created_at"]),
    ("ix_case_items_set_sort", "case_items", ["case_set_id", "sort_order"]),
)


def upgrade() -> None:
    """建索引。表量级不大，普通 CREATE INDEX 的短暂写锁可接受；IF NOT EXISTS 保证重放安全。"""
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns, unique=False, if_not_exists=True)


def downgrade() -> None:
    """回滚：删除本迁移新增的索引。"""
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
