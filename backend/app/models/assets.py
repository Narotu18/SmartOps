from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    ID_TYPE,
    Base,
    CreatedMixin,
    IdMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UTCDateTime,
)


class Cluster(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "cluster"
    __table_args__ = (
        UniqueConstraint("cluster_code", "deleted_flag"),
        UniqueConstraint("name", "deleted_flag"),
        Index("ix_cluster_env_status", "env", "status"),
        {"comment": "集群资产"},
    )
    cluster_code: Mapped[str] = mapped_column(String(32), comment="集群编码")
    name: Mapped[str] = mapped_column(String(64), comment="集群名称")
    env: Mapped[str] = mapped_column(
        String(16), default="prod", comment="环境prod/staging/test"
    )
    region: Mapped[str | None] = mapped_column(String(64), comment="地域或机房")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    description: Mapped[str | None] = mapped_column(String(255), comment="集群描述")
    status: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    created_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="创建用户"
    )


class CollectPolicy(IdMixin, TimestampMixin, Base):
    __tablename__ = "collect_policy"
    __table_args__ = (
        CheckConstraint(
            "interval_sec >= 60 AND interval_sec <= 3600", name="interval_range"
        ),
        CheckConstraint("timeout_sec > 0 AND retry_times >= 0", name="timeout_retry"),
        CheckConstraint(
            "raid_interval_sec >= 60 AND kernel_interval_sec >= 60",
            name="slow_interval",
        ),
        CheckConstraint(
            "scope_type IN ('global','region','cluster','node')", name="scope_type"
        ),
        CheckConstraint(
            "ipmi_retention_value >= 1 AND ipmi_retention_unit IN "
            "('minute','hour','day','week','month')",
            name="ipmi_retention",
        ),
        CheckConstraint(
            "kernel_retention_value >= 1 AND kernel_retention_unit IN "
            "('minute','hour','day','week','month')",
            name="kernel_retention",
        ),
        Index("ix_collect_policy_scope", "scope_type", "scope_id"),
        {"comment": "采集策略；scope_id为多态关联，由应用校验"},
    )
    name: Mapped[str] = mapped_column(String(64), comment="策略名称")
    scope_type: Mapped[str] = mapped_column(
        String(16), default="global", comment="global/region/cluster/node"
    )
    scope_id: Mapped[int | None] = mapped_column(
        ID_TYPE, comment="作用范围对象ID；全局、区域为空"
    )
    scope_region: Mapped[str | None] = mapped_column(
        String(64), comment="区域作用域的名称，对应集群 region 字段"
    )
    interval_sec: Mapped[int] = mapped_column(
        Integer, default=300, comment="基础采集周期秒"
    )
    raid_interval_sec: Mapped[int] = mapped_column(
        Integer, default=900, comment="RAID采集周期秒"
    )
    kernel_interval_sec: Mapped[int] = mapped_column(
        Integer, default=600, comment="内核日志周期秒"
    )
    ipmi_retention_value: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        comment="硬件事件保留数量；超窗事件不入库并清理",
    )
    ipmi_retention_unit: Mapped[str] = mapped_column(
        String(16),
        default="day",
        server_default=text("'day'"),
        comment="硬件事件保留单位 minute/hour/day/week/month",
    )
    kernel_retention_value: Mapped[int] = mapped_column(
        Integer,
        default=7,
        server_default=text("7"),
        comment="内核风险事件保留数量；超窗事件不入库并清理",
    )
    kernel_retention_unit: Mapped[str] = mapped_column(
        String(16),
        default="day",
        server_default=text("'day'"),
        comment="内核风险事件保留单位 minute/hour/day/week/month",
    )
    timeout_sec: Mapped[int] = mapped_column(
        Integer, default=20, comment="单命令超时秒"
    )
    retry_times: Mapped[int] = mapped_column(Integer, default=1, comment="失败重试次数")
    items_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, comment="采集项开关，不接受任意命令"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    version: Mapped[int] = mapped_column(Integer, default=1, comment="策略版本")
    alert_rules_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, comment="模板级事件告警规则"
    )
    command_overrides_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="模板级只读命令覆盖"
    )


class CollectCustomItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "collect_custom_item"
    __table_args__ = {
        "comment": "管理员自定义的只读采集项；key由custom:id生成，命令需通过只读校验"
    }
    name: Mapped[str] = mapped_column(String(64), comment="采集项名称")
    category: Mapped[str] = mapped_column(
        String(32), default="other", comment="采集项类别"
    )
    description: Mapped[str] = mapped_column(
        String(255), default="", comment="用途说明"
    )
    command_text: Mapped[str] = mapped_column(
        String(512), comment="管理员维护的只读命令，禁止写入与变更类操作"
    )
    parser_key: Mapped[str] = mapped_column(
        String(32), default="raw", comment="raw/dmesg/log_events/ipmi_sel"
    )
    default_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="新建模板时是否默认启用"
    )
    filters_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="结果过滤配置，如排除关键字；在平台侧处理，不参与远端命令"
    )


