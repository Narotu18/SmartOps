"""add ai model gateway, call logs and feedback tables

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19 15:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_model",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False, server_default="provider"),
        sa.Column("provider", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("base_url", sa.String(255), nullable=False),
        sa.Column("model_name", sa.String(128), nullable=False),
        sa.Column("api_key_cipher", sa.Text(), nullable=True),
        sa.Column("api_key_nonce", sa.String(64), nullable=True),
        sa.Column("api_key_key_id", sa.String(64), nullable=True),
        sa.Column("secret_context", sa.String(64), nullable=True),
        sa.Column("timeout_sec", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("temperature", sa.Float(), nullable=False, server_default="0.2"),
        sa.Column("max_tokens", sa.Integer(), nullable=False, server_default="2048"),
        sa.Column("note", sa.String(255), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("mode IN ('local','provider')", name="ck_ai_model_mode"),
    )
    op.create_table(
        "ai_call_log",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("sys_user.id"), nullable=True),
        sa.Column("model_id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("ai_model.id"), nullable=True),
        sa.Column("model_name", sa.String(80), nullable=True),
        sa.Column("mode", sa.String(16), nullable=True),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("purpose", sa.String(16), nullable=False, server_default="chat"),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(255), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("attachment_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("masked", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_call_log_time", "ai_call_log", ["created_at"])
    op.create_index("ix_ai_call_log_model", "ai_call_log", ["model_id"])
    op.create_index("ix_ai_call_log_user", "ai_call_log", ["user_id"])
    op.create_table(
        "ai_feedback",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("call_id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("ai_call_log.id"), nullable=True),
        sa.Column("user_id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("sys_user.id"), nullable=True),
        sa.Column("model_id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), sa.ForeignKey("ai_model.id"), nullable=True),
        sa.Column("session_id", sa.String(64), nullable=True),
        sa.Column("message_id", sa.String(64), nullable=True),
        sa.Column("rating", sa.String(8), nullable=False),
        sa.Column("note", sa.String(512), nullable=True),
        sa.Column("detail_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("rating IN ('up','down')", name="ck_ai_feedback_rating"),
    )
    op.create_index("ix_ai_feedback_call", "ai_feedback", ["call_id"])


def downgrade() -> None:
    op.drop_index("ix_ai_feedback_call", table_name="ai_feedback")
    op.drop_table("ai_feedback")
    op.drop_index("ix_ai_call_log_user", table_name="ai_call_log")
    op.drop_index("ix_ai_call_log_model", table_name="ai_call_log")
    op.drop_index("ix_ai_call_log_time", table_name="ai_call_log")
    op.drop_table("ai_call_log")
    op.drop_table("ai_model")
