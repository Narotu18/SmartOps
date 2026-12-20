from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.db.base import (
    ID_TYPE,
    MONTHLY_PARTITION_NOTE,
    Base,
    CreatedMixin,
    IdMixin,
    UTCDateTime,
)


class SampleMixin(IdMixin, CreatedMixin):
    __tablename__: str

    @declared_attr
    def node_id(cls) -> Mapped[int]:
        return mapped_column(ID_TYPE, ForeignKey("node.id"), comment="采集节点")

    @declared_attr
    def run_id(cls) -> Mapped[int]:
        return mapped_column(ID_TYPE, ForeignKey("collect_run.id"), comment="采集批次")

    collected_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), comment="样本采集时间UTC"
    )
    boot_id: Mapped[str | None] = mapped_column(
        String(36), comment="内核启动UUID；变化时累计计数不可跨启动差分"
    )

    @declared_attr.directive
    def __table_args__(cls) -> tuple:
        return (
            Index(f"ix_{cls.__tablename__}_node_time", "node_id", "collected_at"),
            Index(f"ix_{cls.__tablename__}_run", "run_id"),
            {"comment": MONTHLY_PARTITION_NOTE},
        )


class CpuMetric(SampleMixin, Base):
    __tablename__ = "cpu_metric"
    cpu_cores: Mapped[int | None] = mapped_column(Integer, comment="在线逻辑CPU核数")
    user_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="用户态占比%，差分计算"
    )
    sys_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="系统态占比%"
    )
    iowait_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="IO等待占比%"
    )
    steal_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="被宿主抢占占比%"
    )
    idle_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="空闲占比%")
    irq_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="硬中断占比%"
    )
    softirq_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="软中断占比%"
    )
    load1: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="1分钟负载")
    load5: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="5分钟负载")
    load15: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="15分钟负载")
    procs_running: Mapped[int | None] = mapped_column(Integer, comment="运行进程数")
    procs_blocked: Mapped[int | None] = mapped_column(Integer, comment="阻塞进程数")
    ctx_switches: Mapped[int | None] = mapped_column(
        BigInteger, comment="上下文切换累计数"
    )
    interrupts: Mapped[int | None] = mapped_column(BigInteger, comment="累计中断次数")
    user_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="proc/stat用户态累计USER_HZ，含guest"
    )
    nice_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="nice累计USER_HZ，含guest_nice"
    )
    system_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="系统态累计USER_HZ"
    )
    idle_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="空闲累计USER_HZ"
    )
    iowait_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="IO等待累计USER_HZ，可能回退需校验"
    )
    irq_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="硬中断累计USER_HZ"
    )
    softirq_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="软中断累计USER_HZ"
    )
    steal_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="抢占累计USER_HZ"
    )
    guest_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="客户态累计USER_HZ；总时间不可重复相加"
    )
    guest_nice_ticks: Mapped[int | None] = mapped_column(
        BigInteger, comment="客户nice累计USER_HZ；不可重复相加"
    )


class MemMetric(SampleMixin, Base):
    __tablename__ = "mem_metric"
    mem_total_kb: Mapped[int | None] = mapped_column(BigInteger, comment="总内存KiB")
    mem_free_kb: Mapped[int | None] = mapped_column(BigInteger, comment="空闲内存KiB")
    mem_available_kb: Mapped[int | None] = mapped_column(
        BigInteger, comment="可用内存KiB"
    )
    buffers_kb: Mapped[int | None] = mapped_column(BigInteger, comment="缓冲KiB")
    cached_kb: Mapped[int | None] = mapped_column(BigInteger, comment="缓存KiB")
    swap_total_kb: Mapped[int | None] = mapped_column(BigInteger, comment="Swap总量KiB")
    swap_free_kb: Mapped[int | None] = mapped_column(BigInteger, comment="Swap剩余KiB")
    used_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="基于MemAvailable的使用率%"
    )
    swap_used_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="Swap使用率%，未配置Swap为空"
    )
    oom_kill_count: Mapped[int | None] = mapped_column(
        BigInteger, comment="本次启动累计OOM kill；不支持时为空"
    )
    dirty_kb: Mapped[int | None] = mapped_column(BigInteger, comment="脏页KiB")
    writeback_kb: Mapped[int | None] = mapped_column(BigInteger, comment="回写KiB")


