"""add ai knowledge base table

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19 16:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_knowledge",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="runbook"),
        sa.Column("tags", sa.String(255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("sys_user.id"), nullable=True),
        sa.Column("updated_by", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("sys_user.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_knowledge_category", "ai_knowledge", ["category"])


def downgrade() -> None:
    op.drop_index("ix_ai_knowledge_category", table_name="ai_knowledge")
    op.drop_table("ai_knowledge")
