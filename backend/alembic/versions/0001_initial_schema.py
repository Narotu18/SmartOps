"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-10-20 15:19:41.740276

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "collect_policy",
        sa.Column("name", sa.String(length=64), nullable=False, comment="策略名称"),
        sa.Column(
            "scope_type",
            sa.String(length=16),
            nullable=False,
            comment="global/cluster/node",
        ),
        sa.Column(
            "scope_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="作用范围对象ID；全局为空",
        ),
        sa.Column(
            "interval_sec", sa.Integer(), nullable=False, comment="基础采集周期秒"
        ),
        sa.Column(
            "raid_interval_sec", sa.Integer(), nullable=False, comment="RAID采集周期秒"
        ),
        sa.Column(
            "kernel_interval_sec",
            sa.Integer(),
            nullable=False,
            comment="内核日志周期秒",
        ),
        sa.Column("timeout_sec", sa.Integer(), nullable=False, comment="单命令超时秒"),
        sa.Column("retry_times", sa.Integer(), nullable=False, comment="失败重试次数"),
        sa.Column(
            "items_json",
            sa.JSON(),
            nullable=False,
            comment="采集项开关，不接受任意命令",
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column("version", sa.Integer(), nullable=False, comment="策略版本"),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "scope_type IN ('global','cluster','node')",
            name=op.f("ck_collect_policy_scope_type"),
        ),
        sa.CheckConstraint(
            "interval_sec >= 60 AND interval_sec <= 3600",
            name=op.f("ck_collect_policy_interval_range"),
        ),
        sa.CheckConstraint(
            "raid_interval_sec >= 60 AND kernel_interval_sec >= 60",
            name=op.f("ck_collect_policy_slow_interval"),
        ),
        sa.CheckConstraint(
            "timeout_sec > 0 AND retry_times >= 0",
            name=op.f("ck_collect_policy_timeout_retry"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collect_policy")),
        comment="采集策略；scope_id为多态关联，由应用校验",
    )
    with op.batch_alter_table("collect_policy", schema=None) as batch_op:
        batch_op.create_index(
            "ix_collect_policy_scope", ["scope_type", "scope_id"], unique=False
        )

    op.create_table(
        "dingtalk_robot",
        sa.Column("name", sa.String(length=64), nullable=False, comment="机器人名称"),
        sa.Column(
            "webhook_cipher",
            sa.Text(),
            nullable=False,
            comment="Webhook AES-GCM密文及标签，Base64",
        ),
        sa.Column(
            "webhook_iv",
            sa.String(length=64),
            nullable=False,
            comment="Webhook独立12字节随机nonce，Base64",
        ),
        sa.Column(
            "secret_cipher",
            sa.Text(),
            nullable=True,
            comment="加签密钥AES-GCM密文及标签",
        ),
        sa.Column(
            "secret_iv",
            sa.String(length=64),
            nullable=True,
            comment="加签密钥独立nonce，与Webhook不复用",
        ),
        sa.Column(
            "encryption_key_id",
            sa.String(length=64),
            nullable=False,
            comment="外置加密密钥版本",
        ),
        sa.Column(
            "at_mobiles",
            sa.String(length=512),
            nullable=True,
            comment="需@的手机号列表，逗号分隔，日志脱敏",
        ),
        sa.Column("at_all", sa.Boolean(), nullable=False, comment="是否@全体"),
        sa.Column(
            "scope_type",
            sa.String(length=16),
            nullable=False,
            comment="global/cluster/node",
        ),
        sa.Column(
            "scope_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="多态范围对象ID，应用校验",
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "rate_limit_per_min",
            sa.Integer(),
            nullable=False,
            comment="平台配置的每分钟限流值，非官方额度声明",
        ),
        sa.Column(
            "last_test_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="最近测试UTC",
        ),
        sa.Column(
            "last_test_result",
            sa.String(length=255),
            nullable=True,
            comment="最近测试结果脱敏摘要",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "rate_limit_per_min > 0", name=op.f("ck_dingtalk_robot_rate_limit")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dingtalk_robot")),
        comment="钉钉告警通道，全部密钥外置加密，不回传明文",
    )
    with op.batch_alter_table("dingtalk_robot", schema=None) as batch_op:
        batch_op.create_index(
            "ix_dingtalk_robot_scope", ["scope_type", "scope_id"], unique=False
        )

    op.create_table(
        "sys_user",
        sa.Column(
            "username", sa.String(length=64), nullable=False, comment="唯一用户名"
        ),
        sa.Column(
            "password_hash",
            sa.String(length=255),
            nullable=False,
            comment="Argon2或bcrypt密码哈希",
        ),
        sa.Column(
            "display_name", sa.String(length=64), nullable=True, comment="显示名称"
        ),
        sa.Column(
            "role",
            sa.String(length=16),
            nullable=False,
            comment="admin/operator/viewer",
        ),
        sa.Column("email", sa.String(length=128), nullable=True, comment="邮箱"),
        sa.Column(
            "dingtalk_user_id",
            sa.String(length=64),
            nullable=True,
            comment="钉钉用户标识",
        ),
        sa.Column("status", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "last_login_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="最近登录UTC",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "role IN ('admin','operator','viewer')", name=op.f("ck_sys_user_role")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_user")),
        sa.UniqueConstraint("username", name=op.f("uq_sys_user_username")),
        comment="平台用户；禁止内置默认密码和明文密码",
    )
    op.create_table(
        "alert_silence",
        sa.Column("name", sa.String(length=64), nullable=False, comment="静默名称"),
        sa.Column(
            "scope_type",
            sa.String(length=16),
            nullable=False,
            comment="global/cluster/node",
        ),
        sa.Column(
            "scope_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="多态范围ID，应用校验",
        ),
        sa.Column(
            "metric_code",
            sa.String(length=64),
            nullable=True,
            comment="指标编码，空表示全部",
        ),
        sa.Column(
            "severity", sa.String(length=8), nullable=True, comment="等级，空表示全部"
        ),
        sa.Column(
            "start_at", app.db.base.UTCDateTime(), nullable=False, comment="静默开始UTC"
        ),
        sa.Column(
            "end_at", app.db.base.UTCDateTime(), nullable=False, comment="静默结束UTC"
        ),
        sa.Column("reason", sa.String(length=255), nullable=False, comment="静默原因"),
        sa.Column(
            "created_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="创建用户",
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "end_at > start_at", name=op.f("ck_alert_silence_time_range")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["sys_user.id"],
            name=op.f("fk_alert_silence_created_by_sys_user"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_silence")),
        comment="静默仅抑制通知，不停止采集及风险事件生成",
    )
    with op.batch_alter_table("alert_silence", schema=None) as batch_op:
        batch_op.create_index(
            "ix_alert_silence_scope_time",
            ["scope_type", "scope_id", "start_at", "end_at"],
            unique=False,
        )

    op.create_table(
        "audit_log",
        sa.Column(
            "user_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="操作用户；系统任务为空",
        ),
        sa.Column(
            "username", sa.String(length=64), nullable=True, comment="操作用户名快照"
        ),
        sa.Column("action", sa.String(length=64), nullable=False, comment="操作编码"),
        sa.Column(
            "resource_type", sa.String(length=32), nullable=True, comment="资源类型"
        ),
        sa.Column("resource_id", sa.String(length=64), nullable=True, comment="资源ID"),
        sa.Column(
            "method",
            sa.String(length=16),
            nullable=True,
            comment="HTTP方法，后台任务为空",
        ),
        sa.Column("path", sa.String(length=255), nullable=True, comment="接口路径"),
        sa.Column(
            "request_id", sa.String(length=64), nullable=True, comment="链路追踪ID"
        ),
        sa.Column(
            "detail_json",
            sa.JSON(),
            nullable=True,
            comment="变更前后脱敏摘要及执行结果",
        ),
        sa.Column("client_ip", sa.String(length=45), nullable=True, comment="客户端IP"),
        sa.Column(
            "user_agent", sa.String(length=255), nullable=True, comment="客户端标识"
        ),
        sa.Column(
            "result", sa.String(length=16), nullable=False, comment="success/failed"
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["sys_user.id"], name=op.f("fk_audit_log_user_id_sys_user")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
        comment="追加式审计；禁止记录密码、私钥、token及完整Webhook；不做物理分区",
    )
    with op.batch_alter_table("audit_log", schema=None) as batch_op:
        batch_op.create_index("ix_audit_log_action", ["action"], unique=False)
        batch_op.create_index("ix_audit_log_request", ["request_id"], unique=False)
        batch_op.create_index("ix_audit_log_time", ["created_at"], unique=False)
        batch_op.create_index("ix_audit_log_user", ["user_id"], unique=False)

    op.create_table(
        "cluster",
        sa.Column(
            "cluster_code", sa.String(length=32), nullable=False, comment="集群编码"
        ),
        sa.Column("name", sa.String(length=64), nullable=False, comment="集群名称"),
        sa.Column(
            "env", sa.String(length=16), nullable=False, comment="环境prod/staging/test"
        ),
        sa.Column("region", sa.String(length=64), nullable=True, comment="地域或机房"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="负责人"),
        sa.Column(
            "description", sa.String(length=255), nullable=True, comment="集群描述"
        ),
        sa.Column("status", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "created_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="创建用户",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.Column(
            "deleted_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="软删除时间，UTC",
        ),
        sa.Column(
            "deleted_flag",
            sa.BigInteger(),
            server_default="0",
            nullable=False,
            comment="未删除为0；删除时设置为本行主键，保证唯一性",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["sys_user.id"], name=op.f("fk_cluster_created_by_sys_user")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cluster")),
        sa.UniqueConstraint(
            "cluster_code", "deleted_flag", name=op.f("uq_cluster_cluster_code")
        ),
        sa.UniqueConstraint("name", "deleted_flag", name=op.f("uq_cluster_name")),
        comment="集群资产",
    )
    with op.batch_alter_table("cluster", schema=None) as batch_op:
        batch_op.create_index("ix_cluster_env_status", ["env", "status"], unique=False)

    op.create_table(
        "risk_rule",
        sa.Column(
            "rule_code", sa.String(length=32), nullable=False, comment="唯一规则编码"
        ),
        sa.Column("name", sa.String(length=128), nullable=False, comment="规则名称"),
        sa.Column(
            "metric_code", sa.String(length=64), nullable=False, comment="目标指标编码"
        ),
        sa.Column(
            "dimension_pattern",
            sa.String(length=128),
            nullable=True,
            comment="维度匹配表达式，不得作为shell输入",
        ),
        sa.Column(
            "operator",
            sa.String(length=32),
            nullable=False,
            comment="gt/lt/rate_gt/zscore_gt/predict_full等",
        ),
        sa.Column(
            "threshold_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="数值阈值，状态规则可为空",
        ),
        sa.Column(
            "threshold_unit",
            sa.String(length=16),
            nullable=True,
            comment="阈值单位%/KiB/ms/count/day等",
        ),
        sa.Column(
            "duration_sec", sa.Integer(), nullable=False, comment="连续持续时间秒"
        ),
        sa.Column(
            "compare_window_sec", sa.Integer(), nullable=False, comment="历史对比窗口秒"
        ),
        sa.Column(
            "baseline_window_days", sa.Integer(), nullable=True, comment="基线窗口天数"
        ),
        sa.Column(
            "severity", sa.String(length=8), nullable=False, comment="严重等级P0至P3"
        ),
        sa.Column(
            "scope_type",
            sa.String(length=16),
            nullable=False,
            comment="global/cluster/node",
        ),
        sa.Column(
            "scope_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="多态作用范围ID，全局为空，应用校验",
        ),
        sa.Column(
            "dedup_window_sec", sa.Integer(), nullable=False, comment="事件去重窗口秒"
        ),
        sa.Column(
            "silence_window_sec",
            sa.Integer(),
            nullable=False,
            comment="重复通知抑制窗口秒",
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "description",
            sa.String(length=512),
            nullable=True,
            comment="规则说明及判断依据",
        ),
        sa.Column(
            "created_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="创建用户",
        ),
        sa.Column("version", sa.Integer(), nullable=False, comment="每次修改递增版本"),
        sa.Column(
            "parameters_json",
            sa.JSON(),
            nullable=True,
            comment="最小样本数、状态集合、趋势拟合门槛等参数",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "severity IN ('P0','P1','P2','P3')", name=op.f("ck_risk_rule_severity")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["sys_user.id"],
            name=op.f("fk_risk_rule_created_by_sys_user"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_rule")),
        sa.UniqueConstraint("rule_code", name=op.f("uq_risk_rule_rule_code")),
        comment="可解释风险规则；变更版本及历史快照写入事件和审计",
    )
    with op.batch_alter_table("risk_rule", schema=None) as batch_op:
        batch_op.create_index(
            "ix_risk_rule_scope", ["scope_type", "scope_id"], unique=False
        )

    op.create_table(
        "sys_config",
        sa.Column("config_key", sa.String(length=64), nullable=False, comment="配置键"),
        sa.Column(
            "config_value", sa.Text(), nullable=False, comment="配置值，不存敏感密钥"
        ),
        sa.Column(
            "value_type",
            sa.String(length=16),
            nullable=False,
            comment="string/int/json/bool",
        ),
        sa.Column(
            "description", sa.String(length=255), nullable=True, comment="配置说明"
        ),
        sa.Column(
            "updated_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="最近修改用户",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间UTC",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["sys_user.id"],
            name=op.f("fk_sys_config_updated_by_sys_user"),
        ),
        sa.PrimaryKeyConstraint("config_key", name=op.f("pk_sys_config")),
        comment="平台非敏感配置；不得存储加密主密钥及凭据",
    )
    op.create_table(
        "node",
        sa.Column(
            "cluster_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="所属集群",
        ),
        sa.Column("hostname", sa.String(length=128), nullable=False, comment="主机名"),
        sa.Column("ip", sa.String(length=45), nullable=False, comment="IPv4或IPv6地址"),
        sa.Column("ssh_port", sa.Integer(), nullable=False, comment="SSH端口"),
        sa.Column(
            "ssh_user",
            sa.String(length=32),
            nullable=False,
            comment="SSH账号root/cloud",
        ),
        sa.Column(
            "host_key_algorithm",
            sa.String(length=64),
            nullable=True,
            comment="经带外核验的SSH主机公钥算法",
        ),
        sa.Column(
            "host_key_public",
            sa.Text(),
            nullable=True,
            comment="经带外核验的SSH主机公钥，不自动信任首次连接",
        ),
        sa.Column(
            "host_key_fingerprint",
            sa.String(length=128),
            nullable=True,
            comment="SSH主机公钥SHA256指纹，与登录私钥指纹分离",
        ),
        sa.Column(
            "os_type", sa.String(length=32), nullable=True, comment="操作系统类型"
        ),
        sa.Column(
            "os_version", sa.String(length=64), nullable=True, comment="操作系统版本"
        ),
        sa.Column(
            "kernel_version", sa.String(length=64), nullable=True, comment="内核版本"
        ),
        sa.Column("cpu_cores", sa.Integer(), nullable=True, comment="CPU核数"),
        sa.Column(
            "mem_total_kb",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="内存总量KiB",
        ),
        sa.Column("node_role", sa.String(length=32), nullable=True, comment="节点角色"),
        sa.Column("rack", sa.String(length=64), nullable=True, comment="机架"),
        sa.Column("room", sa.String(length=64), nullable=True, comment="机房"),
        sa.Column(
            "tags", sa.String(length=255), nullable=True, comment="标签，逗号分隔"
        ),
        sa.Column(
            "collect_policy_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="采集策略",
        ),
        sa.Column(
            "monitor_enabled", sa.Boolean(), nullable=False, comment="是否纳入采集"
        ),
        sa.Column(
            "collect_interval_sec",
            sa.Integer(),
            nullable=False,
            comment="未指定策略时的采集周期秒",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            comment="online/offline/unknown；不可据采集失败直接判宕机",
        ),
        sa.Column(
            "last_collect_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="最近采集时间UTC",
        ),
        sa.Column(
            "last_collect_status",
            sa.String(length=16),
            nullable=True,
            comment="success/partial/failed",
        ),
        sa.Column(
            "last_collect_error",
            sa.String(length=512),
            nullable=True,
            comment="最近采集失败原因，脱敏",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.Column(
            "deleted_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="软删除时间，UTC",
        ),
        sa.Column(
            "deleted_flag",
            sa.BigInteger(),
            server_default="0",
            nullable=False,
            comment="未删除为0；删除时设置为本行主键，保证唯一性",
        ),
        sa.CheckConstraint(
            "ssh_user IN ('root','cloud')", name=op.f("ck_node_ssh_user")
        ),
        sa.CheckConstraint(
            "collect_interval_sec BETWEEN 60 AND 3600",
            name=op.f("ck_node_interval_range"),
        ),
        sa.CheckConstraint(
            "ssh_port BETWEEN 1 AND 65535", name=op.f("ck_node_ssh_port")
        ),
        sa.ForeignKeyConstraint(
            ["cluster_id"], ["cluster.id"], name=op.f("fk_node_cluster_id_cluster")
        ),
        sa.ForeignKeyConstraint(
            ["collect_policy_id"],
            ["collect_policy.id"],
            name=op.f("fk_node_collect_policy_id_collect_policy"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_node")),
        sa.UniqueConstraint(
            "cluster_id", "ip", "deleted_flag", name=op.f("uq_node_cluster_id")
        ),
        comment="服务器资产；仅允许只读SSH采集",
    )
    with op.batch_alter_table("node", schema=None) as batch_op:
        batch_op.create_index(
            "ix_node_cluster_status", ["cluster_id", "status"], unique=False
        )
        batch_op.create_index("ix_node_hostname", ["hostname"], unique=False)
        batch_op.create_index(
            "ix_node_monitor_enabled", ["monitor_enabled"], unique=False
        )

    op.create_table(
        "collect_run",
        sa.Column(
            "run_uuid", sa.String(length=36), nullable=False, comment="唯一批次UUID"
        ),
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="节点",
        ),
        sa.Column(
            "policy_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="策略",
        ),
        sa.Column(
            "policy_version", sa.Integer(), nullable=True, comment="执行时策略版本"
        ),
        sa.Column(
            "policy_snapshot",
            sa.JSON(),
            nullable=True,
            comment="执行时策略快照，不含凭据",
        ),
        sa.Column(
            "scheduled_slot",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="调度时间槽UTC；手动触发为空，允许多次",
        ),
        sa.Column(
            "trigger_type",
            sa.String(length=16),
            nullable=False,
            comment="schedule/manual",
        ),
        sa.Column(
            "triggered_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="手动触发用户",
        ),
        sa.Column(
            "started_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="开始时间UTC",
        ),
        sa.Column(
            "finished_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="结束时间UTC",
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=True, comment="耗时毫秒"),
        sa.Column("status", sa.String(length=16), nullable=False, comment="批次状态"),
        sa.Column("items_total", sa.Integer(), nullable=False, comment="总采集项数"),
        sa.Column("items_success", sa.Integer(), nullable=False, comment="成功项数"),
        sa.Column("items_failed", sa.Integer(), nullable=False, comment="失败项数"),
        sa.Column(
            "ssh_user", sa.String(length=32), nullable=False, comment="执行账号快照"
        ),
        sa.Column("error_code", sa.String(length=32), nullable=True, comment="错误码"),
        sa.Column(
            "error_msg", sa.String(length=1024), nullable=True, comment="脱敏错误摘要"
        ),
        sa.Column(
            "raw_log_path",
            sa.String(length=255),
            nullable=True,
            comment="平台本地脱敏原始输出归档路径",
        ),
        sa.Column(
            "raw_log_sha256", sa.String(length=64), nullable=True, comment="归档SHA256"
        ),
        sa.Column(
            "collector_version",
            sa.String(length=32),
            nullable=False,
            comment="采集器版本",
        ),
        sa.Column(
            "command_registry_version",
            sa.String(length=32),
            nullable=False,
            comment="只读命令白名单版本",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "status IN ('queued','running','success','partial','failed')",
            name=op.f("ck_collect_run_status"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_collect_run_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["collect_policy.id"],
            name=op.f("fk_collect_run_policy_id_collect_policy"),
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by"],
            ["sys_user.id"],
            name=op.f("fk_collect_run_triggered_by_sys_user"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collect_run")),
        sa.UniqueConstraint(
            "node_id", "scheduled_slot", name=op.f("uq_collect_run_node_id")
        ),
        sa.UniqueConstraint("run_uuid", name=op.f("uq_collect_run_run_uuid")),
        comment="采集批次和不可变执行配置快照",
    )
    with op.batch_alter_table("collect_run", schema=None) as batch_op:
        batch_op.create_index(
            "ix_collect_run_node_time", ["node_id", "started_at"], unique=False
        )
        batch_op.create_index(
            "ix_collect_run_status_time", ["status", "started_at"], unique=False
        )

    op.create_table(
        "metric_baseline",
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="节点",
        ),
        sa.Column(
            "metric_code", sa.String(length=64), nullable=False, comment="指标编码"
        ),
        sa.Column(
            "dimension",
            sa.String(length=128),
            server_default=sa.text("''"),
            nullable=False,
            comment="指标维度，无维度为空字符串",
        ),
        sa.Column("window_days", sa.Integer(), nullable=False, comment="基线窗口天数"),
        sa.Column(
            "p50", sa.Numeric(precision=24, scale=6), nullable=True, comment="50分位值"
        ),
        sa.Column(
            "p95", sa.Numeric(precision=24, scale=6), nullable=True, comment="95分位值"
        ),
        sa.Column(
            "p99", sa.Numeric(precision=24, scale=6), nullable=True, comment="99分位值"
        ),
        sa.Column(
            "mean", sa.Numeric(precision=24, scale=6), nullable=True, comment="均值"
        ),
        sa.Column(
            "stddev",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="标准差；为0时不可直接做zscore除法",
        ),
        sa.Column(
            "min_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="最小值",
        ),
        sa.Column(
            "max_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="最大值",
        ),
        sa.Column("sample_count", sa.Integer(), nullable=False, comment="有效样本数"),
        sa.Column(
            "peer_group", sa.String(length=64), nullable=True, comment="同角色横向分组"
        ),
        sa.Column(
            "calculated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="计算时间UTC",
        ),
        sa.Column(
            "window_start",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="样本窗口起点UTC",
        ),
        sa.Column(
            "window_end",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="样本窗口终点UTC",
        ),
        sa.Column("version", sa.Integer(), nullable=False, comment="基线版本"),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_metric_baseline_node_id_node")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metric_baseline")),
        sa.UniqueConstraint(
            "node_id",
            "metric_code",
            "dimension",
            "window_days",
            "version",
            name=op.f("uq_metric_baseline_node_id"),
        ),
        comment="历史指标基线；按版本保留用于风险证据追溯",
    )
    op.create_table(
        "metric_hourly_agg",
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="节点",
        ),
        sa.Column(
            "metric_code", sa.String(length=64), nullable=False, comment="指标编码"
        ),
        sa.Column(
            "dimension",
            sa.String(length=128),
            server_default=sa.text("''"),
            nullable=False,
            comment="挂载点/设备/网卡；无维度使用空字符串以保证唯一性",
        ),
        sa.Column(
            "bucket_start",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="UTC小时桶起点",
        ),
        sa.Column(
            "avg_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="平均值，单位由metric_code定义",
        ),
        sa.Column(
            "max_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="最大值",
        ),
        sa.Column(
            "min_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="最小值",
        ),
        sa.Column(
            "p95_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="样本95分位，非分位数平均",
        ),
        sa.Column("sample_count", sa.Integer(), nullable=False, comment="有效样本数量"),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_metric_hourly_agg_node_id_node")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metric_hourly_agg")),
        sa.UniqueConstraint(
            "node_id",
            "metric_code",
            "dimension",
            "bucket_start",
            name=op.f("uq_metric_hourly_agg_node_id"),
        ),
        comment="指标小时聚合；MySQL按bucket_start月分区规划，初始不启用；启用前移除外键并使所有唯一键包含bucket_start；SQLite不分区",
    )
    op.create_table(
        "node_credential",
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="所属节点，唯一",
        ),
        sa.Column(
            "auth_type", sa.String(length=16), nullable=False, comment="password/key"
        ),
        sa.Column(
            "username",
            sa.String(length=32),
            nullable=False,
            comment="登录账号，必须与node.ssh_user一致",
        ),
        sa.Column(
            "secret_cipher",
            sa.Text(),
            nullable=False,
            comment="AES-256-GCM密文及认证标签，Base64编码",
        ),
        sa.Column(
            "secret_iv",
            sa.String(length=64),
            nullable=False,
            comment="每次加密随机生成的12字节nonce，Base64编码",
        ),
        sa.Column(
            "encryption_key_id",
            sa.String(length=64),
            nullable=False,
            comment="外置加密密钥版本，密钥不入库",
        ),
        sa.Column(
            "key_fingerprint",
            sa.String(length=128),
            nullable=True,
            comment="登录私钥对应的公钥指纹，非主机指纹",
        ),
        sa.Column(
            "passphrase_cipher",
            sa.Text(),
            nullable=True,
            comment="可选私钥口令密文及标签",
        ),
        sa.Column(
            "passphrase_iv",
            sa.String(length=64),
            nullable=True,
            comment="私钥口令独立nonce",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "rotated_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="最近轮换时间UTC",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "auth_type IN ('password','key')", name=op.f("ck_node_credential_auth_type")
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_node_credential_node_id_node")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_node_credential")),
        sa.UniqueConstraint("node_id", name=op.f("uq_node_credential_node_id")),
        comment="每节点一份当前加密凭据；历史轮换记录写审计，不保留旧密文",
    )
    op.create_table(
        "collect_run_item",
        sa.Column(
            "run_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="所属批次",
        ),
        sa.Column(
            "command_key", sa.String(length=64), nullable=False, comment="白名单命令键"
        ),
        sa.Column(
            "command_text",
            sa.String(length=512),
            nullable=False,
            comment="经过参数校验的只读命令快照",
        ),
        sa.Column(
            "category", sa.String(length=32), nullable=False, comment="采集项类别"
        ),
        sa.Column(
            "exit_code",
            sa.Integer(),
            nullable=True,
            comment="退出码；未执行或超时可为空",
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=True, comment="耗时毫秒"),
        sa.Column(
            "stdout_sha256",
            sa.String(length=64),
            nullable=True,
            comment="标准输出SHA256",
        ),
        sa.Column(
            "stdout_size",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="标准输出字节数",
        ),
        sa.Column(
            "stderr_excerpt",
            sa.String(length=1000),
            nullable=True,
            comment="脱敏标准错误摘要",
        ),
        sa.Column(
            "parse_status",
            sa.String(length=16),
            nullable=False,
            comment="success/failed/skipped/unsupported/permission_denied",
        ),
        sa.Column(
            "parse_error", sa.String(length=512), nullable=True, comment="解析失败原因"
        ),
        sa.Column(
            "parser_version", sa.String(length=32), nullable=True, comment="解析器版本"
        ),
        sa.Column(
            "output_truncated",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
            comment="输出是否被截断",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_collect_run_item_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collect_run_item")),
        comment="只读命令执行明细；禁止存储凭据或任意用户命令",
    )
    with op.batch_alter_table("collect_run_item", schema=None) as batch_op:
        batch_op.create_index(
            "ix_collect_run_item_command", ["command_key"], unique=False
        )
        batch_op.create_index("ix_collect_run_item_run", ["run_id"], unique=False)

    op.create_table(
        "cpu_metric",
        sa.Column("cpu_cores", sa.Integer(), nullable=True, comment="在线逻辑CPU核数"),
        sa.Column(
            "user_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="用户态占比%，差分计算",
        ),
        sa.Column(
            "sys_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="系统态占比%",
        ),
        sa.Column(
            "iowait_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="IO等待占比%",
        ),
        sa.Column(
            "steal_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="被宿主抢占占比%",
        ),
        sa.Column(
            "idle_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="空闲占比%",
        ),
        sa.Column(
            "irq_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="硬中断占比%",
        ),
        sa.Column(
            "softirq_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="软中断占比%",
        ),
        sa.Column(
            "load1",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
            comment="1分钟负载",
        ),
        sa.Column(
            "load5",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
            comment="5分钟负载",
        ),
        sa.Column(
            "load15",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
            comment="15分钟负载",
        ),
        sa.Column("procs_running", sa.Integer(), nullable=True, comment="运行进程数"),
        sa.Column("procs_blocked", sa.Integer(), nullable=True, comment="阻塞进程数"),
        sa.Column(
            "ctx_switches", sa.BigInteger(), nullable=True, comment="上下文切换累计数"
        ),
        sa.Column("interrupts", sa.BigInteger(), nullable=True, comment="累计中断次数"),
        sa.Column(
            "user_ticks",
            sa.BigInteger(),
            nullable=True,
            comment="proc/stat用户态累计USER_HZ，含guest",
        ),
        sa.Column(
            "nice_ticks",
            sa.BigInteger(),
            nullable=True,
            comment="nice累计USER_HZ，含guest_nice",
        ),
        sa.Column(
            "system_ticks", sa.BigInteger(), nullable=True, comment="系统态累计USER_HZ"
        ),
        sa.Column(
            "idle_ticks", sa.BigInteger(), nullable=True, comment="空闲累计USER_HZ"
        ),
        sa.Column(
            "iowait_ticks",
            sa.BigInteger(),
            nullable=True,
            comment="IO等待累计USER_HZ，可能回退需校验",
        ),
        sa.Column(
            "irq_ticks", sa.BigInteger(), nullable=True, comment="硬中断累计USER_HZ"
        ),
        sa.Column(
            "softirq_ticks", sa.BigInteger(), nullable=True, comment="软中断累计USER_HZ"
        ),
        sa.Column(
            "steal_ticks", sa.BigInteger(), nullable=True, comment="抢占累计USER_HZ"
        ),
        sa.Column(
            "guest_ticks",
            sa.BigInteger(),
            nullable=True,
            comment="客户态累计USER_HZ；总时间不可重复相加",
        ),
        sa.Column(
            "guest_nice_ticks",
            sa.BigInteger(),
            nullable=True,
            comment="客户nice累计USER_HZ；不可重复相加",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_cpu_metric_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_cpu_metric_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cpu_metric")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("cpu_metric", schema=None) as batch_op:
        batch_op.create_index(
            "ix_cpu_metric_node_time", ["node_id", "collected_at"], unique=False
        )
        batch_op.create_index("ix_cpu_metric_run", ["run_id"], unique=False)

    op.create_table(
        "disk_io_metric",
        sa.Column("device", sa.String(length=64), nullable=False, comment="块设备名"),
        sa.Column(
            "reads_completed", sa.BigInteger(), nullable=True, comment="累计读完成次数"
        ),
        sa.Column(
            "writes_completed", sa.BigInteger(), nullable=True, comment="累计写完成次数"
        ),
        sa.Column(
            "read_sectors",
            sa.BigInteger(),
            nullable=True,
            comment="累计读扇区，proc/diskstats固定512字节单位",
        ),
        sa.Column(
            "write_sectors",
            sa.BigInteger(),
            nullable=True,
            comment="累计写扇区，固定512字节单位",
        ),
        sa.Column(
            "read_time_ms",
            sa.BigInteger(),
            nullable=True,
            comment="累计读耗时毫秒，用于计算await",
        ),
        sa.Column(
            "write_time_ms", sa.BigInteger(), nullable=True, comment="累计写耗时毫秒"
        ),
        sa.Column(
            "io_in_progress", sa.Integer(), nullable=True, comment="正在进行的IO数"
        ),
        sa.Column(
            "io_time_ms", sa.BigInteger(), nullable=True, comment="累计IO活动毫秒"
        ),
        sa.Column(
            "weighted_io_time_ms",
            sa.BigInteger(),
            nullable=True,
            comment="累计加权IO毫秒",
        ),
        sa.Column(
            "sample_interval_ms",
            sa.BigInteger(),
            nullable=True,
            comment="同启动有效差分区间毫秒，首样本为空",
        ),
        sa.Column(
            "read_iops",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="每秒读IO数",
        ),
        sa.Column(
            "write_iops",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="每秒写IO数",
        ),
        sa.Column(
            "read_kbps",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="读吞吐KiB/s",
        ),
        sa.Column(
            "write_kbps",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="写吞吐KiB/s",
        ),
        sa.Column(
            "await_ms",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="平均读写耗时毫秒；无有效差分为空",
        ),
        sa.Column(
            "util_pct",
            sa.Numeric(precision=8, scale=2),
            nullable=True,
            comment="IO活动时间占比%，不是多队列设备饱和度",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_disk_io_metric_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_disk_io_metric_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_disk_io_metric")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("disk_io_metric", schema=None) as batch_op:
        batch_op.create_index(
            "ix_disk_io_metric_node_device_time",
            ["node_id", "device", "collected_at"],
            unique=False,
        )
        batch_op.create_index("ix_disk_io_metric_run", ["run_id"], unique=False)

    op.create_table(
        "fs_metric",
        sa.Column(
            "mount_point", sa.String(length=255), nullable=False, comment="挂载点"
        ),
        sa.Column("device", sa.String(length=128), nullable=True, comment="设备"),
        sa.Column(
            "fs_type", sa.String(length=32), nullable=True, comment="文件系统类型"
        ),
        sa.Column("total_kb", sa.BigInteger(), nullable=True, comment="总容量KiB"),
        sa.Column("used_kb", sa.BigInteger(), nullable=True, comment="已用容量KiB"),
        sa.Column("avail_kb", sa.BigInteger(), nullable=True, comment="可用容量KiB"),
        sa.Column(
            "used_pct",
            sa.Numeric(precision=8, scale=2),
            nullable=True,
            comment="容量使用率%，保留系统原始语义",
        ),
        sa.Column("inode_total", sa.BigInteger(), nullable=True, comment="inode总数"),
        sa.Column("inode_used", sa.BigInteger(), nullable=True, comment="已用inode数"),
        sa.Column(
            "inode_used_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="inode使用率%",
        ),
        sa.Column(
            "is_readonly",
            sa.Boolean(),
            nullable=True,
            comment="文件系统是否以只读方式挂载",
        ),
        sa.Column("mount_options", sa.Text(), nullable=True, comment="挂载参数"),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_fs_metric_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["collect_run.id"], name=op.f("fk_fs_metric_run_id_collect_run")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fs_metric")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("fs_metric", schema=None) as batch_op:
        batch_op.create_index(
            "ix_fs_metric_node_mount_time",
            ["node_id", "mount_point", "collected_at"],
            unique=False,
        )
        batch_op.create_index("ix_fs_metric_run", ["run_id"], unique=False)

    op.create_table(
        "kernel_event",
        sa.Column(
            "event_time",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="日志实际时间UTC；无法可靠换算为空",
        ),
        sa.Column(
            "monotonic_us",
            sa.BigInteger(),
            nullable=True,
            comment="从启动开始的日志时间微秒",
        ),
        sa.Column(
            "source_cursor",
            sa.String(length=512),
            nullable=True,
            comment="journal游标或日志源定位信息",
        ),
        sa.Column("level", sa.String(length=16), nullable=True, comment="内核日志等级"),
        sa.Column("facility", sa.String(length=32), nullable=True, comment="日志来源"),
        sa.Column(
            "category",
            sa.String(length=32),
            nullable=True,
            comment="MCE/EDAC/EXT4/SCSI/RAID/OOM/IO_ERROR/NIC",
        ),
        sa.Column(
            "normalized_code",
            sa.String(length=64),
            nullable=True,
            comment="归一化错误码",
        ),
        sa.Column("raw_line", sa.Text(), nullable=False, comment="脱敏原始日志行"),
        sa.Column(
            "fingerprint",
            sa.String(length=64),
            nullable=False,
            comment="归一化内容SHA256",
        ),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            nullable=False,
            comment="本窗口去重后的出现次数",
        ),
        sa.Column(
            "first_seen_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="窗口内首次出现UTC",
        ),
        sa.Column(
            "last_seen_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="窗口内最后出现UTC",
        ),
        sa.Column(
            "severity",
            sa.String(length=8),
            nullable=True,
            comment="归一化严重等级P0至P3",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_kernel_event_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_kernel_event_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kernel_event")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。 每采集窗口事件快照；fingerprint仅分组，不唯一，避免丢失重复事件。",
    )
    with op.batch_alter_table("kernel_event", schema=None) as batch_op:
        batch_op.create_index(
            "ix_kernel_event_category_severity", ["category", "severity"], unique=False
        )
        batch_op.create_index(
            "ix_kernel_event_fingerprint", ["node_id", "fingerprint"], unique=False
        )
        batch_op.create_index(
            "ix_kernel_event_node_time", ["node_id", "event_time"], unique=False
        )
        batch_op.create_index("ix_kernel_event_run", ["run_id"], unique=False)

    op.create_table(
        "mem_metric",
        sa.Column("mem_total_kb", sa.BigInteger(), nullable=True, comment="总内存KiB"),
        sa.Column("mem_free_kb", sa.BigInteger(), nullable=True, comment="空闲内存KiB"),
        sa.Column(
            "mem_available_kb", sa.BigInteger(), nullable=True, comment="可用内存KiB"
        ),
        sa.Column("buffers_kb", sa.BigInteger(), nullable=True, comment="缓冲KiB"),
        sa.Column("cached_kb", sa.BigInteger(), nullable=True, comment="缓存KiB"),
        sa.Column(
            "swap_total_kb", sa.BigInteger(), nullable=True, comment="Swap总量KiB"
        ),
        sa.Column(
            "swap_free_kb", sa.BigInteger(), nullable=True, comment="Swap剩余KiB"
        ),
        sa.Column(
            "used_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="基于MemAvailable的使用率%",
        ),
        sa.Column(
            "swap_used_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="Swap使用率%，未配置Swap为空",
        ),
        sa.Column(
            "oom_kill_count",
            sa.BigInteger(),
            nullable=True,
            comment="本次启动累计OOM kill；不支持时为空",
        ),
        sa.Column("dirty_kb", sa.BigInteger(), nullable=True, comment="脏页KiB"),
        sa.Column("writeback_kb", sa.BigInteger(), nullable=True, comment="回写KiB"),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_mem_metric_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_mem_metric_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mem_metric")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("mem_metric", schema=None) as batch_op:
        batch_op.create_index(
            "ix_mem_metric_node_time", ["node_id", "collected_at"], unique=False
        )
        batch_op.create_index("ix_mem_metric_run", ["run_id"], unique=False)

    op.create_table(
        "nic_metric",
        sa.Column("iface", sa.String(length=64), nullable=False, comment="网卡名"),
        sa.Column("mac", sa.String(length=32), nullable=True, comment="MAC地址"),
        sa.Column("speed_mbps", sa.Integer(), nullable=True, comment="协商速率Mbit/s"),
        sa.Column("duplex", sa.String(length=16), nullable=True, comment="双工状态"),
        sa.Column(
            "link_state", sa.String(length=16), nullable=True, comment="up/down/unknown"
        ),
        sa.Column("rx_bytes", sa.BigInteger(), nullable=True, comment="累计接收字节"),
        sa.Column("tx_bytes", sa.BigInteger(), nullable=True, comment="累计发送字节"),
        sa.Column("rx_packets", sa.BigInteger(), nullable=True, comment="累计收包"),
        sa.Column("tx_packets", sa.BigInteger(), nullable=True, comment="累计发包"),
        sa.Column(
            "rx_errors", sa.BigInteger(), nullable=True, comment="累计接收错误数"
        ),
        sa.Column(
            "tx_errors", sa.BigInteger(), nullable=True, comment="累计发送错误数"
        ),
        sa.Column(
            "rx_dropped", sa.BigInteger(), nullable=True, comment="累计接收丢包数"
        ),
        sa.Column(
            "tx_dropped", sa.BigInteger(), nullable=True, comment="累计发送丢包数"
        ),
        sa.Column(
            "sample_interval_ms",
            sa.BigInteger(),
            nullable=True,
            comment="有效差分间隔毫秒",
        ),
        sa.Column(
            "rx_kbps",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="接收速率KiB/s，首样本或计数回退为空",
        ),
        sa.Column(
            "tx_kbps",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="发送速率KiB/s",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_nic_metric_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_nic_metric_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_nic_metric")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("nic_metric", schema=None) as batch_op:
        batch_op.create_index(
            "ix_nic_metric_node_iface_time",
            ["node_id", "iface", "collected_at"],
            unique=False,
        )
        batch_op.create_index("ix_nic_metric_run", ["run_id"], unique=False)

    op.create_table(
        "risk_event",
        sa.Column(
            "event_no", sa.String(length=32), nullable=False, comment="唯一事件编号"
        ),
        sa.Column(
            "dedup_key",
            sa.String(length=128),
            nullable=False,
            comment="节点+规则+维度+事件周期的去重键",
        ),
        sa.Column(
            "cluster_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="触发时所属集群",
        ),
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="节点",
        ),
        sa.Column(
            "rule_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="触发规则",
        ),
        sa.Column(
            "rule_version", sa.Integer(), nullable=False, comment="触发时规则版本"
        ),
        sa.Column(
            "rule_snapshot", sa.JSON(), nullable=False, comment="触发时不可变规则快照"
        ),
        sa.Column(
            "metric_code", sa.String(length=64), nullable=False, comment="指标编码"
        ),
        sa.Column(
            "dimension", sa.String(length=128), nullable=False, comment="指标维度"
        ),
        sa.Column(
            "current_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="当前数值；状态类风险为空",
        ),
        sa.Column(
            "baseline_value",
            sa.Numeric(precision=24, scale=6),
            nullable=True,
            comment="使用的基线值",
        ),
        sa.Column(
            "deviation_ratio",
            sa.Numeric(precision=20, scale=6),
            nullable=True,
            comment="偏离比例；基线为0时为空",
        ),
        sa.Column(
            "risk_score",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="可解释风险分0至100，非故障概率",
        ),
        sa.Column(
            "severity", sa.String(length=8), nullable=False, comment="P0/P1/P2/P3"
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            comment="open/acked/closed/ignored",
        ),
        sa.Column(
            "first_triggered_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="首次触发UTC",
        ),
        sa.Column(
            "last_triggered_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="最近触发UTC",
        ),
        sa.Column(
            "trigger_count", sa.Integer(), nullable=False, comment="本周期触发次数"
        ),
        sa.Column(
            "run_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="采集证据；清理前必须固化evidence_json和归档哈希",
        ),
        sa.Column(
            "evidence_json",
            sa.JSON(),
            nullable=False,
            comment="样本、时间、基线版本、拟合质量、命令哈希及批次UUID等证据快照",
        ),
        sa.Column(
            "ack_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="确认人",
        ),
        sa.Column(
            "ack_at", app.db.base.UTCDateTime(), nullable=True, comment="确认时间UTC"
        ),
        sa.Column(
            "closed_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="关闭人，自动恢复为空",
        ),
        sa.Column(
            "closed_at", app.db.base.UTCDateTime(), nullable=True, comment="关闭时间UTC"
        ),
        sa.Column(
            "ignored_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="忽略人",
        ),
        sa.Column(
            "ignored_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="忽略时间UTC",
        ),
        sa.Column(
            "resolution_note",
            sa.String(length=512),
            nullable=True,
            comment="关闭或忽略原因；完整变化历史写审计",
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "updated_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="更新时间，UTC",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.CheckConstraint(
            "severity IN ('P0','P1','P2','P3')", name=op.f("ck_risk_event_severity")
        ),
        sa.CheckConstraint(
            "status IN ('open','acked','closed','ignored')",
            name=op.f("ck_risk_event_status"),
        ),
        sa.ForeignKeyConstraint(
            ["ack_by"], ["sys_user.id"], name=op.f("fk_risk_event_ack_by_sys_user")
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"],
            ["sys_user.id"],
            name=op.f("fk_risk_event_closed_by_sys_user"),
        ),
        sa.ForeignKeyConstraint(
            ["cluster_id"],
            ["cluster.id"],
            name=op.f("fk_risk_event_cluster_id_cluster"),
        ),
        sa.ForeignKeyConstraint(
            ["ignored_by"],
            ["sys_user.id"],
            name=op.f("fk_risk_event_ignored_by_sys_user"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_risk_event_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"], ["risk_rule.id"], name=op.f("fk_risk_event_rule_id_risk_rule")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_risk_event_run_id_collect_run"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_event")),
        sa.UniqueConstraint("dedup_key", name=op.f("uq_risk_event_dedup_key")),
        sa.UniqueConstraint("event_no", name=op.f("uq_risk_event_event_no")),
        comment="风险事件；dedup_key为含事件周期标识的SHA256，恢复后复发生成新周期，避免终身去重",
    )
    with op.batch_alter_table("risk_event", schema=None) as batch_op:
        batch_op.create_index(
            "ix_risk_event_cluster_severity", ["cluster_id", "severity"], unique=False
        )
        batch_op.create_index(
            "ix_risk_event_last_triggered", ["last_triggered_at"], unique=False
        )
        batch_op.create_index(
            "ix_risk_event_node_status", ["node_id", "status"], unique=False
        )

    op.create_table(
        "service_status",
        sa.Column(
            "service_name",
            sa.String(length=128),
            nullable=False,
            comment="systemd unit名称",
        ),
        sa.Column(
            "display_name", sa.String(length=255), nullable=True, comment="服务描述"
        ),
        sa.Column(
            "active_state", sa.String(length=32), nullable=True, comment="ActiveState"
        ),
        sa.Column("sub_state", sa.String(length=32), nullable=True, comment="SubState"),
        sa.Column(
            "enabled_state",
            sa.String(length=32),
            nullable=True,
            comment="UnitFileState",
        ),
        sa.Column("main_pid", sa.Integer(), nullable=True, comment="主进程PID"),
        sa.Column(
            "restart_count",
            sa.BigInteger(),
            nullable=True,
            comment="systemd NRestarts；计数可因unit重载重置",
        ),
        sa.Column(
            "memory_bytes",
            sa.BigInteger(),
            nullable=True,
            comment="MemoryCurrent字节；不可用为空",
        ),
        sa.Column(
            "cpu_pct",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
            comment="CPU差分占单核%，可超过100%",
        ),
        sa.Column(
            "cpu_usage_nsec",
            sa.BigInteger(),
            nullable=True,
            comment="CPUUsageNSec累计纳秒",
        ),
        sa.Column(
            "exec_start",
            sa.String(length=255),
            nullable=True,
            comment="原设计字段；存ExecMainStartTimestamp原始时间文本，非启动命令",
        ),
        sa.Column(
            "is_critical",
            sa.Boolean(),
            nullable=False,
            comment="采集时是否关键业务服务",
        ),
        sa.Column(
            "status_text", sa.String(length=255), nullable=True, comment="服务状态摘要"
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_service_status_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_service_status_run_id_collect_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_service_status")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。 仅保存systemctl查询状态，不含服务控制能力。",
    )
    with op.batch_alter_table("service_status", schema=None) as batch_op:
        batch_op.create_index(
            "ix_service_status_node_service_time",
            ["node_id", "service_name", "collected_at"],
            unique=False,
        )
        batch_op.create_index("ix_service_status_run", ["run_id"], unique=False)

    op.create_table(
        "alert_record",
        sa.Column(
            "alert_no", sa.String(length=32), nullable=False, comment="唯一告警编号"
        ),
        sa.Column(
            "risk_event_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="关联风险事件",
        ),
        sa.Column(
            "cluster_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="集群",
        ),
        sa.Column(
            "node_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="节点",
        ),
        sa.Column("channel", sa.String(length=16), nullable=False, comment="通知通道"),
        sa.Column(
            "robot_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="机器人",
        ),
        sa.Column(
            "severity", sa.String(length=8), nullable=False, comment="严重等级P0至P3"
        ),
        sa.Column("title", sa.String(length=255), nullable=False, comment="告警标题"),
        sa.Column(
            "content", sa.Text(), nullable=False, comment="脱敏告警正文及证据摘要"
        ),
        sa.Column(
            "push_status",
            sa.String(length=16),
            nullable=False,
            comment="pending/success/failed/retry/suppressed",
        ),
        sa.Column("retry_count", sa.Integer(), nullable=False, comment="已重试次数"),
        sa.Column(
            "next_retry_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="下次重试时间UTC",
        ),
        sa.Column(
            "http_status", sa.Integer(), nullable=True, comment="最近推送HTTP状态"
        ),
        sa.Column(
            "response_body",
            sa.String(length=1024),
            nullable=True,
            comment="钉钉业务响应脱敏摘要；HTTP200不代表业务成功",
        ),
        sa.Column(
            "sent_at",
            app.db.base.UTCDateTime(),
            nullable=True,
            comment="最近成功发送时间UTC",
        ),
        sa.Column(
            "ack_status", sa.String(length=16), nullable=False, comment="pending/acked"
        ),
        sa.Column(
            "ack_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="确认人",
        ),
        sa.Column(
            "ack_at", app.db.base.UTCDateTime(), nullable=True, comment="确认时间UTC"
        ),
        sa.Column("ack_note", sa.String(length=512), nullable=True, comment="确认备注"),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["ack_by"], ["sys_user.id"], name=op.f("fk_alert_record_ack_by_sys_user")
        ),
        sa.ForeignKeyConstraint(
            ["cluster_id"],
            ["cluster.id"],
            name=op.f("fk_alert_record_cluster_id_cluster"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_alert_record_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["risk_event_id"],
            ["risk_event.id"],
            name=op.f("fk_alert_record_risk_event_id_risk_event"),
        ),
        sa.ForeignKeyConstraint(
            ["robot_id"],
            ["dingtalk_robot.id"],
            name=op.f("fk_alert_record_robot_id_dingtalk_robot"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_record")),
        sa.UniqueConstraint("alert_no", name=op.f("uq_alert_record_alert_no")),
        comment="告警通知记录；网络超时后重试不保证钉钉外部消息恰好一次，重试历史写审计",
    )
    with op.batch_alter_table("alert_record", schema=None) as batch_op:
        batch_op.create_index(
            "ix_alert_record_cluster_time", ["cluster_id", "created_at"], unique=False
        )
        batch_op.create_index(
            "ix_alert_record_node_time", ["node_id", "created_at"], unique=False
        )
        batch_op.create_index(
            "ix_alert_record_retry", ["push_status", "next_retry_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_alert_record_risk_event_id"), ["risk_event_id"], unique=False
        )
        batch_op.create_index(
            "ix_alert_record_status_time", ["push_status", "created_at"], unique=False
        )

    op.create_table(
        "raid_controller",
        sa.Column(
            "tool",
            sa.String(length=16),
            nullable=False,
            comment="采集工具mvcli/storcli",
        ),
        sa.Column(
            "controller_index", sa.Integer(), nullable=False, comment="本机控制器编号"
        ),
        sa.Column("model", sa.String(length=64), nullable=True, comment="控制器型号"),
        sa.Column("vendor", sa.String(length=64), nullable=True, comment="厂商"),
        sa.Column(
            "serial",
            sa.String(length=128),
            nullable=True,
            comment="控制器序列号，跨批次稳定标识",
        ),
        sa.Column(
            "firmware_version", sa.String(length=64), nullable=True, comment="固件版本"
        ),
        sa.Column(
            "driver_version", sa.String(length=64), nullable=True, comment="驱动版本"
        ),
        sa.Column(
            "status",
            sa.String(length=64),
            nullable=True,
            comment="控制器原始状态，保留厂商差异",
        ),
        sa.Column(
            "temperature_c",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="摄氏温度",
        ),
        sa.Column(
            "cache_mode", sa.String(length=64), nullable=True, comment="缓存模式"
        ),
        sa.Column(
            "battery_state",
            sa.String(length=64),
            nullable=True,
            comment="BBU或电容状态",
        ),
        sa.Column("vd_count", sa.Integer(), nullable=True, comment="虚拟盘数量"),
        sa.Column("pd_count", sa.Integer(), nullable=True, comment="物理盘数量"),
        sa.Column(
            "run_item_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
            comment="只读命令证据明细",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_raid_controller_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["collect_run.id"],
            name=op.f("fk_raid_controller_run_id_collect_run"),
        ),
        sa.ForeignKeyConstraint(
            ["run_item_id"],
            ["collect_run_item.id"],
            name=op.f("fk_raid_controller_run_item_id_collect_run_item"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_controller")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("raid_controller", schema=None) as batch_op:
        batch_op.create_index(
            "ix_raid_controller_node_time", ["node_id", "collected_at"], unique=False
        )
        batch_op.create_index("ix_raid_controller_run", ["run_id"], unique=False)

    op.create_table(
        "raid_pd",
        sa.Column(
            "controller_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="同批次控制器快照ID",
        ),
        sa.Column("enclosure_id", sa.Integer(), nullable=True, comment="机框编号"),
        sa.Column("slot_id", sa.Integer(), nullable=True, comment="槽位编号"),
        sa.Column("pd_id", sa.Integer(), nullable=True, comment="厂商物理盘编号"),
        sa.Column("model", sa.String(length=128), nullable=True, comment="硬盘型号"),
        sa.Column(
            "serial",
            sa.String(length=128),
            nullable=True,
            comment="硬盘序列号，用于跨批次及更换识别",
        ),
        sa.Column("firmware", sa.String(length=64), nullable=True, comment="固件版本"),
        sa.Column(
            "media_type", sa.String(length=16), nullable=True, comment="HDD/SSD/unknown"
        ),
        sa.Column(
            "capacity_gb",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="容量GiB",
        ),
        sa.Column(
            "state",
            sa.String(length=64),
            nullable=True,
            comment="厂商原始状态Online/Failed/Unconfigured Good等",
        ),
        sa.Column(
            "smart_status",
            sa.String(length=32),
            nullable=True,
            comment="SMART状态；工具不支持时为空，不推断健康",
        ),
        sa.Column(
            "predictive_failure",
            sa.Boolean(),
            nullable=True,
            comment="厂商预测故障标记，不支持时为空",
        ),
        sa.Column(
            "media_error_count", sa.BigInteger(), nullable=True, comment="累计介质错误"
        ),
        sa.Column(
            "other_error_count", sa.BigInteger(), nullable=True, comment="累计其他错误"
        ),
        sa.Column(
            "temperature_c",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="温度摄氏度",
        ),
        sa.Column(
            "rebuild_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="已有重建进度%，平台不得启动重建",
        ),
        sa.Column(
            "power_on_hours", sa.BigInteger(), nullable=True, comment="累计通电小时"
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["controller_id"],
            ["raid_controller.id"],
            name=op.f("fk_raid_pd_controller_id_raid_controller"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_raid_pd_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["collect_run.id"], name=op.f("fk_raid_pd_run_id_collect_run")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_pd")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("raid_pd", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_raid_pd_controller_id"), ["controller_id"], unique=False
        )
        batch_op.create_index(
            "ix_raid_pd_node_time", ["node_id", "collected_at"], unique=False
        )
        batch_op.create_index("ix_raid_pd_run", ["run_id"], unique=False)

    op.create_table(
        "raid_vd",
        sa.Column(
            "controller_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
            comment="同一批次控制器快照ID",
        ),
        sa.Column("vd_id", sa.Integer(), nullable=False, comment="厂商虚拟盘号"),
        sa.Column("name", sa.String(length=64), nullable=True, comment="虚拟盘名称"),
        sa.Column(
            "raid_level", sa.String(length=16), nullable=True, comment="RAID级别"
        ),
        sa.Column(
            "capacity_gb",
            sa.Numeric(precision=20, scale=4),
            nullable=True,
            comment="容量GiB，统一换算",
        ),
        sa.Column(
            "state",
            sa.String(length=64),
            nullable=True,
            comment="厂商原始状态Optimal/Degraded/Offline等",
        ),
        sa.Column("stripe_size_kb", sa.Integer(), nullable=True, comment="条带大小KiB"),
        sa.Column(
            "read_policy",
            sa.String(length=64),
            nullable=True,
            comment="只读查询所得读策略",
        ),
        sa.Column(
            "write_policy",
            sa.String(length=64),
            nullable=True,
            comment="只读查询所得写策略",
        ),
        sa.Column(
            "cache_policy",
            sa.String(length=64),
            nullable=True,
            comment="只读查询所得缓存策略",
        ),
        sa.Column(
            "bg_progress_pct",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
            comment="已有后台任务进度%，不主动启动任务",
        ),
        sa.Column(
            "consistency_check",
            sa.String(length=64),
            nullable=True,
            comment="已有一致性检查状态",
        ),
        sa.Column(
            "collected_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="样本采集时间UTC",
        ),
        sa.Column(
            "boot_id",
            sa.String(length=36),
            nullable=True,
            comment="内核启动UUID；变化时累计计数不可跨启动差分",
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
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
            comment="自增主键",
        ),
        sa.Column(
            "created_at",
            app.db.base.UTCDateTime(),
            nullable=False,
            comment="创建时间，UTC",
        ),
        sa.ForeignKeyConstraint(
            ["controller_id"],
            ["raid_controller.id"],
            name=op.f("fk_raid_vd_controller_id_raid_controller"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"], ["node.id"], name=op.f("fk_raid_vd_node_id_node")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["collect_run.id"], name=op.f("fk_raid_vd_run_id_collect_run")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_vd")),
        comment="时序快照；MySQL按collected_at月分区规划，初始迁移不启用物理分区。启用前必须移除本表及引用本表的外键，并使所有唯一键包含分区列；SQLite不分区。",
    )
    with op.batch_alter_table("raid_vd", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_raid_vd_controller_id"), ["controller_id"], unique=False
        )
        batch_op.create_index(
            "ix_raid_vd_node_time", ["node_id", "collected_at"], unique=False
        )
        batch_op.create_index("ix_raid_vd_run", ["run_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("raid_vd", schema=None) as batch_op:
        batch_op.drop_index("ix_raid_vd_run")
        batch_op.drop_index("ix_raid_vd_node_time")
        batch_op.drop_index(batch_op.f("ix_raid_vd_controller_id"))

    op.drop_table("raid_vd")
    with op.batch_alter_table("raid_pd", schema=None) as batch_op:
        batch_op.drop_index("ix_raid_pd_run")
        batch_op.drop_index("ix_raid_pd_node_time")
        batch_op.drop_index(batch_op.f("ix_raid_pd_controller_id"))

    op.drop_table("raid_pd")
    with op.batch_alter_table("raid_controller", schema=None) as batch_op:
        batch_op.drop_index("ix_raid_controller_run")
        batch_op.drop_index("ix_raid_controller_node_time")

    op.drop_table("raid_controller")
    with op.batch_alter_table("alert_record", schema=None) as batch_op:
        batch_op.drop_index("ix_alert_record_status_time")
        batch_op.drop_index(batch_op.f("ix_alert_record_risk_event_id"))
        batch_op.drop_index("ix_alert_record_retry")
        batch_op.drop_index("ix_alert_record_node_time")
        batch_op.drop_index("ix_alert_record_cluster_time")

    op.drop_table("alert_record")
    with op.batch_alter_table("service_status", schema=None) as batch_op:
        batch_op.drop_index("ix_service_status_run")
        batch_op.drop_index("ix_service_status_node_service_time")

    op.drop_table("service_status")
    with op.batch_alter_table("risk_event", schema=None) as batch_op:
        batch_op.drop_index("ix_risk_event_node_status")
        batch_op.drop_index("ix_risk_event_last_triggered")
        batch_op.drop_index("ix_risk_event_cluster_severity")

    op.drop_table("risk_event")
    with op.batch_alter_table("nic_metric", schema=None) as batch_op:
        batch_op.drop_index("ix_nic_metric_run")
        batch_op.drop_index("ix_nic_metric_node_iface_time")

    op.drop_table("nic_metric")
    with op.batch_alter_table("mem_metric", schema=None) as batch_op:
        batch_op.drop_index("ix_mem_metric_run")
        batch_op.drop_index("ix_mem_metric_node_time")

    op.drop_table("mem_metric")
    with op.batch_alter_table("kernel_event", schema=None) as batch_op:
        batch_op.drop_index("ix_kernel_event_run")
        batch_op.drop_index("ix_kernel_event_node_time")
        batch_op.drop_index("ix_kernel_event_fingerprint")
        batch_op.drop_index("ix_kernel_event_category_severity")

    op.drop_table("kernel_event")
    with op.batch_alter_table("fs_metric", schema=None) as batch_op:
        batch_op.drop_index("ix_fs_metric_run")
        batch_op.drop_index("ix_fs_metric_node_mount_time")

    op.drop_table("fs_metric")
    with op.batch_alter_table("disk_io_metric", schema=None) as batch_op:
        batch_op.drop_index("ix_disk_io_metric_run")
        batch_op.drop_index("ix_disk_io_metric_node_device_time")

    op.drop_table("disk_io_metric")
    with op.batch_alter_table("cpu_metric", schema=None) as batch_op:
        batch_op.drop_index("ix_cpu_metric_run")
        batch_op.drop_index("ix_cpu_metric_node_time")

    op.drop_table("cpu_metric")
    with op.batch_alter_table("collect_run_item", schema=None) as batch_op:
        batch_op.drop_index("ix_collect_run_item_run")
        batch_op.drop_index("ix_collect_run_item_command")

    op.drop_table("collect_run_item")
    op.drop_table("node_credential")
    op.drop_table("metric_hourly_agg")
    op.drop_table("metric_baseline")
    with op.batch_alter_table("collect_run", schema=None) as batch_op:
        batch_op.drop_index("ix_collect_run_status_time")
        batch_op.drop_index("ix_collect_run_node_time")

    op.drop_table("collect_run")
    with op.batch_alter_table("node", schema=None) as batch_op:
        batch_op.drop_index("ix_node_monitor_enabled")
        batch_op.drop_index("ix_node_hostname")
        batch_op.drop_index("ix_node_cluster_status")

    op.drop_table("node")
    op.drop_table("sys_config")
    with op.batch_alter_table("risk_rule", schema=None) as batch_op:
        batch_op.drop_index("ix_risk_rule_scope")

    op.drop_table("risk_rule")
    with op.batch_alter_table("cluster", schema=None) as batch_op:
        batch_op.drop_index("ix_cluster_env_status")

    op.drop_table("cluster")
    with op.batch_alter_table("audit_log", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_log_user")
        batch_op.drop_index("ix_audit_log_time")
        batch_op.drop_index("ix_audit_log_request")
        batch_op.drop_index("ix_audit_log_action")

    op.drop_table("audit_log")
    with op.batch_alter_table("alert_silence", schema=None) as batch_op:
        batch_op.drop_index("ix_alert_silence_scope_time")

    op.drop_table("alert_silence")
    op.drop_table("sys_user")
    with op.batch_alter_table("dingtalk_robot", schema=None) as batch_op:
        batch_op.drop_index("ix_dingtalk_robot_scope")

    op.drop_table("dingtalk_robot")
    with op.batch_alter_table("collect_policy", schema=None) as batch_op:
        batch_op.drop_index("ix_collect_policy_scope")

    op.drop_table("collect_policy")