class FsMetric(SampleMixin, Base):
    __tablename__ = "fs_metric"
    __table_args__ = (
        Index("ix_fs_metric_node_mount_time", "node_id", "mount_point", "collected_at"),
        Index("ix_fs_metric_run", "run_id"),
        {"comment": MONTHLY_PARTITION_NOTE},
    )
    mount_point: Mapped[str] = mapped_column(String(255), comment="挂载点")
    device: Mapped[str | None] = mapped_column(String(128), comment="设备")
    fs_type: Mapped[str | None] = mapped_column(String(32), comment="文件系统类型")
    total_kb: Mapped[int | None] = mapped_column(BigInteger, comment="总容量KiB")
    used_kb: Mapped[int | None] = mapped_column(BigInteger, comment="已用容量KiB")
    avail_kb: Mapped[int | None] = mapped_column(BigInteger, comment="可用容量KiB")
    used_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), comment="容量使用率%，保留系统原始语义"
    )
    inode_total: Mapped[int | None] = mapped_column(BigInteger, comment="inode总数")
    inode_used: Mapped[int | None] = mapped_column(BigInteger, comment="已用inode数")
    inode_used_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="inode使用率%"
    )
    is_readonly: Mapped[bool | None] = mapped_column(
        Boolean, comment="文件系统是否以只读方式挂载"
    )
    mount_options: Mapped[str | None] = mapped_column(Text, comment="挂载参数")


class DiskIoMetric(SampleMixin, Base):
    __tablename__ = "disk_io_metric"
    __table_args__ = (
        Index(
            "ix_disk_io_metric_node_device_time", "node_id", "device", "collected_at"
        ),
        Index("ix_disk_io_metric_run", "run_id"),
        {"comment": MONTHLY_PARTITION_NOTE},
    )
    device: Mapped[str] = mapped_column(String(64), comment="块设备名")
    reads_completed: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计读完成次数"
    )
    writes_completed: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计写完成次数"
    )
    read_sectors: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计读扇区，proc/diskstats固定512字节单位"
    )
    write_sectors: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计写扇区，固定512字节单位"
    )
    read_time_ms: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计读耗时毫秒，用于计算await"
    )
    write_time_ms: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计写耗时毫秒"
    )
    io_in_progress: Mapped[int | None] = mapped_column(
        Integer, comment="正在进行的IO数"
    )
    io_time_ms: Mapped[int | None] = mapped_column(BigInteger, comment="累计IO活动毫秒")
    weighted_io_time_ms: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计加权IO毫秒"
    )
    sample_interval_ms: Mapped[int | None] = mapped_column(
        BigInteger, comment="同启动有效差分区间毫秒，首样本为空"
    )
    read_iops: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="每秒读IO数"
    )
    write_iops: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="每秒写IO数"
    )
    read_kbps: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="读吞吐KiB/s"
    )
    write_kbps: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="写吞吐KiB/s"
    )
    await_ms: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="平均读写耗时毫秒；无有效差分为空"
    )
    util_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), comment="IO活动时间占比%，不是多队列设备饱和度"
    )


class NicMetric(SampleMixin, Base):
    __tablename__ = "nic_metric"
    __table_args__ = (
        Index("ix_nic_metric_node_iface_time", "node_id", "iface", "collected_at"),
        Index("ix_nic_metric_run", "run_id"),
        {"comment": MONTHLY_PARTITION_NOTE},
    )
    iface: Mapped[str] = mapped_column(String(64), comment="网卡名")
    mac: Mapped[str | None] = mapped_column(String(32), comment="MAC地址")
    speed_mbps: Mapped[int | None] = mapped_column(Integer, comment="协商速率Mbit/s")
    duplex: Mapped[str | None] = mapped_column(String(16), comment="双工状态")
    link_state: Mapped[str | None] = mapped_column(
        String(16), comment="up/down/unknown"
    )
    rx_bytes: Mapped[int | None] = mapped_column(BigInteger, comment="累计接收字节")
    tx_bytes: Mapped[int | None] = mapped_column(BigInteger, comment="累计发送字节")
    rx_packets: Mapped[int | None] = mapped_column(BigInteger, comment="累计收包")
    tx_packets: Mapped[int | None] = mapped_column(BigInteger, comment="累计发包")
    rx_errors: Mapped[int | None] = mapped_column(BigInteger, comment="累计接收错误数")
    tx_errors: Mapped[int | None] = mapped_column(BigInteger, comment="累计发送错误数")
    rx_dropped: Mapped[int | None] = mapped_column(BigInteger, comment="累计接收丢包数")
    tx_dropped: Mapped[int | None] = mapped_column(BigInteger, comment="累计发送丢包数")
    sample_interval_ms: Mapped[int | None] = mapped_column(
        BigInteger, comment="有效差分间隔毫秒"
    )
    rx_kbps: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="接收速率KiB/s，首样本或计数回退为空"
    )
    tx_kbps: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="发送速率KiB/s"
    )


