"""add ai model advanced parameters

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19 17:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_model",
        sa.Column("top_p", sa.Float(), nullable=False, server_default="1.0", comment="核采样Top P"),
    )
    op.add_column(
        "ai_model",
        sa.Column("presence_penalty", sa.Float(), nullable=False, server_default="0", comment="存在惩罚"),
    )
    op.add_column(
        "ai_model",
        sa.Column("frequency_penalty", sa.Float(), nullable=False, server_default="0", comment="频率惩罚"),
    )
    op.add_column(
        "ai_model",
        sa.Column("input_tokens", sa.Integer(), nullable=True, comment="上下文输入窗口Token"),
    )
    op.add_column(
        "ai_model",
        sa.Column("full_url", sa.Boolean(), nullable=False, server_default=sa.false(), comment="服务地址是否为完整请求URL"),
    )
    op.add_column(
        "ai_model",
        sa.Column("supports_vision", sa.Boolean(), nullable=False, server_default=sa.false(), comment="是否支持图片输入"),
    )
    op.add_column(
        "ai_model",
        sa.Column("model_series", sa.String(length=32), nullable=False, server_default="default", comment="模型系列"),
    )
    op.add_column(
        "ai_model",
        sa.Column("reasoning_param", sa.String(length=64), nullable=True, comment="思考/推理参数路径"),
    )
    op.add_column(
        "ai_model",
        sa.Column("reasoning_efforts", sa.String(length=128), nullable=True, comment="逗号分隔的推理强度档位"),
    )
    op.add_column(
        "ai_model",
        sa.Column("default_reasoning_effort", sa.String(length=32), nullable=True, comment="默认推理强度"),
    )


def downgrade() -> None:
    op.drop_column("ai_model", "default_reasoning_effort")
    op.drop_column("ai_model", "reasoning_efforts")
    op.drop_column("ai_model", "reasoning_param")
    op.drop_column("ai_model", "model_series")
    op.drop_column("ai_model", "supports_vision")
    op.drop_column("ai_model", "full_url")
    op.drop_column("ai_model", "input_tokens")
    op.drop_column("ai_model", "frequency_penalty")
    op.drop_column("ai_model", "presence_penalty")
    op.drop_column("ai_model", "top_p")