class CollectItemOverride(IdMixin, TimestampMixin, Base):
    __tablename__ = "collect_item_override"
    __table_args__ = {
        "comment": "内置采集项的管理员覆盖；仅允许只读命令与展示信息，不改变内置解析器"
    }
    key: Mapped[str] = mapped_column(
        String(64), unique=True, comment="内置采集项键"
    )
    label: Mapped[str] = mapped_column(String(64), comment="采集项名称")
    category: Mapped[str] = mapped_column(
        String(32), default="other", comment="采集项类别"
    )
    description: Mapped[str] = mapped_column(
        String(255), default="", comment="用途说明"
    )
    command_text: Mapped[str] = mapped_column(
        String(512), comment="覆盖后的只读命令，需通过只读白名单校验"
    )
    default_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="新建模板时是否默认启用"
    )
    hidden: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        comment="是否从采集项目录移除（隐藏）",
    )
    filters_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="结果过滤配置，如排除关键字；在平台侧处理，不参与远端命令"
    )


class Node(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "node"
    __table_args__ = (
        UniqueConstraint("cluster_id", "ip", "deleted_flag"),
        CheckConstraint("ssh_port BETWEEN 1 AND 65535", name="ssh_port"),
        CheckConstraint("ssh_user IN ('root','cloud')", name="ssh_user"),
        CheckConstraint(
            "collect_interval_sec BETWEEN 60 AND 3600", name="interval_range"
        ),
        Index("ix_node_cluster_status", "cluster_id", "status"),
        Index("ix_node_hostname", "hostname"),
        Index("ix_node_monitor_enabled", "monitor_enabled"),
        {"comment": "服务器资产；仅允许只读SSH采集"},
    )
    cluster_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("cluster.id"), comment="所属集群"
    )
    hostname: Mapped[str] = mapped_column(String(128), comment="主机名")
    ip: Mapped[str] = mapped_column(String(45), comment="IPv4或IPv6地址")
    ssh_port: Mapped[int] = mapped_column(Integer, default=22, comment="SSH端口")
    ssh_user: Mapped[str] = mapped_column(String(32), comment="SSH账号root/cloud")
    host_key_algorithm: Mapped[str | None] = mapped_column(
        String(64), comment="经带外核验的SSH主机公钥算法"
    )
    host_key_public: Mapped[str | None] = mapped_column(
        Text, comment="经带外核验的SSH主机公钥，不自动信任首次连接"
    )
    host_key_fingerprint: Mapped[str | None] = mapped_column(
        String(128), comment="SSH主机公钥SHA256指纹，与登录私钥指纹分离"
    )
    os_type: Mapped[str | None] = mapped_column(String(32), comment="操作系统类型")
    os_version: Mapped[str | None] = mapped_column(String(64), comment="操作系统版本")
    kernel_version: Mapped[str | None] = mapped_column(String(64), comment="内核版本")
    cpu_cores: Mapped[int | None] = mapped_column(Integer, comment="CPU核数")
    mem_total_kb: Mapped[int | None] = mapped_column(ID_TYPE, comment="内存总量KiB")
    node_role: Mapped[str | None] = mapped_column(String(32), comment="节点角色")
    rack: Mapped[str | None] = mapped_column(String(64), comment="机架")
    room: Mapped[str | None] = mapped_column(String(64), comment="机房")
    tags: Mapped[str | None] = mapped_column(String(255), comment="标签，逗号分隔")
    collect_policy_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("collect_policy.id"), comment="采集策略"
    )
    monitor_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否纳入采集"
    )
    collect_interval_sec: Mapped[int] = mapped_column(
        Integer, default=300, comment="未指定策略时的采集周期秒"
    )
    status: Mapped[str] = mapped_column(
        String(16),
        default="uncollected",
        comment="online/offline/fault/uncollected；由最近一次采集结果推断",
    )
    last_collect_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="最近采集时间UTC"
    )
    last_collect_status: Mapped[str | None] = mapped_column(
        String(16), comment="success/partial/failed"
    )
    last_collect_error: Mapped[str | None] = mapped_column(
        String(512), comment="最近采集失败原因，脱敏"
    )