class KernelEvent(SampleMixin, Base):
    __tablename__ = "kernel_event"
    __table_args__ = (
        Index("ix_kernel_event_node_time", "node_id", "event_time"),
        Index("ix_kernel_event_fingerprint", "node_id", "fingerprint"),
        Index("ix_kernel_event_category_severity", "category", "severity"),
        Index("ix_kernel_event_run", "run_id"),
        {
            "comment": MONTHLY_PARTITION_NOTE
            + " 每采集窗口事件快照；fingerprint仅分组，不唯一，避免丢失重复事件。"
        },
    )
    event_time: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="日志实际时间UTC；无法可靠换算为空"
    )
    monotonic_us: Mapped[int | None] = mapped_column(
        BigInteger, comment="从启动开始的日志时间微秒"
    )
    source_cursor: Mapped[str | None] = mapped_column(
        String(512), comment="journal游标或日志源定位信息"
    )
    level: Mapped[str | None] = mapped_column(String(16), comment="内核日志等级")
    facility: Mapped[str | None] = mapped_column(String(32), comment="日志来源")
    category: Mapped[str | None] = mapped_column(
        String(32), comment="MCE/EDAC/EXT4/SCSI/RAID/OOM/IO_ERROR/NIC"
    )
    normalized_code: Mapped[str | None] = mapped_column(
        String(64), comment="归一化错误码"
    )
    raw_line: Mapped[str] = mapped_column(Text, comment="脱敏原始日志行")
    source_item_key: Mapped[str | None] = mapped_column(
        String(64), comment="来源采集项键，如dmesg/journal_err/custom:1"
    )
    fingerprint: Mapped[str] = mapped_column(String(64), comment="归一化内容SHA256")
    occurrence_count: Mapped[int] = mapped_column(
        Integer, default=1, comment="本窗口去重后的出现次数"
    )
    first_seen_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="窗口内首次出现UTC"
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="窗口内最后出现UTC"
    )
    severity: Mapped[str | None] = mapped_column(
        String(8), comment="归一化严重等级P0至P3"
    )


class IpmiEvent(SampleMixin, Base):
    __tablename__ = "ipmi_event"
    __table_args__ = (
        Index("ix_ipmi_event_node_time", "node_id", "collected_at"),
        Index("ix_ipmi_event_node_record", "node_id", "record_id"),
        Index("ix_ipmi_event_run", "run_id"),
        {"comment": MONTHLY_PARTITION_NOTE},
    )
    record_id: Mapped[str] = mapped_column(String(32), comment="SEL记录编号")
    event_time_text: Mapped[str] = mapped_column(String(64), comment="BMC日志时间文本")
    event_time: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="BMC事件时间UTC；按平台UTC+8解释无时区文本"
    )
    sensor: Mapped[str] = mapped_column(String(128), comment="传感器名称")
    event_type: Mapped[str] = mapped_column(String(128), comment="事件描述")
    direction: Mapped[str | None] = mapped_column(String(32), comment="事件方向")
    category: Mapped[str | None] = mapped_column(
        String(32), comment="memory/power/thermal/cpu/storage/network/other"
    )
    severity: Mapped[str | None] = mapped_column(String(8), comment="归一化等级P0至P3")
    raw_line: Mapped[str] = mapped_column(Text, comment="原始SEL记录行")
    source_item_key: Mapped[str | None] = mapped_column(
        String(64), comment="来源采集项键，如ipmi_sel/custom:1"
    )
    fingerprint: Mapped[str] = mapped_column(String(64), comment="归一化内容SHA256")


