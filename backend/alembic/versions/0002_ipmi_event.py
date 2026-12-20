"""add ipmi event

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18 18:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ipmi_event",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at", app.db.base.UTCDateTime(), nullable=False, comment="创建时间UTC"
        ),
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="采集节点",
        ),
        sa.Column(
            "run_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="采集批次",
        ),
        sa.Column(
            "collected_at", app.db.base.UTCDateTime(), nullable=False, comment="样本采集时间UTC"
        ),
        sa.Column("boot_id", sa.String(length=36), nullable=True, comment="内核启动UUID"),
        sa.Column("record_id", sa.String(length=32), nullable=False, comment="SEL记录编号"),
        sa.Column(
            "event_time_text", sa.String(length=64), nullable=False, comment="BMC日志时间文本"
        ),
        sa.Column("sensor", sa.String(length=128), nullable=False, comment="传感器名称"),
        sa.Column("event_type", sa.String(length=128), nullable=False, comment="事件描述"),
        sa.Column("direction", sa.String(length=32), nullable=True, comment="事件方向"),
        sa.Column(
            "category",
            sa.String(length=32),
            nullable=True,
            comment="memory/power/thermal/cpu/storage/network/other",
        ),
        sa.Column(
            "severity", sa.String(length=8), nullable=True, comment="归一化等级P0至P3"
        ),
        sa.Column("raw_line", sa.Text(), nullable=False, comment="原始SEL记录行"),
        sa.Column(
            "fingerprint", sa.String(length=64), nullable=False, comment="归一化内容SHA256"
        ),
        sa.ForeignKeyConstraint(["node_id"], ["node.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["collect_run.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ipmi_event_node_time", "ipmi_event", ["node_id", "collected_at"])
    op.create_index("ix_ipmi_event_node_record", "ipmi_event", ["node_id", "record_id"])
    op.create_index("ix_ipmi_event_run", "ipmi_event", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_ipmi_event_run", table_name="ipmi_event")
    op.drop_index("ix_ipmi_event_node_record", table_name="ipmi_event")
    op.drop_index("ix_ipmi_event_node_time", table_name="ipmi_event")
    op.drop_table("ipmi_event")