class NodeCredential(IdMixin, TimestampMixin, Base):
    __tablename__ = "node_credential"
    __table_args__ = (
        UniqueConstraint("node_id"),
        CheckConstraint("auth_type IN ('password','key')", name="auth_type"),
        {"comment": "每节点一份当前加密凭据；历史轮换记录写审计，不保留旧密文"},
    )
    node_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("node.id"), comment="所属节点，唯一"
    )
    auth_type: Mapped[str] = mapped_column(String(16), comment="password/key")
    username: Mapped[str] = mapped_column(
        String(32), comment="登录账号，必须与node.ssh_user一致"
    )
    secret_cipher: Mapped[str] = mapped_column(
        Text, comment="AES-256-GCM密文及认证标签，Base64编码"
    )
    secret_iv: Mapped[str] = mapped_column(
        String(64), comment="每次加密随机生成的12字节nonce，Base64编码"
    )
    encryption_key_id: Mapped[str] = mapped_column(
        String(64), comment="外置加密密钥版本，密钥不入库"
    )
    key_fingerprint: Mapped[str | None] = mapped_column(
        String(128), comment="登录私钥对应的公钥指纹，非主机指纹"
    )
    passphrase_cipher: Mapped[str | None] = mapped_column(
        Text, comment="可选私钥口令密文及标签"
    )
    passphrase_iv: Mapped[str | None] = mapped_column(
        String(64), comment="私钥口令独立nonce"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    rotated_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="最近轮换时间UTC"
    )


class CollectRun(IdMixin, CreatedMixin, Base):
    __tablename__ = "collect_run"
    __table_args__ = (
        UniqueConstraint("run_uuid"),
        UniqueConstraint("node_id", "scheduled_slot"),
        Index("ix_collect_run_node_time", "node_id", "started_at"),
        Index("ix_collect_run_status_time", "status", "started_at"),
        CheckConstraint(
            "status IN ('queued','running','success','partial','failed')", name="status"
        ),
        {"comment": "采集批次和不可变执行配置快照"},
    )
    run_uuid: Mapped[str] = mapped_column(String(36), comment="唯一批次UUID")
    node_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("node.id"), comment="节点")
    policy_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("collect_policy.id"), comment="策略"
    )
    policy_version: Mapped[int | None] = mapped_column(
        Integer, comment="执行时策略版本"
    )
    policy_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="执行时策略快照，不含凭据"
    )
    scheduled_slot: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="调度时间槽UTC；手动触发为空，允许多次"
    )
    trigger_type: Mapped[str] = mapped_column(String(16), comment="schedule/manual")
    triggered_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="手动触发用户"
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), comment="开始时间UTC")
    finished_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="结束时间UTC"
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, comment="耗时毫秒")
    status: Mapped[str] = mapped_column(
        String(16), default="queued", comment="批次状态"
    )
    items_total: Mapped[int] = mapped_column(Integer, default=0, comment="总采集项数")
    items_success: Mapped[int] = mapped_column(Integer, default=0, comment="成功项数")
    items_failed: Mapped[int] = mapped_column(Integer, default=0, comment="失败项数")
    ssh_user: Mapped[str] = mapped_column(String(32), comment="执行账号快照")
    error_code: Mapped[str | None] = mapped_column(String(32), comment="错误码")
    error_msg: Mapped[str | None] = mapped_column(String(1024), comment="脱敏错误摘要")
    raw_log_path: Mapped[str | None] = mapped_column(
        String(255), comment="平台本地脱敏原始输出归档路径"
    )
    raw_log_sha256: Mapped[str | None] = mapped_column(String(64), comment="归档SHA256")
    collector_version: Mapped[str] = mapped_column(String(32), comment="采集器版本")
    command_registry_version: Mapped[str] = mapped_column(
        String(32), comment="只读命令白名单版本"
    )


class CollectRunItem(IdMixin, CreatedMixin, Base):
    __tablename__ = "collect_run_item"
    __table_args__ = (
        Index("ix_collect_run_item_run", "run_id"),
        Index("ix_collect_run_item_command", "command_key"),
        {"comment": "只读命令执行明细；禁止存储凭据或任意用户命令"},
    )
    run_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("collect_run.id"), comment="所属批次"
    )
    command_key: Mapped[str] = mapped_column(String(64), comment="白名单命令键")
    command_text: Mapped[str] = mapped_column(
        String(512), comment="经过参数校验的只读命令快照"
    )
    category: Mapped[str] = mapped_column(String(32), comment="采集项类别")
    exit_code: Mapped[int | None] = mapped_column(
        Integer, comment="退出码；未执行或超时可为空"
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, comment="耗时毫秒")
    stdout_sha256: Mapped[str | None] = mapped_column(
        String(64), comment="标准输出SHA256"
    )
    stdout_size: Mapped[int | None] = mapped_column(ID_TYPE, comment="标准输出字节数")
    stderr_excerpt: Mapped[str | None] = mapped_column(
        String(1000), comment="脱敏标准错误摘要"
    )
    parse_status: Mapped[str] = mapped_column(
        String(16), comment="success/failed/skipped/unsupported/permission_denied"
    )
    parse_error: Mapped[str | None] = mapped_column(String(512), comment="解析失败原因")
    parser_version: Mapped[str | None] = mapped_column(String(32), comment="解析器版本")
    output_truncated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("0"), comment="输出是否被截断"
    )
