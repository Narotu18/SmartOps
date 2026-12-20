"""add hidden flag for builtin catalog overrides

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19 12:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "collect_item_override",
        sa.Column(
            "hidden",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="是否从采集项目录移除（隐藏）",
        ),
    )


def downgrade() -> None:
    op.drop_column("collect_item_override", "hidden")
