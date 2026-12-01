"""合并能力中心下线与高频索引两条迁移链。

Revision ID: f1a2b3c4d5e6
Revises: d2e8f4a1c6b9, e6b2f4a8c1d3
Create Date: 2026-12-01

``d2e8f4a1c6b9``（删除能力中心资源表）与 ``e6b2f4a8c1d3``（补齐高频查询索引）
分别接在 ``c4d8e2a1f6b3`` 与 ``d1e7a3b9c5f2`` 之后，并行合并后必须显式收口为
一个 head，否则生产 ``alembic upgrade head`` 会因多 head 直接失败。
本迁移不产生 DDL，只声明两条分支已汇合。
"""

from __future__ import annotations

revision = "f1a2b3c4d5e6"
down_revision = ("d2e8f4a1c6b9", "e6b2f4a8c1d3")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """两条分支各自完成删表/建索引，合并点无额外变更。"""


def downgrade() -> None:
    """回退时仍由两条分支各自处理，合并点无额外变更。"""
