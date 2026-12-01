"""下线能力中心：删除资源与使用事件表。

Revision ID: d2e8f4a1c6b9
Revises: c4d8e2a1f6b3
Create Date: 2026-12-01

能力中心（资源广场 + Agent/Skills/Scripts/Rules/RAG 中心）已从产品入口下线：
资源只被自身 CRUD 与广场榜单读取，没有接入 Agent 运行时、用例、任务或知识库。
删除前确认两表为空；``downgrade`` 按原结构重建，保留回退能力。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d2e8f4a1c6b9"
down_revision = "c4d8e2a1f6b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """先删使用事件（外键依赖），再删资源表。"""
    op.drop_index("ix_resource_usage_events_time", table_name="resource_usage_events")
    op.drop_index(
        "ix_resource_usage_events_resource_time", table_name="resource_usage_events"
    )
    op.drop_table("resource_usage_events")

    op.drop_index("ix_resources_usage", table_name="resources")
    op.drop_index("ix_resources_owner", table_name="resources")
    op.drop_index("ix_resources_kind_visibility", table_name="resources")
    op.drop_index("ix_resources_kind", table_name="resources")
    op.drop_table("resources")


def downgrade() -> None:
    """按 b9e2f4a7c318 的原始结构重建两表。"""
    op.create_table(
        "resources",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("summary", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column(
            "content",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("owner_id", sa.String(), nullable=True),
        sa.Column(
            "visibility", sa.String(), nullable=False, server_default=sa.text("'team'")
        ),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_resources_owner"),
        sa.ForeignKeyConstraint(
            ["source_id"], ["resources.id"], name="fk_resources_source"
        ),
    )
    op.create_index("ix_resources_kind", "resources", ["kind"])
    op.create_index(
        "ix_resources_kind_visibility", "resources", ["kind", "visibility"]
    )
    op.create_index("ix_resources_owner", "resources", ["owner_id"])
    op.create_index("ix_resources_usage", "resources", ["usage_count"])

    op.create_table(
        "resource_usage_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("resource_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"], ["resources.id"], name="fk_resource_usage_resource"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_resource_usage_user"
        ),
    )
    op.create_index(
        "ix_resource_usage_events_resource_time",
        "resource_usage_events",
        ["resource_id", "created_at"],
    )
    op.create_index(
        "ix_resource_usage_events_time", "resource_usage_events", ["created_at"]
    )
