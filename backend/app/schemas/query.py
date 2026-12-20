from datetime import datetime
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class DashboardSummary(BaseModel):
    generated_at: datetime
    clusters_total: int
    nodes_total: int
    online_nodes: int
    offline_nodes: int
    unknown_nodes: int
    monitored_nodes: int
    cpu_cores_total: int
    mem_total_kb: int
    active_risk_events: int
    risk_nodes: int
    risks_by_severity: dict[str, int]
    alerts_pending: int
    alerts_last_24h: int
    collect_runs_last_24h: int
    collect_failed_last_24h: int
    last_collect_at: datetime | None


class CpuSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    cpu_cores: int | None
    user_pct: Decimal | None
    sys_pct: Decimal | None
    iowait_pct: Decimal | None
    idle_pct: Decimal | None
    steal_pct: Decimal | None
    load1: Decimal | None
    load5: Decimal | None
    load15: Decimal | None
    procs_running: int | None
    procs_blocked: int | None


class MemSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    mem_total_kb: int | None
    mem_available_kb: int | None
    used_pct: Decimal | None
    swap_used_pct: Decimal | None
    oom_kill_count: int | None
    dirty_kb: int | None


class FsSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    mount_point: str
    device: str | None
    fs_type: str | None
    total_kb: int | None
    used_kb: int | None
    avail_kb: int | None
    used_pct: Decimal | None
    inode_used_pct: Decimal | None
    is_readonly: bool | None


class DiskIoSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    device: str
    read_iops: Decimal | None
    write_iops: Decimal | None
    read_kbps: Decimal | None
    write_kbps: Decimal | None
    await_ms: Decimal | None
    util_pct: Decimal | None


class NicSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    iface: str
    link_state: str | None
    speed_mbps: int | None
    rx_kbps: Decimal | None
    tx_kbps: Decimal | None
    rx_errors: int | None
    tx_errors: int | None


class NodeMetricsSnapshot(BaseModel):
    cpu: CpuSnapshot | None
    memory: MemSnapshot | None
    filesystems: list[FsSnapshot]
    disk_io: list[DiskIoSnapshot]
    network: list[NicSnapshot]


class RaidVdRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    vd_id: int
    name: str | None
    raid_level: str | None
    capacity_gb: Decimal | None
    state: str | None
    stripe_size_kb: int | None
    read_policy: str | None
    write_policy: str | None
    cache_policy: str | None
    bg_progress_pct: Decimal | None
    consistency_check: str | None


class RaidPdRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    enclosure_id: int | None
    slot_id: int | None
    pd_id: int | None
    model: str | None
    serial: str | None
    firmware: str | None
    media_type: str | None
    capacity_gb: Decimal | None
    state: str | None
    smart_status: str | None
    predictive_failure: bool | None
    media_error_count: int | None
    other_error_count: int | None
    temperature_c: Decimal | None
    rebuild_pct: Decimal | None
    power_on_hours: int | None


class RaidControllerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tool: str
    controller_index: int
    model: str | None
    vendor: str | None
    serial: str | None
    firmware_version: str | None
    driver_version: str | None
    status: str | None
    temperature_c: Decimal | None
    cache_mode: str | None
    battery_state: str | None
    vd_count: int | None
    pd_count: int | None
    virtual_disks: list[RaidVdRead] = Field(default_factory=list)
    physical_disks: list[RaidPdRead] = Field(default_factory=list)


class RaidSnapshot(BaseModel):
    node_id: int
    collected_at: datetime | None
    controllers: list[RaidControllerRead]
    vd_total: int
    pd_total: int
    pd_failed: int
    pd_predictive_failure: int
    vd_degraded: int
    vd_offline: int
    health: str


class ServiceStatusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    service_name: str
    display_name: str | None
    active_state: str | None
    sub_state: str | None
    enabled_state: str | None
    main_pid: int | None
    restart_count: int | None
    memory_bytes: int | None
    cpu_pct: Decimal | None
    is_critical: bool
    status_text: str | None
    collected_at: datetime


class ServiceSummary(BaseModel):
    total: int
    running: int
    failed: int
    inactive: int
    critical_total: int
    critical_not_running: int
    attention: int = 0
    collected_at: datetime | None


class ServiceStatusList(BaseModel):
    node_id: int
    summary: ServiceSummary
    items: list[ServiceStatusRead]
    total: int
    page: int
    page_size: int


class KernelEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int
    collected_at: datetime
    event_time: datetime | None
    level: str | None
    facility: str | None
    category: str | None
    normalized_code: str | None
    raw_line: str
    occurrence_count: int
    first_seen_at: datetime | None
    last_seen_at: datetime | None
    severity: str | None
    risk_title: str | None = None
    risk_impact: str | None = None
    risk_advice: str | None = None


class KernelEventSummary(BaseModel):
    total: int
    by_severity: dict[str, int]
    by_category: dict[str, int]
    last_event_at: datetime | None


class KernelEventList(BaseModel):
    node_id: int
    summary: KernelEventSummary
    items: list[KernelEventRead]
    total: int
    page: int
    page_size: int
    window_minutes: int | None = None
    retention_minutes: int | None = None


class CustomOutputRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int
    collected_at: datetime
    item_key: str
    item_label: str
    command_text: str
    parser_key: str
    raw_text: str


class CustomOutputList(BaseModel):
    node_id: int
    collected_at: datetime | None
    items: list[CustomOutputRead]


class IpmiEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int
    collected_at: datetime
    record_id: str
    event_time_text: str
    event_time: datetime | None = None
    sensor: str
    event_type: str
    direction: str | None
    category: str | None
    severity: str | None
    raw_line: str


class IpmiEventSummary(BaseModel):
    total: int
    by_severity: dict[str, int]
    by_category: dict[str, int]
    collected_at: datetime | None


class IpmiEventList(BaseModel):
    node_id: int
    summary: IpmiEventSummary
    items: list[IpmiEventRead]
    window_minutes: int | None = None
    retention_minutes: int | None = None


class CollectRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_uuid: str
    node_id: int
    policy_id: int | None
    policy_version: int | None
    trigger_type: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    status: str
    items_total: int
    items_success: int
    items_failed: int
    error_code: str | None
    error_msg: str | None
    collector_version: str
    created_at: datetime


class CollectRunBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_uuid: str
    trigger_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    items_total: int
    items_success: int
    items_failed: int
    error_code: str | None


class CpuMetricPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    user_pct: Decimal | None
    sys_pct: Decimal | None
    iowait_pct: Decimal | None
    idle_pct: Decimal | None
    steal_pct: Decimal | None
    load1: Decimal | None
    load5: Decimal | None
    load15: Decimal | None
    procs_running: int | None
    procs_blocked: int | None


class MemMetricPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    mem_total_kb: int | None
    mem_available_kb: int | None
    used_pct: Decimal | None
    swap_used_pct: Decimal | None
    oom_kill_count: int | None
    dirty_kb: int | None


class DiskIoMetricPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    device: str
    read_iops: Decimal | None
    write_iops: Decimal | None
    read_kbps: Decimal | None
    write_kbps: Decimal | None
    await_ms: Decimal | None
    util_pct: Decimal | None


class NicMetricPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    iface: str
    link_state: str | None
    speed_mbps: int | None
    rx_kbps: Decimal | None
    tx_kbps: Decimal | None
    rx_errors: int | None
    tx_errors: int | None


class FsMetricPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    mount_point: str
    device: str | None
    fs_type: str | None
    total_kb: int | None
    used_kb: int | None
    avail_kb: int | None
    used_pct: Decimal | None
    inode_used_pct: Decimal | None
    is_readonly: bool | None


class NodeMetricsSeries(BaseModel):
    node_id: int
    start_time: datetime
    end_time: datetime
    cpu: list[CpuMetricPoint]
    memory: list[MemMetricPoint]
    filesystems: list[FsMetricPoint] = Field(default_factory=list)
    disk_io: list[DiskIoMetricPoint]
    network: list[NicMetricPoint]
    current: NodeMetricsSnapshot | None = None


class NodeRiskSummary(BaseModel):
    active_risk_events: int
    risks_by_severity: dict[str, int]
    last_risk_at: datetime | None


class NodeOverview(BaseModel):
    node_id: int
    cluster_id: int
    cluster_code: str
    cluster_name: str
    hostname: str
    ip: str
    ssh_user: str
    status: str
    monitor_enabled: bool
    node_role: str | None
    rack: str | None
    room: str | None
    tags: str | None
    last_collect_at: datetime | None
    last_collect_status: str | None
    last_collect_error: str | None
    latest_metrics: NodeMetricsSnapshot | None
    raid: RaidSnapshot
    services: ServiceSummary
    kernel_events: KernelEventSummary
    risks: NodeRiskSummary
    latest_run: CollectRunBrief | None


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
