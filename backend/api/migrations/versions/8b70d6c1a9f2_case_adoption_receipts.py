"""保存候选采纳意图和回执。

Revision ID: 8b70d6c1a9f2
Revises: 65ece8a9b8d3
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "8b70d6c1a9f2"
down_revision = "65ece8a9b8d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "case_adoption_receipts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("intent_id", sa.String(64), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=True),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("result_set_id", sa.String(64), nullable=True),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "intent_id", name="uq_case_adoption_user_intent"),
    )


def downgrade() -> None:
    op.drop_table("case_adoption_receipts")
