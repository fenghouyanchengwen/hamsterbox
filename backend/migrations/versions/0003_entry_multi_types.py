"""条目多体裁关联表（Issue #79 第 4 项）

在 0002 基线上：
- 新增 `entry_types(entry_id, type, position)`，支持一个条目拥有多个体裁；
- 保留 `entries.type` 作为主体裁（position=0），向下兼容旧查询、统计与分享包；
- 自动将现有 `entries` 行的 `type` 回填到 `entry_types`。

Revision ID: 0003_entry_multi_types
Revises: 0002_tag_category_review
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_entry_multi_types"
down_revision = "0002_tag_category_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "entry_types",
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.CheckConstraint(
            "type IN ('game','book','video','audio','image','model','other')",
            name="ck_entry_types_type",
        ),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name="fk_entry_types_entry_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("entry_id", "type"),
    )
    op.create_index("ix_entry_types_type", "entry_types", ["type"])

    op.execute(
        sa.text(
            "INSERT OR IGNORE INTO entry_types (entry_id, type, position) "
            "SELECT id, type, 0 FROM entries"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_entry_types_type", table_name="entry_types")
    op.drop_table("entry_types")