class CustomCollectOutput(SampleMixin, Base):
    __tablename__ = "custom_collect_output"
    item_key: Mapped[str] = mapped_column(String(64), comment="采集项键")
    item_label: Mapped[str] = mapped_column(String(128), comment="采集项名称快照")
    command_text: Mapped[str] = mapped_column(String(512), comment="执行命令快照")
    parser_key: Mapped[str] = mapped_column(String(32), comment="解析方式")
    raw_text: Mapped[str] = mapped_column(Text, comment="命令输出原文快照")


class RaidController(SampleMixin, Base):
    __tablename__ = "raid_controller"
    tool: Mapped[str] = mapped_column(String(16), comment="采集工具mvcli/storcli")
    controller_index: Mapped[int] = mapped_column(Integer, comment="本机控制器编号")
    model: Mapped[str | None] = mapped_column(String(64), comment="控制器型号")
    vendor: Mapped[str | None] = mapped_column(String(64), comment="厂商")
    serial: Mapped[str | None] = mapped_column(
        String(128), comment="控制器序列号，跨批次稳定标识"
    )
    firmware_version: Mapped[str | None] = mapped_column(String(64), comment="固件版本")
    driver_version: Mapped[str | None] = mapped_column(String(64), comment="驱动版本")
    status: Mapped[str | None] = mapped_column(
        String(64), comment="控制器原始状态，保留厂商差异"
    )
    temperature_c: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="摄氏温度"
    )
    cache_mode: Mapped[str | None] = mapped_column(String(64), comment="缓存模式")
    battery_state: Mapped[str | None] = mapped_column(
        String(64), comment="BBU或电容状态"
    )
    vd_count: Mapped[int | None] = mapped_column(Integer, comment="虚拟盘数量")
    pd_count: Mapped[int | None] = mapped_column(Integer, comment="物理盘数量")
    run_item_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("collect_run_item.id"), comment="只读命令证据明细"
    )


class RaidVd(SampleMixin, Base):
    __tablename__ = "raid_vd"
    controller_id: Mapped[int] = mapped_column(
        ID_TYPE,
        ForeignKey("raid_controller.id"),
        index=True,
        comment="同一批次控制器快照ID",
    )
    vd_id: Mapped[int] = mapped_column(Integer, comment="厂商虚拟盘号")
    name: Mapped[str | None] = mapped_column(String(64), comment="虚拟盘名称")
    raid_level: Mapped[str | None] = mapped_column(String(16), comment="RAID级别")
    capacity_gb: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="容量GiB，统一换算"
    )
    state: Mapped[str | None] = mapped_column(
        String(64), comment="厂商原始状态Optimal/Degraded/Offline等"
    )
    stripe_size_kb: Mapped[int | None] = mapped_column(Integer, comment="条带大小KiB")
    read_policy: Mapped[str | None] = mapped_column(
        String(64), comment="只读查询所得读策略"
    )
    write_policy: Mapped[str | None] = mapped_column(
        String(64), comment="只读查询所得写策略"
    )
    cache_policy: Mapped[str | None] = mapped_column(
        String(64), comment="只读查询所得缓存策略"
    )
    bg_progress_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="已有后台任务进度%，不主动启动任务"
    )
    consistency_check: Mapped[str | None] = mapped_column(
        String(64), comment="已有一致性检查状态"
    )


