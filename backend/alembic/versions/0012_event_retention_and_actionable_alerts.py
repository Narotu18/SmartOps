"""event retention, internal alerts and actionable default rules

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-20 10:00:00.000000

"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_RULE_CODES = (
    "service_failed_alert",
    "cpu_high_alert",
    "mem_high_alert",
    "fs_high_alert",
    "disk_await_alert",
    "kernel_risk_alert",
    "ipmi_risk_alert",
    "smart_failed_alert",
)


def _default_rules() -> list[dict[str, object]]:
    return [
        {
            "rule_code": "service_failed_alert",
            "name": "关键服务运行失败",
            "metric_code": "service_active_state",
            "operator": "eq",
            "threshold_value": None,
            "threshold_unit": None,
            "compare_window_sec": 300,
            "severity": "P1",
            "parameters_json": {"expected": "failed", "only_critical": True},
            "description": "关键服务处于 failed 状态时生成告警；仅关注数据库、SSH、网络、容器、Web、审计、时间同步与 RAID 监控等核心服务",
        },
        {
            "rule_code": "cpu_high_alert",
            "name": "CPU 使用率过高",
            "metric_code": "cpu_user_pct",
            "operator": "gt",
            "threshold_value": 85,
            "threshold_unit": "%",
            "compare_window_sec": 300,
            "severity": "P2",
            "parameters_json": {
                "levels": [
                    {"threshold": 85, "operator": "gt", "severity": "P2"},
                    {"threshold": 95, "operator": "gt", "severity": "P1"},
                ]
            },
            "description": "CPU 用户态使用率超过 85% 预警、超过 95% 严重",
        },
        {
            "rule_code": "mem_high_alert",
            "name": "内存使用率过高",
            "metric_code": "mem_used_pct",
            "operator": "gt",
            "threshold_value": 85,
            "threshold_unit": "%",
            "compare_window_sec": 300,
            "severity": "P2",
            "parameters_json": {
                "levels": [
                    {"threshold": 85, "operator": "gt", "severity": "P2"},
                    {"threshold": 95, "operator": "gt", "severity": "P1"},
                ]
            },
            "description": "内存使用率超过 85% 预警、超过 95% 严重",
        },
        {
            "rule_code": "fs_high_alert",
            "name": "文件系统使用率过高",
            "metric_code": "fs_used_pct",
            "operator": "gt",
            "threshold_value": 85,
            "threshold_unit": "%",
            "compare_window_sec": 300,
            "severity": "P2",
            "parameters_json": {
                "levels": [
                    {"threshold": 85, "operator": "gt", "severity": "P2"},
                    {"threshold": 95, "operator": "gt", "severity": "P1"},
                ]
            },
            "description": "文件系统使用率超过 85% 预警、超过 95% 严重，按挂载点分别判断",
        },
        {
            "rule_code": "disk_await_alert",
            "name": "磁盘 IO 等待过高",
            "metric_code": "disk_await_ms",
            "operator": "gt",
            "threshold_value": 50,
            "threshold_unit": "ms",
            "compare_window_sec": 300,
            "severity": "P2",
            "parameters_json": {
                "levels": [
                    {"threshold": 50, "operator": "gt", "severity": "P2"},
                    {"threshold": 100, "operator": "gt", "severity": "P1"},
                ]
            },
            "description": "磁盘平均 IO 等待超过 50ms 预警、超过 100ms 严重",
        },
        {
            "rule_code": "kernel_risk_alert",
            "name": "发现新的内核风险事件",
            "metric_code": "new_error_event_count",
            "operator": "gt",
            "threshold_value": 0,
            "threshold_unit": "条",
            "compare_window_sec": 3600,
            "severity": "P1",
            "parameters_json": {
                "only_new": True,
                "min_severity": "P2",
                "keywords": "",
                "exclude_keywords": "",
                "categories": "",
            },
            "description": "发现新的内核风险日志（MCE、OOM、文件系统、IO、存储、网卡、温度等）时告警；只对新增事件告警",
        },
        {
            "rule_code": "ipmi_risk_alert",
            "name": "发现新的硬件告警事件",
            "metric_code": "ipmi_event_count",
            "operator": "gt",
            "threshold_value": 0,
            "threshold_unit": "条",
            "compare_window_sec": 3600,
            "severity": "P1",
            "parameters_json": {
                "only_new": True,
                "min_severity": "P2",
                "keywords": "",
                "exclude_keywords": "",
                "categories": "memory,cpu,power,thermal,storage,network",
                "source_item_keys": ["ipmi_sel"],
            },
            "description": "保留窗口内发现新的硬件告警事件时告警；P3 提示级事件不触发",
        },
        {
            "rule_code": "smart_failed_alert",
            "name": "磁盘 SMART 健康异常",
            "metric_code": "smart_health_issue_count",
            "operator": "gt",
            "threshold_value": 0,
            "threshold_unit": "个",
            "compare_window_sec": 300,
            "severity": "P0",
            "parameters_json": {"source_item_keys": ["smart_health"]},
            "description": "磁盘 SMART 健康自检异常时告警",
        },
    ]


def upgrade() -> None:
    with op.batch_alter_table("collect_policy", recreate="always") as batch:
        batch.add_column(
            sa.Column(
                "ipmi_retention_value",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
                comment="硬件事件保留数量",
            )
        )
        batch.add_column(
            sa.Column(
                "ipmi_retention_unit",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'day'"),
                comment="硬件事件保留单位 minute/hour/day/week/month",
            )
        )
        batch.add_column(
            sa.Column(
                "kernel_retention_value",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("7"),
                comment="内核风险事件保留数量",
            )
        )
        batch.add_column(
            sa.Column(
                "kernel_retention_unit",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'day'"),
                comment="内核风险事件保留单位 minute/hour/day/week/month",
            )
        )
    op.add_column(
        "ipmi_event",
        sa.Column(
            "event_time",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="BMC事件时间UTC",
        ),
    )
    with op.batch_alter_table("alert_record", recreate="always") as batch:
        batch.alter_column(
            "robot_id",
            existing_type=sa.Integer(),
            existing_nullable=False,
            nullable=True,
            comment="机器人；站内告警为空",
        )
    # 历史 IPMI SEL 为多年前旧记录，不再保留；内核噪声事件同步清理
    op.execute("DELETE FROM ipmi_event")
    op.execute(
        "DELETE FROM kernel_event WHERE category IS NULL OR category = 'OTHER' "
        "OR normalized_code IS NULL OR normalized_code LIKE 'OTHER%'"
    )
    now = datetime.now(UTC).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S.%f")
    bind = op.get_bind()
    for rule in _default_rules():
        exists = bind.execute(
            sa.text("SELECT 1 FROM risk_rule WHERE rule_code = :code"),
            {"code": rule["rule_code"]},
        ).first()
        if exists:
            continue
        bind.execute(
            sa.text(
                """
                INSERT INTO risk_rule (
                    rule_code, name, metric_code, dimension_pattern, operator,
                    threshold_value, threshold_unit, duration_sec, compare_window_sec,
                    baseline_window_days, severity, scope_type, scope_id,
                    dedup_window_sec, silence_window_sec, enabled, description,
                    created_by, version, parameters_json, updated_at, created_at,
                    deleted_flag
                ) VALUES (
                    :rule_code, :name, :metric_code, NULL, :operator,
                    :threshold_value, :threshold_unit, 0, :compare_window_sec,
                    NULL, :severity, 'global', NULL,
                    300, 1800, 1, :description,
                    NULL, 1, :parameters_json, :now, :now,
                    0
                )
                """
            ),
            {
                "rule_code": rule["rule_code"],
                "name": rule["name"],
                "metric_code": rule["metric_code"],
                "operator": rule["operator"],
                "threshold_value": rule["threshold_value"],
                "threshold_unit": rule["threshold_unit"],
                "compare_window_sec": rule["compare_window_sec"],
                "severity": rule["severity"],
                "description": rule["description"],
                "parameters_json": json.dumps(rule["parameters_json"], ensure_ascii=False),
                "now": now,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    for code in NEW_RULE_CODES:
        bind.execute(
            sa.text("DELETE FROM risk_rule WHERE rule_code = :code"),
            {"code": code},
        )
    op.execute("DELETE FROM alert_record WHERE channel = 'internal'")
    with op.batch_alter_table("alert_record", recreate="always") as batch:
        batch.alter_column(
            "robot_id",
            existing_type=sa.Integer(),
            existing_nullable=True,
            nullable=False,
            comment="机器人",
        )
    with op.batch_alter_table("collect_policy", recreate="always") as batch:
        batch.drop_column("kernel_retention_unit")
        batch.drop_column("kernel_retention_value")
        batch.drop_column("ipmi_retention_unit")
        batch.drop_column("ipmi_retention_value")
    with op.batch_alter_table("ipmi_event") as batch:
        batch.drop_column("event_time")
