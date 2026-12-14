"""人工评审绑定正文修订并保留未解决意见。

Revision ID: 65ece8a9b8d3
Revises: f1a2b3c4d5e6
Create Date: 2026-12-14 18:15:53.211464

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '65ece8a9b8d3'
down_revision: Union[str, None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 历史请求的正文修订和快照保持未知，不根据当前集合内容回填。
    op.add_column('case_review_requests', sa.Column('revision', sa.Integer(), nullable=True))
    op.add_column('case_review_requests', sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('case_review_requests', sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('case_review_requests', sa.Column('resolved_by', sa.String(), nullable=True))
    op.add_column('case_review_requests', sa.Column('resolution_request_id', sa.String(), nullable=True))
    op.add_column('case_review_requests', sa.Column('resolution_note', sa.Text(), nullable=True))
    op.create_foreign_key('fk_case_review_requests_resolved_by_users', 'case_review_requests', 'users', ['resolved_by'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    # 回退仅移除本次新增字段与外键。
    op.drop_constraint('fk_case_review_requests_resolved_by_users', 'case_review_requests', type_='foreignkey')
    op.drop_column('case_review_requests', 'resolution_note')
    op.drop_column('case_review_requests', 'resolution_request_id')
    op.drop_column('case_review_requests', 'resolved_by')
    op.drop_column('case_review_requests', 'resolved_at')
    op.drop_column('case_review_requests', 'snapshot')
    op.drop_column('case_review_requests', 'revision')
