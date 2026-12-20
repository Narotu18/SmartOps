"""add template flexibility

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18 19:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("collect_policy") as batch:
        batch.add_column(
            sa.Column(
                "alert_rules_json",
                sa.JSON(),
                nullable=True,
                comment="模板级事件告警规则",
            )
        )
        batch.add_column(
            sa.Column(
                "command_overrides_json",
                sa.JSON(),
                nullable=True,
                comment="模板级只读命令覆盖",
            )
        )
    op.create_table(
        "collect_custom_item",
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
            "updated_at", app.db.base.UTCDateTime(), nullable=False, comment="更新时间UTC"
        ),
        sa.Column("name", sa.String(length=64), nullable=False, comment="采集项名称"),
        sa.Column(
            "category",
            sa.String(length=32),
            nullable=False,
            comment="采集项类别",
        ),
        sa.Column(
            "description", sa.String(length=255), nullable=False, comment="用途说明"
        ),
        sa.Column(
            "command_text",
            sa.String(length=512),
            nullable=False,
            comment="管理员维护的只读命令",
        ),
        sa.Column(
            "parser_key",
            sa.String(length=32),
            nullable=False,
            comment="raw/dmesg/log_events/ipmi_sel",
        ),
        sa.Column(
            "default_enabled",
            sa.Boolean(),
            nullable=False,
            comment="新建模板时是否默认启用",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "custom_collect_output",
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
        sa.Column("item_key", sa.String(length=64), nullable=False, comment="采集项键"),
        sa.Column(
            "item_label", sa.String(length=128), nullable=False, comment="采集项名称快照"
        ),
        sa.Column(
            "command_text", sa.String(length=512), nullable=False, comment="执行命令快照"
        ),
        sa.Column(
            "parser_key", sa.String(length=32), nullable=False, comment="解析方式"
        ),
        sa.Column("raw_text", sa.Text(), nullable=False, comment="命令输出原文快照"),
        sa.ForeignKeyConstraint(["node_id"], ["node.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["collect_run.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_custom_collect_output_node_time",
        "custom_collect_output",
        ["node_id", "collected_at"],
    )
    op.create_index("ix_custom_collect_output_run", "custom_collect_output", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_custom_collect_output_run", table_name="custom_collect_output")
    op.drop_index(
        "ix_custom_collect_output_node_time", table_name="custom_collect_output"
    )
    op.drop_table("custom_collect_output")
    op.drop_table("collect_custom_item")
    with op.batch_alter_table("collect_policy") as batch:
        batch.drop_column("command_overrides_json")
        batch.drop_column("alert_rules_json")
