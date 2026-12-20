"""add rule soft delete and event source item key

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-19 10:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "risk_rule",
        sa.Column(
            "deleted_flag",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="软删除标记；保留历史事件追溯",
        ),
    )
    op.add_column(
        "kernel_event",
        sa.Column("source_item_key", sa.String(length=64), nullable=True, comment="来源采集项键"),
    )
    op.add_column(
        "ipmi_event",
        sa.Column("source_item_key", sa.String(length=64), nullable=True, comment="来源采集项键"),
    )


def downgrade() -> None:
    op.drop_column("ipmi_event", "source_item_key")
    op.drop_column("kernel_event", "source_item_key")
    op.drop_column("risk_rule", "deleted_flag")
