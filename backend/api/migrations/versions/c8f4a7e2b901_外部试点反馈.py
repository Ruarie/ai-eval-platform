"""外部试点反馈单表。

Revision ID: c8f4a7e2b901
Revises: 7f3c4d9e2a11
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c8f4a7e2b901"
down_revision = "7f3c4d9e2a11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """创建每成员一份的反馈表；只新增表，不改动既有业务数据。"""
    op.create_table(
        "pilot_feedback",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("overall_rating", sa.Integer(), nullable=False),
        sa.Column(
            "completed_without_help",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("minutes_spent", sa.Integer(), nullable=False),
        sa.Column(
            "most_valuable",
            sa.String(),
            nullable=False,
            server_default="other",
        ),
        sa.Column("would_recommend", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pain_point", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("allow_follow_up", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("case_set_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_set_id"], ["case_sets.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "overall_rating BETWEEN 1 AND 5",
            name="ck_pilot_feedback_rating",
        ),
        sa.CheckConstraint(
            "minutes_spent BETWEEN 1 AND 480",
            name="ck_pilot_feedback_minutes",
        ),
        sa.CheckConstraint(
            "most_valuable IN ('generation','review','traceability','export','setup','other')",
            name="ck_pilot_feedback_valuable",
        ),
    )
    op.create_index(
        "ix_pilot_feedback_user_id",
        "pilot_feedback",
        ["user_id"],
        unique=True,
    )
    op.create_index("ix_pilot_feedback_case_set_id", "pilot_feedback", ["case_set_id"])


def downgrade() -> None:
    """仅回退试点反馈表，不触碰用户与用例集。"""
    op.drop_index("ix_pilot_feedback_case_set_id", table_name="pilot_feedback")
    op.drop_index("ix_pilot_feedback_user_id", table_name="pilot_feedback")
    op.drop_table("pilot_feedback")
