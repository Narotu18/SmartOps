"""add collect item output filters

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-19 18:10:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "collect_custom_item",
        sa.Column(
            "filters_json",
            sa.JSON(),
            nullable=True,
            comment="结果过滤配置，如排除关键字",
        ),
    )
    op.add_column(
        "collect_item_override",
        sa.Column(
            "filters_json",
            sa.JSON(),
            nullable=True,
            comment="结果过滤配置，如排除关键字",
        ),
    )


def downgrade() -> None:
    op.drop_column("collect_item_override", "filters_json")
    op.drop_column("collect_custom_item", "filters_json")
