"""用例集确认时可记录 P0 覆盖豁免原因。

Revision ID: d1e7a3b9c5f2
Revises: c4d8e2a1f6b3
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d1e7a3b9c5f2"
down_revision: Union[str, None] = "c4d8e2a1f6b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """确认入库时若 P0 未覆盖，把人工豁免原因留在用例集上。"""
    op.add_column("case_sets", sa.Column("p0_waiver_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    """回滚：移除豁免原因列。"""
    op.drop_column("case_sets", "p0_waiver_reason")