class RaidPd(SampleMixin, Base):
    __tablename__ = "raid_pd"
    controller_id: Mapped[int] = mapped_column(
        ID_TYPE,
        ForeignKey("raid_controller.id"),
        index=True,
        comment="同批次控制器快照ID",
    )
    enclosure_id: Mapped[int | None] = mapped_column(Integer, comment="机框编号")
    slot_id: Mapped[int | None] = mapped_column(Integer, comment="槽位编号")
    pd_id: Mapped[int | None] = mapped_column(Integer, comment="厂商物理盘编号")
    model: Mapped[str | None] = mapped_column(String(128), comment="硬盘型号")
    serial: Mapped[str | None] = mapped_column(
        String(128), comment="硬盘序列号，用于跨批次及更换识别"
    )
    firmware: Mapped[str | None] = mapped_column(String(64), comment="固件版本")
    media_type: Mapped[str | None] = mapped_column(
        String(16), comment="HDD/SSD/unknown"
    )
    capacity_gb: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), comment="容量GiB"
    )
    state: Mapped[str | None] = mapped_column(
        String(64), comment="厂商原始状态Online/Failed/Unconfigured Good等"
    )
    smart_status: Mapped[str | None] = mapped_column(
        String(32), comment="SMART状态；工具不支持时为空，不推断健康"
    )
    predictive_failure: Mapped[bool | None] = mapped_column(
        Boolean, comment="厂商预测故障标记，不支持时为空"
    )
    media_error_count: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计介质错误"
    )
    other_error_count: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计其他错误"
    )
    temperature_c: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="温度摄氏度"
    )
    rebuild_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="已有重建进度%，平台不得启动重建"
    )
    power_on_hours: Mapped[int | None] = mapped_column(
        BigInteger, comment="累计通电小时"
    )


class ServiceStatus(SampleMixin, Base):
    __tablename__ = "service_status"
    __table_args__ = (
        Index(
            "ix_service_status_node_service_time",
            "node_id",
            "service_name",
            "collected_at",
        ),
        Index("ix_service_status_run", "run_id"),
        {
            "comment": MONTHLY_PARTITION_NOTE
            + " 仅保存systemctl查询状态，不含服务控制能力。"
        },
    )
    service_name: Mapped[str] = mapped_column(String(128), comment="systemd unit名称")
    display_name: Mapped[str | None] = mapped_column(String(255), comment="服务描述")
    active_state: Mapped[str | None] = mapped_column(String(32), comment="ActiveState")
    sub_state: Mapped[str | None] = mapped_column(String(32), comment="SubState")
    enabled_state: Mapped[str | None] = mapped_column(
        String(32), comment="UnitFileState"
    )
    main_pid: Mapped[int | None] = mapped_column(Integer, comment="主进程PID")
    restart_count: Mapped[int | None] = mapped_column(
        BigInteger, comment="systemd NRestarts；计数可因unit重载重置"
    )
    memory_bytes: Mapped[int | None] = mapped_column(
        BigInteger, comment="MemoryCurrent字节；不可用为空"
    )
    cpu_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), comment="CPU差分占单核%，可超过100%"
    )
    cpu_usage_nsec: Mapped[int | None] = mapped_column(
        BigInteger, comment="CPUUsageNSec累计纳秒"
    )
    exec_start: Mapped[str | None] = mapped_column(
        String(255),
        comment="原设计字段；存ExecMainStartTimestamp原始时间文本，非启动命令",
    )
    is_critical: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="采集时是否关键业务服务"
    )
    status_text: Mapped[str | None] = mapped_column(String(255), comment="服务状态摘要")


class MetricHourlyAgg(IdMixin, CreatedMixin, Base):
    __tablename__ = "metric_hourly_agg"
    __table_args__ = (
        UniqueConstraint("node_id", "metric_code", "dimension", "bucket_start"),
        {
            "comment": "指标小时聚合；MySQL按bucket_start月分区规划，初始不启用；启用前移除外键并使所有唯一键包含bucket_start；SQLite不分区"
        },
    )
    node_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("node.id"), comment="节点")
    metric_code: Mapped[str] = mapped_column(String(64), comment="指标编码")
    dimension: Mapped[str] = mapped_column(
        String(128),
        default="",
        server_default=text("''"),
        comment="挂载点/设备/网卡；无维度使用空字符串以保证唯一性",
    )
    bucket_start: Mapped[datetime] = mapped_column(
        UTCDateTime(), comment="UTC小时桶起点"
    )
    avg_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="平均值，单位由metric_code定义"
    )
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="最大值")
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="最小值")
    p95_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="样本95分位，非分位数平均"
    )
    sample_count: Mapped[int] = mapped_column(Integer, comment="有效样本数量")
