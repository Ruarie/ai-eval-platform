"""区分已核对当前正文的需求关联与历史待复核关联。

Revision ID: e596cd73d8ce
Revises: 8b70d6c1a9f2
Create Date: 2026-12-15 10:08:13.354689

"""
import sqlalchemy as sa
from alembic import op

# Alembic 迁移链标识。
revision: str = "e596cd73d8ce"
down_revision: str = "8b70d6c1a9f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """旧行保留 NULL，因为无法证明当时核对的正文仍然一致。"""
    op.add_column("case_requirement_links", sa.Column("verified_current", sa.Boolean(), nullable=True))


def downgrade() -> None:
    """回退标记字段，保留关联记录。"""
    op.drop_column("case_requirement_links", "verified_current")
