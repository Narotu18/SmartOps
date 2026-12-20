"""add region scope and builtin item override

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-18 22:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("collect_policy", recreate="always") as batch:
        batch.add_column(
            sa.Column(
                "scope_region",
                sa.String(length=64),
                nullable=True,
                comment="区域作用域名称，对应集群 region 字段",
            )
        )
        batch.drop_constraint("scope_type", type_="check")
        batch.create_check_constraint(
            "scope_type",
            "scope_type IN ('global','region','cluster','node')",
        )
    op.create_table(
        "collect_item_override",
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
        sa.Column(
            "key", sa.String(length=64), nullable=False, comment="内置采集项键"
        ),
        sa.Column("label", sa.String(length=64), nullable=False, comment="采集项名称"),
        sa.Column(
            "category", sa.String(length=32), nullable=False, comment="采集项类别"
        ),
        sa.Column(
            "description", sa.String(length=255), nullable=False, comment="用途说明"
        ),
        sa.Column(
            "command_text",
            sa.String(length=512),
            nullable=False,
            comment="覆盖后的只读命令",
        ),
        sa.Column(
            "default_enabled",
            sa.Boolean(),
            nullable=False,
            comment="新建模板时是否默认启用",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )


def downgrade() -> None:
    op.drop_table("collect_item_override")
    with op.batch_alter_table("collect_policy", recreate="always") as batch:
        batch.drop_constraint("scope_type", type_="check")
        batch.create_check_constraint(
            "scope_type",
            "scope_type IN ('global','cluster','node')",
        )
        batch.drop_column("scope_region")
