"""将已有告警标题收敛为采集项/指标名称，去除等级和节点冗余信息

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-20 15:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_TITLES = {
    "cpu_user_pct": "CPU 使用率",
    "cpu_sys_pct": "CPU 使用率",
    "cpu_iowait_pct": "CPU IO 等待",
    "cpu_steal_pct": "CPU 被抢占",
    "cpu_idle_pct": "CPU 空闲率",
    "load1": "系统负载",
    "load5": "系统负载",
    "load15": "系统负载",
    "cpu_procs_blocked": "阻塞进程",
    "mem_used_pct": "内存使用率",
    "mem_swap_used_pct": "Swap 使用率",
    "mem_oom_kill_count": "OOM 杀进程次数",
    "fs_used_pct": "文件系统使用率",
    "fs_inode_used_pct": "文件系统 inode 使用率",
    "fs_readonly": "文件系统只读",
    "disk_await_ms": "磁盘 IO 等待",
    "disk_util_pct": "磁盘 IO 繁忙度",
    "disk_read_kbps": "磁盘读速率",
    "disk_write_kbps": "磁盘写速率",
    "nic_link_state": "网卡链路状态",
    "nic_rx_errors": "网卡接收错误",
    "nic_tx_errors": "网卡发送错误",
    "nic_rx_dropped": "网卡接收丢包",
    "nic_tx_dropped": "网卡发送丢包",
    "nic_rx_kbps": "网卡接收速率",
    "nic_tx_kbps": "网卡发送速率",
    "raid_ctrl_status": "RAID 控制器状态",
    "raid_ctrl_temperature_c": "RAID 控制器温度",
    "raid_vd_state": "RAID 虚拟盘状态",
    "raid_vd_bg_progress_pct": "RAID 后台任务进度",
    "raid_pd_state": "RAID 物理盘状态",
    "raid_pd_smart_status": "RAID 物理盘 SMART 状态",
    "raid_pd_predictive_failure": "RAID 物理盘预测故障",
    "raid_pd_media_error_count": "RAID 物理盘介质错误",
    "raid_pd_temperature_c": "RAID 物理盘温度",
    "raid_pd_rebuild_pct": "RAID 物理盘重建进度",
    "service_active_state": "服务状态",
    "service_restart_count": "服务重启",
    "kernel_event_count": "内核错误日志",
    "new_error_event_count": "内核错误日志",
    "ipmi_event_count": "硬件告警日志",
    "smart_health_issue_count": "磁盘健康检查",
    "memory_edac_ce_count": "内存可纠正错误",
    "memory_edac_ue_count": "内存不可纠正错误",
}

SELECT_ALERTS = sa.text(
    """
    SELECT a.id, a.title, e.metric_code, r.name AS rule_name
    FROM alert_record a
    LEFT JOIN risk_event e ON e.id = a.risk_event_id
    LEFT JOIN risk_rule r ON r.id = e.rule_id
    """
)


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(SELECT_ALERTS).mappings().all()
    for row in rows:
        title = ALERT_TITLES.get(row["metric_code"]) or row["rule_name"]
        if title and row["title"] != title:
            bind.execute(
                sa.text("UPDATE alert_record SET title = :title WHERE id = :id"),
                {"title": title, "id": row["id"]},
            )


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT a.id, a.severity, r.name AS rule_name, n.hostname
            FROM alert_record a
            LEFT JOIN risk_event e ON e.id = a.risk_event_id
            LEFT JOIN risk_rule r ON r.id = e.rule_id
            LEFT JOIN node n ON n.id = a.node_id
            """
        )
    ).mappings().all()
    for row in rows:
        if not row["rule_name"] or not row["hostname"]:
            continue
        title = f"[{row['severity']}] {row['rule_name']} - {row['hostname']}"
        bind.execute(
            sa.text("UPDATE alert_record SET title = :title WHERE id = :id"),
            {"title": title, "id": row["id"]},
        )
