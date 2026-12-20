"""raise default ai model max tokens to 8192

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-19 19:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE ai_model SET max_tokens = 8192 WHERE max_tokens = 2048")
    with op.batch_alter_table("ai_model", recreate="always") as batch:
        batch.alter_column(
            "max_tokens",
            existing_type=sa.Integer(),
            server_default="8192",
            existing_nullable=False,
            comment="最大输出Token",
        )


def downgrade() -> None:
    with op.batch_alter_table("ai_model", recreate="always") as batch:
        batch.alter_column(
            "max_tokens",
            existing_type=sa.Integer(),
            server_default="2048",
            existing_nullable=False,
            comment="最大输出Token",
        )
