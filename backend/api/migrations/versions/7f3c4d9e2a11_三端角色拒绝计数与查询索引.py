"""三端角色拒绝计数表与角色治理查询索引。

Revision ID: 7f3c4d9e2a11
Revises: e596cd73d8ce
Create Date: 2026-12-17
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "7f3c4d9e2a11"
down_revision: str = "e596cd73d8ce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """新增拒绝计数、作业能力码快照与 Owner 查询组合索引。"""
    op.add_column(
        "tasks",
        sa.Column(
            "required_capability",
            sa.String(length=64),
            nullable=False,
            server_default="account:active",
        ),
    )
    op.add_column(
        "case_ai_jobs",
        sa.Column(
            "required_capability",
            sa.String(length=64),
            nullable=False,
            server_default="account:active",
        ),
    )
    op.add_column(
        "dataset_imports",
        sa.Column(
            "required_capability",
            sa.String(length=64),
            nullable=False,
            server_default="dataset:import",
        ),
    )
    op.execute("UPDATE case_ai_jobs SET required_capability='case_set:review' WHERE kind='review'")
    op.create_table(
        "role_denial_counters",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("route_template", sa.String(length=255), nullable=False),
        sa.Column("required_role", sa.String(length=64), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "day",
            "actor_role",
            "method",
            "route_template",
            "required_role",
            name="uq_role_denial_counter_scope",
        ),
    )
    op.create_index("ix_role_denial_counters_day", "role_denial_counters", ["day"])
    op.create_index("ix_case_sets_created_status", "case_sets", ["created_by", "status"])
    op.create_index("ix_case_sets_status_updated", "case_sets", ["status", "updated_at"])
    op.create_index(
        "ix_case_review_requests_assignee_status",
        "case_review_requests",
        ["assignee_id", "status"],
    )
    op.create_index(
        "ix_case_review_requests_created_status",
        "case_review_requests",
        ["created_by", "status"],
    )


def downgrade() -> None:
    """仅移除本轮新增索引与计数表，不改动任何业务行。"""
    op.drop_index("ix_case_review_requests_created_status", table_name="case_review_requests")
    op.drop_index("ix_case_review_requests_assignee_status", table_name="case_review_requests")
    op.drop_index("ix_case_sets_status_updated", table_name="case_sets")
    op.drop_index("ix_case_sets_created_status", table_name="case_sets")
    op.drop_index("ix_role_denial_counters_day", table_name="role_denial_counters")
    op.drop_table("role_denial_counters")
    op.drop_column("dataset_imports", "required_capability")
    op.drop_column("case_ai_jobs", "required_capability")
    op.drop_column("tasks", "required_capability")
