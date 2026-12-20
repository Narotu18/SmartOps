import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.crud import risk as crud
from app.core.timeutil import parse_event_time_text
from app.db.base import utc_now
from app.models.assets import (
    CollectCustomItem,
    CollectRun,
    CollectRunItem,
    Node,
)
from app.models.metrics import (
    CpuMetric,
    CustomCollectOutput,
    DiskIoMetric,
    FsMetric,
    IpmiEvent,
    KernelEvent,
    MemMetric,
    MetricHourlyAgg,
    NicMetric,
    RaidController,
    RaidPd,
    RaidVd,
    ServiceStatus,
)
from app.models.risk import AlertRecord, RiskEvent, RiskRule
from app.schemas.risk import (
    AlertDetail,
    AlertRead,
    AlertRetryResult,
    MetricInfo,
    RiskEventSummary,
    RiskRuleUpsert,
    RiskRuleValidateRequest,
    RiskRuleValidation,
)
from app.services import notify

SEVERITY_BASE_SCORE = {"P0": 90.0, "P1": 75.0, "P2": 55.0, "P3": 35.0}
NUMERIC_OPERATORS = {
    "gt",
    "gte",
    "lt",
    "lte",
    "eq",
    "ne",
    "in",
    "not_in",
    "rate_gt",
    "zscore_gt",
}
STATE_OPERATORS = {"eq", "ne", "in", "not_in", "contains", "predict_full"}


class RiskError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class MetricSpec:
    code: str
    model: Any
    value_attr: str
    kind: str
    unit: str | None
    aggregation: str
    dimension_attr: str | None = None
    dimension_label: str | None = None


@dataclass
class RuleEvaluation:
    triggered: bool
    dimension: str
    current_value: Decimal | None = None
    baseline_value: Decimal | None = None
    deviation_ratio: Decimal | None = None
    risk_score: Decimal | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    severity: str | None = None


@dataclass
class EvaluationResult:
    evaluated_rules: int = 0
    triggered_rules: int = 0
    created_events: int = 0
    updated_events: int = 0
    recovered_events: int = 0
    alerts: int = 0


METRIC_SPECS: dict[str, MetricSpec] = {
    "cpu_user_pct": MetricSpec(
        "cpu_user_pct", CpuMetric, "user_pct", "numeric", "%", "max"
    ),
    "cpu_sys_pct": MetricSpec(
        "cpu_sys_pct", CpuMetric, "sys_pct", "numeric", "%", "max"
    ),
    "cpu_iowait_pct": MetricSpec(
        "cpu_iowait_pct", CpuMetric, "iowait_pct", "numeric", "%", "max"
    ),
    "cpu_steal_pct": MetricSpec(
        "cpu_steal_pct", CpuMetric, "steal_pct", "numeric", "%", "max"
    ),
    "cpu_idle_pct": MetricSpec(
        "cpu_idle_pct", CpuMetric, "idle_pct", "numeric", "%", "min"
    ),
    "load1": MetricSpec("load1", CpuMetric, "load1", "numeric", None, "max"),
    "load5": MetricSpec("load5", CpuMetric, "load5", "numeric", None, "max"),
    "load15": MetricSpec("load15", CpuMetric, "load15", "numeric", None, "max"),
    "cpu_procs_blocked": MetricSpec(
        "cpu_procs_blocked", CpuMetric, "procs_blocked", "numeric", "count", "max"
    ),
    "mem_used_pct": MetricSpec(
        "mem_used_pct", MemMetric, "used_pct", "numeric", "%", "max"
    ),
    "mem_swap_used_pct": MetricSpec(
        "mem_swap_used_pct", MemMetric, "swap_used_pct", "numeric", "%", "max"
    ),
    "mem_oom_kill_count": MetricSpec(
        "mem_oom_kill_count", MemMetric, "oom_kill_count", "numeric", "count", "max"
    ),
    "fs_used_pct": MetricSpec(
        "fs_used_pct",
        FsMetric,
        "used_pct",
        "numeric",
        "%",
        "max",
        "mount_point",
        "挂载点",
    ),
    "fs_inode_used_pct": MetricSpec(
        "fs_inode_used_pct",
        FsMetric,
        "inode_used_pct",
        "numeric",
        "%",
        "max",
        "mount_point",
        "挂载点",
    ),
    "fs_readonly": MetricSpec(
        "fs_readonly",
        FsMetric,
        "is_readonly",
        "boolean",
        None,
        "max",
        "mount_point",
        "挂载点",
    ),
    "disk_await_ms": MetricSpec(
        "disk_await_ms",
        DiskIoMetric,
        "await_ms",
        "numeric",
        "ms",
        "max",
        "device",
        "块设备",
    ),
    "disk_util_pct": MetricSpec(
        "disk_util_pct",
        DiskIoMetric,
        "util_pct",
        "numeric",
        "%",
        "max",
        "device",
        "块设备",
    ),
    "disk_read_kbps": MetricSpec(
        "disk_read_kbps",
        DiskIoMetric,
        "read_kbps",
        "numeric",
        "KiB/s",
        "max",
        "device",
        "块设备",
    ),
    "disk_write_kbps": MetricSpec(
        "disk_write_kbps",
        DiskIoMetric,
        "write_kbps",
        "numeric",
        "KiB/s",
        "max",
        "device",
        "块设备",
    ),
    "nic_link_state": MetricSpec(
        "nic_link_state", NicMetric, "link_state", "state", None, "max", "iface", "网卡"
    ),
    "nic_rx_errors": MetricSpec(
        "nic_rx_errors",
        NicMetric,
        "rx_errors",
        "numeric",
        "count",
        "max",
        "iface",
        "网卡",
    ),
    "nic_tx_errors": MetricSpec(
        "nic_tx_errors",
        NicMetric,
        "tx_errors",
        "numeric",
        "count",
        "max",
        "iface",
        "网卡",
    ),
    "nic_rx_dropped": MetricSpec(
        "nic_rx_dropped",
        NicMetric,
        "rx_dropped",
        "numeric",
        "count",
        "max",
        "iface",
        "网卡",
    ),
    "nic_tx_dropped": MetricSpec(
        "nic_tx_dropped",
        NicMetric,
        "tx_dropped",
        "numeric",
        "count",
        "max",
        "iface",
        "网卡",
    ),
    "nic_rx_kbps": MetricSpec(
        "nic_rx_kbps", NicMetric, "rx_kbps", "numeric", "KiB/s", "max", "iface", "网卡"
    ),
    "nic_tx_kbps": MetricSpec(
        "nic_tx_kbps", NicMetric, "tx_kbps", "numeric", "KiB/s", "max", "iface", "网卡"
    ),
    "raid_ctrl_status": MetricSpec(
        "raid_ctrl_status",
        RaidController,
        "status",
        "state",
        None,
        "max",
        "controller_index",
        "控制器",
    ),
    "raid_ctrl_temperature_c": MetricSpec(
        "raid_ctrl_temperature_c",
        RaidController,
        "temperature_c",
        "numeric",
        "C",
        "max",
        "controller_index",
        "控制器",
    ),
    "raid_vd_state": MetricSpec(
        "raid_vd_state", RaidVd, "state", "state", None, "max", "vd_id", "虚拟盘"
    ),
    "raid_vd_bg_progress_pct": MetricSpec(
        "raid_vd_bg_progress_pct",
        RaidVd,
        "bg_progress_pct",
        "numeric",
        "%",
        "max",
        "vd_id",
        "虚拟盘",
    ),
    "raid_pd_state": MetricSpec(
        "raid_pd_state", RaidPd, "state", "state", None, "max", "slot_id", "槽位"
    ),
    "raid_pd_smart_status": MetricSpec(
        "raid_pd_smart_status",
        RaidPd,
        "smart_status",
        "state",
        None,
        "max",
        "slot_id",
        "槽位",
    ),
    "raid_pd_predictive_failure": MetricSpec(
        "raid_pd_predictive_failure",
        RaidPd,
        "predictive_failure",
        "boolean",
        None,
        "max",
        "slot_id",
        "槽位",
    ),
    "raid_pd_media_error_count": MetricSpec(
        "raid_pd_media_error_count",
        RaidPd,
        "media_error_count",
        "numeric",
        "count",
        "max",
        "slot_id",
        "槽位",
    ),
    "raid_pd_temperature_c": MetricSpec(
        "raid_pd_temperature_c",
        RaidPd,
        "temperature_c",
        "numeric",
        "C",
        "max",
        "slot_id",
        "槽位",
    ),
    "raid_pd_rebuild_pct": MetricSpec(
        "raid_pd_rebuild_pct",
        RaidPd,
        "rebuild_pct",
        "numeric",
        "%",
        "max",
        "slot_id",
        "槽位",
    ),
    "service_active_state": MetricSpec(
        "service_active_state",
        ServiceStatus,
        "active_state",
        "state",
        None,
        "max",
        "service_name",
        "服务",
    ),
    "service_restart_count": MetricSpec(
        "service_restart_count",
        ServiceStatus,
        "restart_count",
        "numeric",
        "count",
        "max",
        "service_name",
        "服务",
    ),
    "kernel_event_count": MetricSpec(
        "kernel_event_count",
        KernelEvent,
        "occurrence_count",
        "numeric",
        "条",
        "sum",
        "category",
        "错误分类",
    ),
    "new_error_event_count": MetricSpec(
        "new_error_event_count",
        KernelEvent,
        "occurrence_count",
        "numeric",
        "条",
        "sum",
        "category",
        "错误分类",
    ),
    "ipmi_event_count": MetricSpec(
        "ipmi_event_count",
        IpmiEvent,
        "id",
        "numeric",
        "条",
        "sum",
        "category",
        "硬件分类",
    ),
    "smart_health_issue_count": MetricSpec(
        "smart_health_issue_count",
        CustomCollectOutput,
        "id",
        "numeric",
        "个",
        "max",
        "item_key",
        "磁盘设备",
    ),
    "memory_edac_ce_count": MetricSpec(
        "memory_edac_ce_count",
        CustomCollectOutput,
        "id",
        "numeric",
        "个",
        "max",
        "item_key",
        "内存控制器",
    ),
    "memory_edac_ue_count": MetricSpec(
        "memory_edac_ue_count",
        CustomCollectOutput,
        "id",
        "numeric",
        "个",
        "max",
        "item_key",
        "内存控制器",
    ),
}

SPECIAL_METRICS = {
    "new_error_event_count",
    "ipmi_event_count",
    "smart_health_issue_count",
    "memory_edac_ce_count",
    "memory_edac_ue_count",
}
EVENT_METRICS = {
    "kernel_event_count",
    "new_error_event_count",
    "ipmi_event_count",
}
LEVELS_ALLOWED_METRICS = {
    code for code, spec in METRIC_SPECS.items() if spec.kind == "numeric"
}
SEVERITY_RANK = {"P3": 1, "P2": 2, "P1": 3, "P0": 4}

SOURCE_SELECTION_RULES: dict[str, tuple[set[str], set[str]]] = {
    "new_error_event_count": ({"dmesg", "journal_err"}, {"dmesg", "log_events"}),
    "kernel_event_count": ({"dmesg", "journal_err"}, {"dmesg", "log_events"}),
    "ipmi_event_count": ({"ipmi_sel"}, {"ipmi_sel"}),
    "smart_health_issue_count": ({"smart_health"}, set()),
    "memory_edac_ce_count": ({"memory_edac"}, set()),
    "memory_edac_ue_count": ({"memory_edac"}, set()),
}
METRIC_ITEM_KEYS: dict[str, list[str]] = {
    "kernel_event_count": ["dmesg", "journal_err"],
    "raid_ctrl_status": ["storcli", "perccli64", "mvcli"],
    "raid_ctrl_temperature_c": ["storcli", "perccli64", "mvcli"],
    "raid_vd_state": ["storcli", "perccli64", "mvcli"],
    "raid_vd_bg_progress_pct": ["storcli", "perccli64", "mvcli"],
    "raid_pd_state": ["storcli", "perccli64", "mvcli"],
    "raid_pd_smart_status": ["storcli", "perccli64", "mvcli"],
    "raid_pd_predictive_failure": ["storcli", "perccli64", "mvcli"],
    "raid_pd_media_error_count": ["storcli", "perccli64", "mvcli"],
    "raid_pd_temperature_c": ["storcli", "perccli64", "mvcli"],
    "raid_pd_rebuild_pct": ["storcli", "perccli64", "mvcli"],
    "new_error_event_count": ["dmesg", "journal_err"],
    "ipmi_event_count": ["ipmi_sel"],
    "smart_health_issue_count": ["smart_health"],
    "memory_edac_ce_count": ["memory_edac"],
    "memory_edac_ue_count": ["memory_edac"],
}


METRIC_ITEM_INFO: dict[str, tuple[str, str, str]] = {
    "cpu_user_pct": ("proc_stat", "CPU 使用率与负载", "CPU 使用率超过设定阈值时告警"),
    "cpu_sys_pct": ("proc_stat", "CPU 使用率与负载", "CPU 系统态使用率过高"),
    "cpu_iowait_pct": ("proc_stat", "CPU 使用率与负载", "CPU 等待磁盘输入输出占比过高"),
    "cpu_steal_pct": ("proc_stat", "CPU 使用率与负载", "CPU 被其他系统抢占占比过高"),
    "cpu_idle_pct": ("proc_stat", "CPU 使用率与负载", "CPU 空闲率过低"),
    "load1": ("proc_stat", "CPU 使用率与负载", "1 分钟系统负载"),
    "load5": ("proc_stat", "CPU 使用率与负载", "5 分钟系统负载"),
    "load15": ("proc_stat", "CPU 使用率与负载", "15 分钟系统负载"),
    "cpu_procs_blocked": ("proc_stat", "CPU 使用率与负载", "阻塞进程数"),
    "mem_used_pct": ("free -m", "内存使用情况", "内存使用率过高"),
    "mem_swap_used_pct": ("free -m", "内存使用情况", "交换分区使用率过高"),
    "mem_oom_kill_count": ("free -m", "内存使用情况", "内存不足杀死进程次数增加"),
    "fs_used_pct": ("df -h", "文件系统容量", "磁盘空间使用率过高"),
    "fs_inode_used_pct": ("df -h", "文件系统容量", "索引节点使用率过高"),
    "fs_readonly": ("df -h", "文件系统容量", "文件系统变为只读"),
    "disk_await_ms": ("iostat", "磁盘 IO", "磁盘平均等待时间过长"),
    "disk_util_pct": ("iostat", "磁盘 IO", "磁盘 IO 繁忙度（%util，设备处理 IO 时间占比）过高"),
    "disk_read_kbps": ("iostat", "磁盘 IO", "磁盘读取速率"),
    "disk_write_kbps": ("iostat", "磁盘 IO", "磁盘写入速率"),
    "nic_link_state": ("nic_auto", "网卡自动发现与流量", "网卡链路状态异常"),
    "nic_rx_errors": ("nic_auto", "网卡自动发现与流量", "网卡接收错误数"),
    "nic_tx_errors": ("nic_auto", "网卡自动发现与流量", "网卡发送错误数"),
    "nic_rx_dropped": ("nic_auto", "网卡自动发现与流量", "网卡接收丢包数"),
    "nic_tx_dropped": ("nic_auto", "网卡自动发现与流量", "网卡发送丢包数"),
    "nic_rx_kbps": ("nic_auto", "网卡自动发现与流量", "网卡接收速率"),
    "nic_tx_kbps": ("nic_auto", "网卡自动发现与流量", "网卡发送速率"),
    "raid_ctrl_status": ("storcli", "阵列卡与磁盘", "阵列卡状态异常"),
    "raid_ctrl_temperature_c": ("storcli", "阵列卡与磁盘", "阵列卡温度过高"),
    "raid_vd_state": ("storcli", "阵列卡与磁盘", "虚拟磁盘状态异常"),
    "raid_vd_bg_progress_pct": ("storcli", "阵列卡与磁盘", "后台任务进度"),
    "raid_pd_state": ("storcli", "阵列卡与磁盘", "物理磁盘状态异常"),
    "raid_pd_smart_status": ("storcli", "阵列卡与磁盘", "物理磁盘自检健康状态"),
    "raid_pd_predictive_failure": ("storcli", "阵列卡与磁盘", "物理磁盘预测性故障"),
    "raid_pd_media_error_count": ("storcli", "阵列卡与磁盘", "物理磁盘介质错误数"),
    "raid_pd_temperature_c": ("storcli", "阵列卡与磁盘", "物理磁盘温度"),
    "raid_pd_rebuild_pct": ("storcli", "阵列卡与磁盘", "物理磁盘重建进度"),
    "service_active_state": ("systemctl", "服务运行状态", "服务运行状态异常"),
    "service_restart_count": ("systemctl", "服务运行状态", "服务重启次数增加"),
    "kernel_event_count": (
        "dmesg",
        "内核错误日志 / 系统错误日志",
        "由采集项“内核错误日志”和“系统错误日志”解析而来；本次采集到的错误事件次数",
    ),
    "new_error_event_count": (
        "dmesg",
        "内核错误日志 / 系统错误日志",
        "由采集项“内核错误日志”和“系统错误日志”解析而来；只有模板启用对应采集项才会产生数据。新增条数默认只匹配上次采集未出现过的新报错",
    ),
    "ipmi_event_count": (
        "ipmi_sel",
        "硬件告警日志（带外管理）",
        "由采集项“硬件告警日志（带外管理）”解析而来；新增条数默认只匹配上次采集未出现过的新事件",
    ),
    "smart_health_issue_count": (
        "smart_health",
        "磁盘健康检查",
        "磁盘健康自检异常数量，0 表示全部健康",
    ),
    "memory_edac_ce_count": (
        "memory_edac",
        "内存健康检查",
        "内存可纠正错误累计数",
    ),
    "memory_edac_ue_count": (
        "memory_edac",
        "内存健康检查",
        "内存不可纠正错误累计数",
    ),
}


METRIC_LABELS: dict[str, str] = {
    "cpu_user_pct": "CPU 用户态使用率",
    "cpu_sys_pct": "CPU 系统态使用率",
    "cpu_iowait_pct": "CPU IO 等待占比",
    "cpu_steal_pct": "CPU 被抢占占比",
    "cpu_idle_pct": "CPU 空闲率",
    "load1": "1 分钟负载",
    "load5": "5 分钟负载",
    "load15": "15 分钟负载",
    "cpu_procs_blocked": "阻塞进程数",
    "mem_used_pct": "内存使用率",
    "mem_swap_used_pct": "Swap 使用率",
    "mem_oom_kill_count": "OOM 杀进程次数",
    "fs_used_pct": "磁盘空间使用率",
    "fs_inode_used_pct": "磁盘 inode 使用率",
    "fs_readonly": "文件系统只读",
    "disk_await_ms": "磁盘 IO 平均等待时间",
    "disk_util_pct": "磁盘 IO 繁忙度",
    "disk_read_kbps": "磁盘读速率",
    "disk_write_kbps": "磁盘写速率",
    "nic_link_state": "网卡链路状态",
    "nic_rx_errors": "网卡接收错误数",
    "nic_tx_errors": "网卡发送错误数",
    "nic_rx_dropped": "网卡接收丢包数",
    "nic_tx_dropped": "网卡发送丢包数",
    "nic_rx_kbps": "网卡接收速率",
    "nic_tx_kbps": "网卡发送速率",
    "raid_ctrl_status": "RAID 控制器状态",
    "raid_ctrl_temperature_c": "RAID 控制器温度",
    "raid_vd_state": "RAID 虚拟盘状态",
    "raid_vd_bg_progress_pct": "RAID 后台任务进度",
    "raid_pd_state": "RAID 物理盘状态",
    "raid_pd_smart_status": "RAID 物理盘 SMART 状态",
    "raid_pd_predictive_failure": "RAID 物理盘预测性故障",
    "raid_pd_media_error_count": "RAID 物理盘介质错误数",
    "raid_pd_temperature_c": "RAID 物理盘温度",
    "raid_pd_rebuild_pct": "RAID 物理盘重建进度",
    "service_active_state": "服务运行状态",
    "service_restart_count": "服务重启次数",
    "kernel_event_count": "内核错误事件次数",
    "new_error_event_count": "新增错误日志条数",
    "ipmi_event_count": "新增硬件告警条数",
    "smart_health_issue_count": "磁盘健康异常",
    "memory_edac_ce_count": "内存可纠正错误",
    "memory_edac_ue_count": "内存不可纠正错误",
}


def _metric_info_from_spec(spec: MetricSpec) -> MetricInfo:
    item_key, item_label, description = METRIC_ITEM_INFO.get(
        spec.code, ("", "", "")
    )
    return MetricInfo(
        code=spec.code,
        kind=spec.kind,
        unit=spec.unit,
        dimension_supported=spec.dimension_attr is not None,
        model=spec.model.__name__,
        aggregation=spec.aggregation,
        label=METRIC_LABELS.get(spec.code, spec.code),
        dimension_label=spec.dimension_label,
        item_key=item_key,
        item_label=item_label,
        item_keys=METRIC_ITEM_KEYS.get(spec.code, [item_key] if item_key else []),
        description=description,
    )


def list_metric_info() -> list[MetricInfo]:
    return [_metric_info_from_spec(spec) for spec in METRIC_SPECS.values()]


def metric_info(code: str) -> MetricInfo | None:
    spec = METRIC_SPECS.get(code)
    if spec is None:
        return None
    return _metric_info_from_spec(spec)


def _compile_dimension_pattern(pattern: str | None) -> re.Pattern[str] | None:
    if not pattern:
        return None
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise RiskError(422, f"维度表达式无效：{exc}") from exc


def validate_rule(payload: RiskRuleValidateRequest) -> RiskRuleValidation:
    errors: list[str] = []
    warnings: list[str] = []
    spec = METRIC_SPECS.get(payload.metric_code)
    if spec is None:
        errors.append(f"未知指标编码：{payload.metric_code}")
    else:
        if payload.dimension_pattern:
            try:
                re.compile(payload.dimension_pattern)
            except re.error as exc:
                errors.append(f"维度表达式无效：{exc}")
            if spec.dimension_attr is None:
                warnings.append(f"指标 {spec.code} 不支持维度，维度表达式不会生效")
        elif spec.dimension_attr is not None:
            warnings.append(
                f"指标 {spec.code} 依赖维度，未设置维度表达式时将评估全部维度"
            )
        if spec.kind == "numeric":
            parameters = payload.parameters_json or {}
            levels = parameters.get("levels")
            has_levels = isinstance(levels, list) and len(levels) > 0
            if levels is not None and spec.code not in LEVELS_ALLOWED_METRICS:
                errors.append(f"指标 {spec.code} 不支持分级阈值")
            if payload.operator not in NUMERIC_OPERATORS:
                errors.append(f"数值指标不支持操作符 {payload.operator}")
            if has_levels:
                for index, level in enumerate(levels, start=1):
                    if not isinstance(level, dict):
                        errors.append(f"第 {index} 级阈值格式错误")
                        continue
                    level_operator = level.get("operator") or payload.operator
                    if level_operator not in NUMERIC_OPERATORS:
                        errors.append(f"第 {index} 级阈值操作符不支持：{level_operator}")
                    try:
                        Decimal(str(level.get("threshold")))
                    except (InvalidOperation, ValueError):
                        errors.append(f"第 {index} 级阈值必须为数字")
                    if level.get("severity") not in SEVERITY_RANK:
                        errors.append(f"第 {index} 级等级必须为 P0/P1/P2/P3")
            elif (
                payload.operator not in ("in", "not_in")
                and payload.threshold_value is None
            ):
                errors.append(f"操作符 {payload.operator} 必须提供阈值")
            if payload.operator in ("in", "not_in"):
                values = (payload.parameters_json or {}).get("values")
                if not isinstance(values, list) or not values:
                    errors.append(
                        "in/not_in 操作符必须在 parameters_json.values 提供非空列表"
                    )
            if (
                payload.threshold_unit
                and spec.unit
                and payload.threshold_unit != spec.unit
            ):
                warnings.append(
                    f"阈值单位 {payload.threshold_unit} 与指标单位 {spec.unit} 不一致"
                )
            if payload.operator == "zscore_gt" and payload.baseline_window_days is None:
                errors.append("zscore_gt 必须配置 baseline_window_days")
            if payload.operator == "rate_gt" and payload.compare_window_sec < 2:
                errors.append("rate_gt 的 compare_window_sec 至少为 2 秒")
            source_rule = SOURCE_SELECTION_RULES.get(spec.code)
            if source_rule is not None and "source_item_keys" in parameters:
                builtin_allowed, custom_parsers = source_rule
                raw_keys = parameters.get("source_item_keys")
                if not isinstance(raw_keys, list) or not raw_keys:
                    errors.append("至少需要保留一个来源采集项")
                else:
                    for raw_key in raw_keys:
                        if not isinstance(raw_key, str) or not raw_key.strip():
                            errors.append("来源采集项格式无效")
                            continue
                        key = raw_key.strip()
                        if key in builtin_allowed:
                            continue
                        if key.startswith("custom:"):
                            continue
                        errors.append(f"来源采集项“{key}”不属于指标 {spec.code} 的可选来源")
        else:
            if payload.operator not in STATE_OPERATORS:
                errors.append(f"状态指标不支持操作符 {payload.operator}")
            if payload.threshold_value is not None:
                warnings.append(
                    "状态指标不使用 threshold_value，请改用 parameters_json"
                )
            if payload.operator in ("eq", "ne") and not (
                payload.parameters_json or {}
            ).get("expected"):
                errors.append(
                    "eq/ne 状态规则必须在 parameters_json.expected 提供期望值"
                )
            if payload.operator in ("in", "not_in") and not (
                payload.parameters_json or {}
            ).get("values"):
                errors.append(
                    "in/not_in 状态规则必须在 parameters_json.values 提供取值集合"
                )
            if payload.operator == "contains" and not (
                payload.parameters_json or {}
            ).get("substring"):
                errors.append("contains 规则必须在 parameters_json.substring 提供子串")
    if payload.duration_sec > payload.compare_window_sec:
        warnings.append("持续时间大于历史对比窗口，可能导致证据不足")
    if payload.scope_type == "global" and payload.scope_id is not None:
        errors.append("全局规则的scope_id必须为空")
    if payload.scope_type != "global" and payload.scope_id is None:
        errors.append("集群或节点规则必须提供scope_id")
    return RiskRuleValidation(
        valid=not errors,
        errors=errors,
        warnings=warnings,
        metric=metric_info(payload.metric_code),
        normalized_operator=payload.operator,
        severity=payload.severity,
    )


def _rule_validate_request(payload: RiskRuleUpsert) -> RiskRuleValidateRequest:
    return RiskRuleValidateRequest(
        metric_code=payload.metric_code,
        dimension_pattern=payload.dimension_pattern,
        operator=payload.operator,
        threshold_value=payload.threshold_value,
        threshold_unit=payload.threshold_unit,
        duration_sec=payload.duration_sec,
        compare_window_sec=payload.compare_window_sec,
        baseline_window_days=payload.baseline_window_days,
        severity=payload.severity,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        parameters_json=payload.parameters_json,
    )


def upsert_rule(
    db: Session, payload: RiskRuleUpsert, created_by: int | None = None
) -> RiskRule:
    validation = validate_rule(_rule_validate_request(payload))
    if not validation.valid:
        raise RiskError(422, "；".join(validation.errors))
    existing_code = crud.get_rule_by_code(db, payload.rule_code)
    if payload.id is None:
        if existing_code is not None:
            if not existing_code.deleted_flag:
                raise RiskError(409, f"规则编码已存在：{payload.rule_code}")
            rule = existing_code
            values = payload.model_dump(exclude={"id"})
            for key, value in values.items():
                setattr(rule, key, value)
            rule.deleted_flag = False
            rule.version += 1
        else:
            rule = crud.insert_rule(
                db,
                {
                    **payload.model_dump(exclude={"id"}),
                    "created_by": created_by,
                    "version": 1,
                    "deleted_flag": False,
                },
            )
    else:
        existing = crud.get_rule(db, payload.id)
        if existing is None or existing.deleted_flag:
            raise RiskError(404, "风险规则不存在")
        rule = existing
        if existing_code is not None and existing_code.id != rule.id:
            raise RiskError(409, f"规则编码已存在：{payload.rule_code}")
        values = payload.model_dump(exclude={"id"})
        changed = False
        for key, value in values.items():
            if getattr(rule, key) != value:
                setattr(rule, key, value)
                changed = True
        if changed:
            rule.version += 1
    db.commit()
    db.refresh(rule)
    return rule


def list_rules(
    db: Session,
    page: int,
    page_size: int,
    enabled: bool | None,
    metric_code: str | None,
    scope_type: str | None,
    severity: str | None,
) -> tuple[list[RiskRule], int]:
    rows, total = crud.list_rules(
        db, page, page_size, enabled, metric_code, scope_type, severity
    )
    return list(rows), total


def get_rule(db: Session, rule_id: int) -> RiskRule:
    rule = crud.get_rule(db, rule_id)
    if rule is None or rule.deleted_flag:
        raise RiskError(404, "风险规则不存在")
    return rule


def delete_rule(db: Session, rule_id: int) -> RiskRule:
    rule = get_rule(db, rule_id)
    rule.deleted_flag = True
    rule.enabled = False
    rule.version += 1
    db.commit()
    db.refresh(rule)
    return rule


def set_rule_enabled(db: Session, rule_id: int, enabled: bool) -> RiskRule:
    rule = get_rule(db, rule_id)
    if bool(rule.enabled) != bool(enabled):
        rule.enabled = bool(enabled)
        rule.version += 1
        db.commit()
        db.refresh(rule)
    return rule


def _dimension_value(sample: Any, spec: MetricSpec) -> str:
    if spec.dimension_attr is None:
        return ""
    value = getattr(sample, spec.dimension_attr, None)
    return "" if value is None else str(value)


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _fetch_samples(
    db: Session,
    spec: MetricSpec,
    node_id: int,
    run_id: int | None,
    since: datetime,
) -> list[Any]:
    query = select(spec.model).where(
        spec.model.node_id == node_id, spec.model.collected_at >= since
    )
    if run_id is not None:
        query = query.where(spec.model.run_id == run_id)
    return list(
        db.scalars(
            query.order_by(spec.model.collected_at.desc(), spec.model.id.desc())
        ).all()
    )


def _group_samples(samples: list[Any], spec: MetricSpec) -> dict[str, list[Any]]:
    grouped: dict[str, list[Any]] = {}
    for sample in samples:
        grouped.setdefault(_dimension_value(sample, spec), []).append(sample)
    return grouped


def _select_dimensions(
    grouped: dict[str, list[Any]], pattern: re.Pattern[str] | None
) -> list[str]:
    dimensions = sorted(grouped)
    if pattern is None:
        return dimensions
    return [dimension for dimension in dimensions if pattern.search(dimension)]


def _state_value(sample: Any, spec: MetricSpec) -> str | None:
    value = getattr(sample, spec.value_attr, None)
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _state_condition(
    value: str | None, operator: str, parameters: dict[str, Any]
) -> bool:
    if value is None:
        return False
    normalized = value.strip().lower()
    if operator == "eq":
        return normalized == str(parameters.get("expected", "")).strip().lower()
    if operator == "ne":
        return normalized != str(parameters.get("expected", "")).strip().lower()
    if operator == "in":
        values = [str(item).strip().lower() for item in parameters.get("values", [])]
        return normalized in values
    if operator == "not_in":
        values = [str(item).strip().lower() for item in parameters.get("values", [])]
        return normalized not in values
    if operator == "contains":
        return str(parameters.get("substring", "")).lower() in normalized
    if operator == "predict_full":
        return normalized in ("true", "1", "yes", "failed", "predictive")
    return False


def _numeric_condition(
    value: Decimal | None,
    operator: str,
    threshold: Decimal | None,
    parameters: dict[str, Any],
) -> bool:
    if value is None:
        return False
    if operator == "gt":
        return threshold is not None and value > threshold
    if operator == "gte":
        return threshold is not None and value >= threshold
    if operator == "lt":
        return threshold is not None and value < threshold
    if operator == "lte":
        return threshold is not None and value <= threshold
    if operator == "eq":
        return threshold is not None and value == threshold
    if operator == "ne":
        return threshold is not None and value != threshold
    if operator in ("in", "not_in"):
        candidates = [
            item
            for item in (_decimal(raw) for raw in parameters.get("values", []))
            if item is not None
        ]
        present = any(value == item for item in candidates)
        return present if operator == "in" else not present
    return False


def _baseline_for(
    db: Session,
    rule: RiskRule,
    spec: MetricSpec,
    node_id: int,
    dimension: str,
) -> tuple[Decimal | None, dict[str, Any]]:
    evidence: dict[str, Any] = {}
    if rule.baseline_window_days:
        baseline = crud.latest_baseline(
            db, node_id, rule.metric_code, dimension, rule.baseline_window_days
        )
        if baseline is not None:
            evidence["baseline_id"] = baseline.id
            evidence["baseline_version"] = baseline.version
            evidence["baseline_sample_count"] = baseline.sample_count
            evidence["baseline_stddev"] = (
                float(baseline.stddev) if baseline.stddev is not None else None
            )
            return baseline.mean, evidence
        evidence["baseline_missing"] = True
    return None, evidence


def _mean_stddev(numbers: list[Decimal]) -> tuple[Decimal, Decimal, int]:
    count = Decimal(len(numbers))
    mean = sum(numbers, Decimal(0)) / count
    variance = sum(((value - mean) ** 2 for value in numbers), Decimal(0)) / count
    stddev = Decimal(str(math.sqrt(float(variance))))
    return mean, stddev, len(numbers)


def _history_mean(
    samples: list[Any], spec: MetricSpec, exclude_latest: bool = True
) -> tuple[Decimal | None, Decimal | None, int]:
    values = [
        _decimal(getattr(sample, spec.value_attr, None))
        for sample in (samples[1:] if exclude_latest else samples)
    ]
    numbers: list[Decimal] = [value for value in values if value is not None]
    if not numbers:
        return None, None, 0
    return _mean_stddev(numbers)


def _hourly_stats(
    db: Session, spec: MetricSpec, node_id: int, dimension: str, days: int
) -> tuple[Decimal | None, Decimal | None, int]:
    since = utc_now() - timedelta(days=days)
    rows = db.scalars(
        select(MetricHourlyAgg).where(
            MetricHourlyAgg.node_id == node_id,
            MetricHourlyAgg.metric_code == spec.code,
            MetricHourlyAgg.dimension == dimension,
            MetricHourlyAgg.bucket_start >= since,
        )
    ).all()
    values = [_decimal(row.avg_value) for row in rows if row.avg_value is not None]
    numbers: list[Decimal] = [value for value in values if value is not None]
    if not numbers:
        return None, None, 0
    return _mean_stddev(numbers)


def _risk_score(severity: str, deviation: Decimal | None) -> Decimal:
    base = SEVERITY_BASE_SCORE.get(severity, 50.0)
    if deviation is not None:
        base += min(abs(float(deviation)) / 10.0, 10.0)
    return Decimal(str(round(min(base, 100.0), 2)))


def _deviation(current: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if current is None or baseline is None or baseline == 0:
        return None
    return Decimal(str(round(float((current - baseline) / baseline * 100), 6)))


def _duration_holds(
    samples: list[Any],
    spec: MetricSpec,
    rule: RiskRule,
    now: datetime,
    predicate: Any,
) -> bool:
    if rule.duration_sec <= 0:
        return True
    cutoff = now - timedelta(seconds=rule.duration_sec)
    window = [sample for sample in samples if sample.collected_at >= cutoff]
    if not window:
        return False
    before = [sample for sample in samples if sample.collected_at < cutoff]
    if before:
        anchor = max(before, key=lambda sample: sample.collected_at)
        if not predicate(anchor):
            return False
    else:
        oldest = min(sample.collected_at for sample in window)
        if (now - oldest).total_seconds() < rule.duration_sec:
            return False
    return all(predicate(sample) for sample in window)


def _level_severity(
    value: Decimal | None,
    levels: Any,
    default_operator: str,
    parameters: dict[str, Any],
) -> str | None:
    if value is None or not isinstance(levels, list):
        return None
    matched: str | None = None
    for level in levels:
        if not isinstance(level, dict):
            continue
        threshold = _decimal(level.get("threshold"))
        operator = str(level.get("operator") or default_operator or "gte")
        severity = str(level.get("severity") or "")
        if severity not in SEVERITY_RANK:
            continue
        if _numeric_condition(value, operator, threshold, parameters):
            if matched is None or SEVERITY_RANK[severity] > SEVERITY_RANK[matched]:
                matched = severity
    return matched


def _match_event_filters(
    rule: RiskRule, event_time: datetime | None, collected_at: datetime, now: datetime
) -> bool:
    parameters = rule.parameters_json or {}
    window_sec = rule.compare_window_sec
    if window_sec > 0:
        anchor = event_time or collected_at
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=UTC)
        if anchor < now - timedelta(seconds=window_sec):
            return False
    min_severity = str(parameters.get("min_severity") or "P3").upper()
    return min_severity in SEVERITY_RANK


def _evaluate_dimension(
    db: Session,
    rule: RiskRule,
    spec: MetricSpec,
    samples: list[Any],
    dimension: str,
    now: datetime,
) -> RuleEvaluation:
    latest = samples[0]
    parameters = rule.parameters_json or {}
    evidence: dict[str, Any] = {
        "metric_code": rule.metric_code,
        "dimension": dimension,
        "sample_count": len(samples),
        "latest_collected_at": latest.collected_at.isoformat(),
        "latest_sample_id": latest.id,
        "run_id": latest.run_id,
        "operator": rule.operator,
        "threshold_value": (
            float(rule.threshold_value) if rule.threshold_value is not None else None
        ),
        "threshold_unit": rule.threshold_unit,
        "rule_version": rule.version,
    }
    baseline_value, baseline_evidence = _baseline_for(
        db, rule, spec, latest.node_id, dimension
    )
    evidence.update(baseline_evidence)
    if baseline_value is None and rule.compare_window_sec > 0:
        mean, _, count = _history_mean(samples, spec)
        if mean is not None:
            baseline_value = mean
            evidence["history_mean_sample_count"] = count
    if spec.kind == "numeric":
        current = _decimal(getattr(latest, spec.value_attr, None))
        evidence["current_value"] = float(current) if current is not None else None
        levels = parameters.get("levels")
        if (
            isinstance(levels, list)
            and levels
            and rule.operator not in ("rate_gt", "zscore_gt")
        ):
            def predicate(sample: Any) -> bool:
                return (
                    _level_severity(
                        _decimal(getattr(sample, spec.value_attr, None)),
                        levels,
                        rule.operator,
                        parameters,
                    )
                    is not None
                )

            matched = _level_severity(
                current, levels, rule.operator, parameters
            )
            triggered = matched is not None and _duration_holds(
                samples, spec, rule, now, predicate
            )
            deviation = _deviation(current, baseline_value)
            return RuleEvaluation(
                triggered,
                dimension,
                current_value=current,
                baseline_value=baseline_value,
                deviation_ratio=deviation,
                risk_score=_risk_score(matched, deviation)
                if triggered and matched
                else None,
                evidence=evidence,
                severity=matched if triggered else None,
            )
        if rule.operator == "rate_gt":
            window_start = now - timedelta(seconds=max(rule.compare_window_sec, 2))
            window = [
                sample
                for sample in samples
                if sample.collected_at >= window_start
                and _decimal(getattr(sample, spec.value_attr, None)) is not None
            ]
            if len(window) < 2:
                evidence["insufficient_samples"] = True
                return RuleEvaluation(False, dimension, evidence=evidence)
            oldest = window[-1]
            newest = window[0]
            elapsed = (newest.collected_at - oldest.collected_at).total_seconds()
            if elapsed < 1:
                evidence["insufficient_samples"] = True
                return RuleEvaluation(False, dimension, evidence=evidence)
            oldest_value = _decimal(getattr(oldest, spec.value_attr, None))
            newest_value = _decimal(getattr(newest, spec.value_attr, None))
            if oldest_value is None or newest_value is None:
                evidence["insufficient_samples"] = True
                return RuleEvaluation(False, dimension, evidence=evidence)
            rate = (newest_value - oldest_value) / Decimal(str(elapsed))
            evidence["rate_per_sec"] = float(rate)
            triggered = rule.threshold_value is not None and rate > rule.threshold_value
            if not triggered:
                return RuleEvaluation(False, dimension, evidence=evidence)
            return RuleEvaluation(
                True,
                dimension,
                current_value=current,
                baseline_value=baseline_value,
                deviation_ratio=_deviation(current, baseline_value),
                risk_score=_risk_score(
                    rule.severity, _deviation(current, baseline_value)
                ),
                evidence=evidence,
            )
        if rule.operator == "zscore_gt":
            mean = baseline_value
            stddev = None
            if rule.baseline_window_days:
                baseline = crud.latest_baseline(
                    db,
                    latest.node_id,
                    rule.metric_code,
                    dimension,
                    rule.baseline_window_days,
                )
                if baseline is not None:
                    mean = baseline.mean
                    stddev = baseline.stddev
            if mean is None or stddev is None or stddev == 0:
                hourly_mean, hourly_stddev, count = _hourly_stats(
                    db, spec, latest.node_id, dimension, rule.baseline_window_days or 7
                )
                if mean is None:
                    mean = hourly_mean
                if stddev is None:
                    stddev = hourly_stddev
                evidence["hourly_sample_count"] = count
            if mean is None or stddev is None or stddev == 0:
                evidence["baseline_unavailable"] = True
                return RuleEvaluation(False, dimension, evidence=evidence)
            zscore = (current - mean) / stddev if current is not None else None
            evidence["zscore"] = float(zscore) if zscore is not None else None
            triggered = (
                zscore is not None
                and rule.threshold_value is not None
                and zscore > rule.threshold_value
            )
            baseline_value = mean
            deviation = _deviation(current, mean)
            return RuleEvaluation(
                triggered,
                dimension,
                current_value=current,
                baseline_value=mean,
                deviation_ratio=deviation,
                risk_score=_risk_score(rule.severity, deviation) if triggered else None,
                evidence=evidence,
            )
        predicate = lambda sample: _numeric_condition(
            _decimal(getattr(sample, spec.value_attr, None)),
            rule.operator,
            rule.threshold_value,
            parameters,
        )
        triggered = predicate(latest) and _duration_holds(
            samples, spec, rule, now, predicate
        )
        deviation = _deviation(current, baseline_value)
        return RuleEvaluation(
            triggered,
            dimension,
            current_value=current,
            baseline_value=baseline_value,
            deviation_ratio=deviation,
            risk_score=_risk_score(rule.severity, deviation) if triggered else None,
            evidence=evidence,
        )
    current_state = _state_value(latest, spec)
    evidence["current_state"] = current_state
    predicate = lambda sample: _state_condition(
        _state_value(sample, spec), rule.operator, parameters
    )
    triggered = predicate(latest) and _duration_holds(
        samples, spec, rule, now, predicate
    )
    return RuleEvaluation(
        triggered,
        dimension,
        current_value=None,
        baseline_value=None,
        deviation_ratio=None,
        risk_score=_risk_score(rule.severity, None) if triggered else None,
        evidence=evidence,
    )


def _flag(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _split_keywords(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,，\n]", value) if item.strip()]
    return []


def _normalize_event_time(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _event_passes(
    rule: RiskRule,
    event: Any,
    text: str,
    now: datetime,
    event_time: datetime | None = None,
) -> bool:
    parameters = rule.parameters_json or {}
    if rule.compare_window_sec > 0:
        anchor = _normalize_event_time(event_time) or _normalize_event_time(
            getattr(event, "collected_at", None)
        )
        if anchor is None or anchor < now - timedelta(seconds=rule.compare_window_sec):
            return False
    min_severity = str(parameters.get("min_severity") or "P3").upper()
    event_severity = str(getattr(event, "severity", None) or "P2").upper()
    if SEVERITY_RANK.get(event_severity, 2) < SEVERITY_RANK.get(min_severity, 1):
        return False
    categories = _split_keywords(parameters.get("categories"))
    if categories:
        category = str(getattr(event, "category", "") or "").lower()
        if category not in {item.lower() for item in categories}:
            return False
    lowered = text.lower()
    keywords = _split_keywords(parameters.get("keywords"))
    if keywords and not any(keyword.lower() in lowered for keyword in keywords):
        return False
    exclude_keywords = _split_keywords(parameters.get("exclude_keywords"))
    if exclude_keywords and any(
        keyword.lower() in lowered for keyword in exclude_keywords
    ):
        return False
    return True


def _current_item_keys(db: Session, run_id: int | None, mode: str) -> list[str]:
    if run_id is None:
        return []
    keys = [
        item.command_key
        for item in db.scalars(
            select(CollectRunItem).where(
                CollectRunItem.run_id == run_id,
                CollectRunItem.parse_status == "success",
            )
        ).all()
    ]
    parsers = ("dmesg", "log_events") if mode == "log" else ("ipmi_sel",)
    custom_keys = {
        f"custom:{item.id}"
        for item in db.scalars(
            select(CollectCustomItem).where(
                CollectCustomItem.parser_key.in_(parsers)
            )
        ).all()
    }
    builtin_keys = {"dmesg", "journal_err"} if mode == "log" else {"ipmi_sel"}
    return [key for key in keys if key in builtin_keys or key in custom_keys]


def _previous_event_fingerprints(
    db: Session,
    node_id: int,
    current_run_id: int | None,
    model: Any,
    item_keys: list[str],
) -> set[str] | None:
    if current_run_id is None or not item_keys:
        return None
    current_run = db.get(CollectRun, current_run_id)
    if current_run is None:
        return None
    previous_run_id = db.scalar(
        select(CollectRunItem.run_id)
        .join(CollectRun, CollectRun.id == CollectRunItem.run_id)
        .where(
            CollectRun.node_id == node_id,
            CollectRun.id != current_run_id,
            CollectRun.started_at <= current_run.started_at,
            CollectRunItem.command_key.in_(item_keys),
            CollectRunItem.parse_status == "success",
        )
        .order_by(CollectRun.started_at.desc(), CollectRun.id.desc())
        .limit(1)
    )
    if previous_run_id is None:
        return None
    fingerprint_query = select(model.fingerprint).where(
        model.node_id == node_id,
        model.run_id == previous_run_id,
    )
    if hasattr(model, "source_item_key"):
        fingerprint_query = fingerprint_query.where(
            or_(model.source_item_key.in_(item_keys), model.source_item_key.is_(None))
        )
    return set(db.scalars(fingerprint_query).all())


def _numeric_value_outcome(
    rule: RiskRule, value: Decimal
) -> tuple[bool, str | None]:
    parameters = rule.parameters_json or {}
    levels = parameters.get("levels")
    if isinstance(levels, list) and levels:
        matched = _level_severity(value, levels, rule.operator, parameters)
        return matched is not None, matched
    triggered = _numeric_condition(
        value, rule.operator, rule.threshold_value, parameters
    )
    return triggered, rule.severity if triggered else None


def _evaluate_event_special(
    db: Session,
    rule: RiskRule,
    node_id: int,
    run_id: int | None,
    now: datetime,
    dimension: str | None,
) -> tuple[list[RuleEvaluation], bool, list[str]]:
    is_ipmi = rule.metric_code == "ipmi_event_count"
    model = IpmiEvent if is_ipmi else KernelEvent
    target_run_id = run_id
    if target_run_id is None:
        target_run_id = db.scalar(
            select(model.run_id)
            .where(model.node_id == node_id)
            .order_by(model.id.desc())
            .limit(1)
        )
    if target_run_id is None:
        return [], False, []
    actual_item_keys = _current_item_keys(
        db, target_run_id, "ipmi" if is_ipmi else "log"
    )
    if not actual_item_keys:
        return [], False, []
    parameters = rule.parameters_json or {}
    selected_raw = parameters.get("source_item_keys")
    selected_keys = (
        [str(key) for key in selected_raw]
        if isinstance(selected_raw, list) and selected_raw
        else list(actual_item_keys)
    )
    item_keys = [key for key in actual_item_keys if key in selected_keys]
    if not item_keys:
        return [], False, []
    current_events = list(
        db.scalars(
            select(model)
            .where(model.node_id == node_id, model.run_id == target_run_id)
            .order_by(model.id)
        ).all()
    )
    only_new = _flag(parameters.get("only_new"), True)
    previous_fingerprints = (
        _previous_event_fingerprints(db, node_id, target_run_id, model, item_keys)
        if only_new
        else set()
    )
    if only_new and previous_fingerprints is None:
        return [], False, []
    filtered: list[Any] = []
    event_times: dict[int, datetime | None] = {}
    for event in current_events:
        source_key = getattr(event, "source_item_key", None)
        if source_key:
            if source_key not in item_keys:
                continue
        elif not (len(actual_item_keys) == 1 and actual_item_keys[0] in item_keys):
            continue
        if is_ipmi:
            text = (
                f"{event.sensor} {event.event_type} "
                f"{event.direction or ''} {event.raw_line}"
            )
            event_time = getattr(event, "event_time", None)
            if event_time is None:
                event_time = parse_event_time_text(
                    getattr(event, "event_time_text", None)
                )
        else:
            text = event.raw_line
            event_time = getattr(event, "event_time", None)
        event_times[id(event)] = event_time
        if only_new and previous_fingerprints and event.fingerprint in previous_fingerprints:
            continue
        if _event_passes(rule, event, text, now, event_time):
            filtered.append(event)
    dim_attr = "category"
    active_dims = set(
        db.scalars(
            select(RiskEvent.dimension).where(
                RiskEvent.rule_id == rule.id,
                RiskEvent.node_id == node_id,
                RiskEvent.status.in_(("open", "acked")),
            )
        ).all()
    )
    dims = set(active_dims)
    for event in current_events:
        dims.add(str(getattr(event, dim_attr, None) or "other"))
    if dimension is not None:
        dims = {dimension} if dimension in dims else set()
    if not dims:
        return [], True, []
    evaluations: list[RuleEvaluation] = []
    for dim in sorted(dims):
        matched = [
            event
            for event in filtered
            if str(getattr(event, dim_attr, None) or "other") == dim
        ]
        if is_ipmi:
            count = len(matched)
        else:
            count = sum(int(event.occurrence_count or 1) for event in matched)
        value = Decimal(count)
        triggered, severity = _numeric_value_outcome(rule, value)
        evidence = {
            "metric_code": rule.metric_code,
            "dimension": dim,
            "matched_count": count,
            "current_events": len(current_events),
            "source_item_keys": item_keys,
            "only_new": only_new,
            "window_sec": rule.compare_window_sec,
            "min_severity": parameters.get("min_severity"),
            "keywords": _split_keywords(parameters.get("keywords")),
            "exclude_keywords": _split_keywords(parameters.get("exclude_keywords")),
            "categories": _split_keywords(parameters.get("categories")),
            "run_id": target_run_id,
            "rule_version": rule.version,
            "matched_events": [
                {
                    "fingerprint": event.fingerprint,
                    "category": event.category,
                    "severity": event.severity,
                    "raw_line": (event.raw_line or "")[:500],
                    "event_time": (
                        event_times[id(event)].isoformat()
                        if event_times.get(id(event)) is not None
                        else None
                    ),
                    "collected_at": event.collected_at.isoformat(),
                }
                for event in matched[:10]
            ],
        }
        evaluations.append(
            RuleEvaluation(
                triggered,
                dim,
                current_value=value if triggered else value,
                risk_score=_risk_score(severity, None) if triggered and severity else None,
                evidence=evidence,
                severity=severity if triggered else None,
            )
        )
    return evaluations, True, sorted(dims)


def _latest_custom_output(
    db: Session, node_id: int, item_key: str, run_id: int | None
) -> CustomCollectOutput | None:
    query = select(CustomCollectOutput).where(
        CustomCollectOutput.node_id == node_id,
        CustomCollectOutput.item_key == item_key,
    )
    if run_id is not None:
        query = query.where(CustomCollectOutput.run_id == run_id)
    row = db.scalar(
        query.order_by(
            CustomCollectOutput.collected_at.desc(), CustomCollectOutput.id.desc()
        ).limit(1)
    )
    if row is None and run_id is not None:
        row = db.scalar(
            select(CustomCollectOutput)
            .where(
                CustomCollectOutput.node_id == node_id,
                CustomCollectOutput.item_key == item_key,
            )
            .order_by(
                CustomCollectOutput.collected_at.desc(),
                CustomCollectOutput.id.desc(),
            )
            .limit(1)
        )
    return row


def _evaluate_hardware_special(
    db: Session,
    rule: RiskRule,
    node_id: int,
    run_id: int | None,
    now: datetime,
    dimension: str | None,
) -> tuple[list[RuleEvaluation], bool, list[str]]:
    if rule.metric_code == "smart_health_issue_count":
        row = _latest_custom_output(db, node_id, "smart_health", run_id)
        if row is None or not row.raw_text.strip():
            return [], False, []
        parameters = rule.parameters_json or {}
        keywords = _split_keywords(parameters.get("keywords"))
        exclude_keywords = _split_keywords(parameters.get("exclude_keywords"))
        devices: dict[str, list[str]] = {}
        current_dev: str | None = None
        for raw_line in row.raw_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            header = re.fullmatch(r"==\s*(\S+)\s*==", line)
            if header:
                current_dev = header.group(1)
                devices.setdefault(current_dev, [])
            elif current_dev is not None:
                devices[current_dev].append(line)
        if not devices:
            return [], False, []
        values = []
        for device, lines in devices.items():
            issues = []
            for line in lines:
                lowered = line.lower()
                if "passed" in lowered or any(
                    item.lower() in lowered for item in exclude_keywords
                ):
                    continue
                if keywords:
                    matched = any(item.lower() in lowered for item in keywords)
                else:
                    matched = bool(
                        re.search(
                            r"(overall-health.*failed|health status:\s*failed|self-assessment.*failed|predictive failure)",
                            line,
                            re.IGNORECASE,
                        )
                    )
                if matched:
                    issues.append(line)
            values.append((device, Decimal(len(issues)), issues[:3], lines[:2]))
        raw_snippet = row.raw_text[:1000]
    elif rule.metric_code in {"memory_edac_ce_count", "memory_edac_ue_count"}:
        row = _latest_custom_output(db, node_id, "memory_edac", run_id)
        if row is None or "EDAC_NOT_AVAILABLE" in row.raw_text:
            return [], False, []
        field = "ce_count" if rule.metric_code == "memory_edac_ce_count" else "ue_count"
        parsed: dict[str, tuple[Decimal, Decimal]] = {}
        for line in row.raw_text.splitlines():
            match = re.search(r"/(mc\d+)/(ce|ue)_count\s+(\d+)", line)
            if not match:
                continue
            mc, kind, amount = match.group(1), match.group(2), Decimal(match.group(3))
            ce, ue = parsed.get(mc, (Decimal(0), Decimal(0)))
            if kind == "ce":
                ce += amount
            else:
                ue += amount
            parsed[mc] = (ce, ue)
        if not parsed:
            return [], False, []
        values = [
            (mc, ce if field == "ce_count" else ue, [], [])
            for mc, (ce, ue) in parsed.items()
        ]
        raw_snippet = row.raw_text[:1000]
    else:
        return [], False, []
    if rule.dimension_pattern:
        pattern = _compile_dimension_pattern(rule.dimension_pattern)
        if pattern is not None:
            values = [item for item in values if pattern.search(str(item[0]))]
    if dimension is not None:
        values = [item for item in values if item[0] == dimension]
    if not values:
        return [], True, []
    evaluations = []
    for dim, value, issues, sample_lines in values:
        triggered, severity = _numeric_value_outcome(rule, value)
        evidence = {
            "metric_code": rule.metric_code,
            "dimension": dim,
            "current_value": float(value),
            "run_id": row.run_id,
            "collected_at": row.collected_at.isoformat(),
            "rule_version": rule.version,
            "matched_lines": issues,
            "sample_lines": sample_lines,
            "raw_snippet": raw_snippet,
            "keywords": _split_keywords((rule.parameters_json or {}).get("keywords")),
            "exclude_keywords": _split_keywords(
                (rule.parameters_json or {}).get("exclude_keywords")
            ),
        }
        evaluations.append(
            RuleEvaluation(
                triggered,
                dim,
                current_value=value,
                risk_score=_risk_score(severity, None) if triggered and severity else None,
                evidence=evidence,
                severity=severity if triggered else None,
            )
        )
    return evaluations, True, sorted(item[0] for item in values)


def _evaluate_rule(
    db: Session,
    rule: RiskRule,
    node_id: int,
    run_id: int | None,
    now: datetime,
    dimension: str | None = None,
) -> tuple[list[RuleEvaluation], bool, list[str]]:
    spec = METRIC_SPECS.get(rule.metric_code)
    if spec is None:
        return [], False, []
    if rule.metric_code in EVENT_METRICS:
        return _evaluate_event_special(db, rule, node_id, run_id, now, dimension)
    if rule.metric_code in SPECIAL_METRICS:
        return _evaluate_hardware_special(db, rule, node_id, run_id, now, dimension)
    lookback = max(rule.compare_window_sec, rule.duration_sec, 60)
    since = now - timedelta(seconds=lookback)
    samples = _fetch_samples(db, spec, node_id, run_id, since)
    if not samples and rule.compare_window_sec > 0 and run_id is None:
        samples = _fetch_samples(db, spec, node_id, None, now - timedelta(days=1))
    if (rule.parameters_json or {}).get("only_critical"):
        samples = [
            sample for sample in samples if getattr(sample, "is_critical", False)
        ]
    if not samples:
        return [], False, []
    grouped = _group_samples(samples, spec)
    pattern = _compile_dimension_pattern(rule.dimension_pattern)
    dimensions = _select_dimensions(grouped, pattern)
    if dimension is not None:
        dimensions = [dimension] if dimension in grouped else []
    if not dimensions:
        return [], True, []
    evaluations = [
        _evaluate_dimension(db, rule, spec, grouped[dim], dim, now)
        for dim in dimensions
    ]
    return evaluations, True, dimensions


def _dedup_key(node_id: int, rule: RiskRule, dimension: str, now: datetime) -> str:
    raw = f"{node_id}:{rule.id}:{rule.rule_code}:{dimension}:{now.isoformat()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rule_snapshot(rule: RiskRule) -> dict[str, Any]:
    return {
        "rule_code": rule.rule_code,
        "name": rule.name,
        "metric_code": rule.metric_code,
        "dimension_pattern": rule.dimension_pattern,
        "operator": rule.operator,
        "threshold_value": (
            float(rule.threshold_value) if rule.threshold_value is not None else None
        ),
        "threshold_unit": rule.threshold_unit,
        "duration_sec": rule.duration_sec,
        "compare_window_sec": rule.compare_window_sec,
        "baseline_window_days": rule.baseline_window_days,
        "severity": rule.severity,
        "scope_type": rule.scope_type,
        "scope_id": rule.scope_id,
        "dedup_window_sec": rule.dedup_window_sec,
        "silence_window_sec": rule.silence_window_sec,
        "version": rule.version,
        "parameters_json": rule.parameters_json,
    }


def _record_trigger(
    db: Session,
    node: Node,
    rule: RiskRule,
    evaluation: RuleEvaluation,
    run_id: int | None,
    now: datetime,
) -> tuple[RiskEvent, bool]:
    active = crud.get_active_event(db, node.id, rule.id, evaluation.dimension)
    evidence = dict(evaluation.evidence)
    evidence["triggered_at"] = now.isoformat()
    evidence["rule_snapshot_version"] = rule.version
    if active is None:
        event = crud.insert_event(
            db,
            {
                "event_no": f"RE{now:%Y%m%d%H%M%S}{uuid4().hex[:6]}",
                "dedup_key": _dedup_key(node.id, rule, evaluation.dimension, now),
                "cluster_id": node.cluster_id,
                "node_id": node.id,
                "rule_id": rule.id,
                "rule_version": rule.version,
                "rule_snapshot": _rule_snapshot(rule),
                "metric_code": rule.metric_code,
                "dimension": evaluation.dimension,
                "current_value": evaluation.current_value,
                "baseline_value": evaluation.baseline_value,
                "deviation_ratio": evaluation.deviation_ratio,
                "risk_score": evaluation.risk_score,
                "severity": evaluation.severity or rule.severity,
                "status": "open",
                "first_triggered_at": now,
                "last_triggered_at": now,
                "trigger_count": 1,
                "run_id": run_id,
                "evidence_json": evidence,
            },
        )
        return event, True
    active.current_value = evaluation.current_value
    active.baseline_value = evaluation.baseline_value
    active.deviation_ratio = evaluation.deviation_ratio
    active.risk_score = evaluation.risk_score
    active.severity = evaluation.severity or rule.severity
    active.last_triggered_at = now
    active.trigger_count += 1
    active.run_id = run_id
    active.evidence_json = evidence
    return active, False


def evaluate_node_risks(
    db: Session,
    node_id: int,
    run_id: int | None = None,
    notify_alerts: bool = True,
) -> EvaluationResult:
    node = db.get(Node, node_id)
    if node is None:
        raise RiskError(404, "节点不存在")
    rules = crud.rules_for_node(db, node.cluster_id, node.id)
    now = utc_now()
    result = EvaluationResult()
    triggered_pairs: set[tuple[int, str]] = set()
    evaluated_pairs: set[tuple[int, str]] = set()
    alerts_to_push: list[tuple[RiskEvent, RiskRule, bool]] = []
    for rule in rules:
        evaluations, has_samples, dimensions = _evaluate_rule(
            db, rule, node.id, run_id, now
        )
        if not has_samples:
            continue
        result.evaluated_rules += 1
        for dimension in dimensions:
            evaluated_pairs.add((rule.id, dimension))
        for evaluation in evaluations:
            if not evaluation.triggered:
                continue
            triggered_pairs.add((rule.id, evaluation.dimension))
            event, created = _record_trigger(db, node, rule, evaluation, run_id, now)
            result.triggered_rules += 1
            if created:
                result.created_events += 1
                alerts_to_push.append((event, rule, True))
            else:
                result.updated_events += 1
                last = crud.last_alert_for_event(db, event.id)
                if (
                    last is None
                    or (now - last.created_at).total_seconds() >= rule.dedup_window_sec
                ):
                    alerts_to_push.append((event, rule, False))
    db.commit()
    for event in crud.open_events_for_node(db, node.id):
        if (event.rule_id, event.dimension) not in evaluated_pairs:
            continue
        if (event.rule_id, event.dimension) in triggered_pairs:
            continue
        event.status = "closed"
        event.closed_at = now
        event.resolution_note = "指标恢复正常，自动关闭"
        result.recovered_events += 1
    db.commit()
    if notify_alerts:
        for event, rule, _ in alerts_to_push:
            alert = notify.create_alert_for_event(
                db, event, node, rule, node.cluster_id
            )
            if alert is not None:
                result.alerts += 1
    return result


def _alert_time_range(
    start_at: datetime | None, end_at: datetime | None
) -> tuple[datetime | None, datetime | None]:
    for value, label in ((start_at, "查询开始时间"), (end_at, "查询结束时间")):
        if value is not None and value.tzinfo is None:
            raise RiskError(422, f"{label}必须包含时区")
    if start_at is not None and end_at is not None and start_at >= end_at:
        raise RiskError(422, "查询开始时间必须早于结束时间")
    return (
        start_at.astimezone(UTC) if start_at is not None else None,
        end_at.astimezone(UTC) if end_at is not None else None,
    )


def list_alerts(
    db: Session,
    page: int,
    page_size: int,
    node_id: int | None,
    cluster_id: int | None,
    severity: str | None,
    push_status: str | None,
    ack_status: str | None,
    channel: str | None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> tuple[list[AlertRecord], int]:
    start_at, end_at = _alert_time_range(start_at, end_at)
    rows, total = crud.list_alerts(
        db,
        page,
        page_size,
        node_id,
        cluster_id,
        severity,
        push_status,
        ack_status,
        channel,
        start_at,
        end_at,
    )
    return list(rows), total


def _event_summary(
    event: RiskEvent, rule_code: str | None, rule_name: str | None = None
) -> RiskEventSummary:
    info = metric_info(event.metric_code)
    summary = RiskEventSummary.model_validate(event)
    return summary.model_copy(
        update={
            "rule_code": rule_code,
            "rule_name": rule_name,
            "metric_label": METRIC_LABELS.get(event.metric_code, event.metric_code),
            "metric_unit": info.unit if info is not None else None,
            "dimension_label": info.dimension_label if info else None,
        }
    )


def alert_detail(db: Session, alert_id: int) -> AlertDetail:
    alert = crud.get_alert(db, alert_id)
    if alert is None:
        raise RiskError(404, "告警不存在")
    event = crud.get_event(db, alert.risk_event_id)
    if event is None:
        raise RiskError(404, "告警关联的风险事件不存在")
    rule = crud.get_rule(db, event.rule_id)
    rule_code = rule.rule_code if rule is not None else None
    rule_name = rule.name if rule is not None else None
    return AlertDetail(
        **AlertRead.model_validate(alert).model_dump(),
        risk_event=_event_summary(event, rule_code, rule_name),
    )


def ack_alert(
    db: Session, alert_id: int, ack_by: int | None, ack_note: str | None
) -> AlertDetail:
    alert = crud.get_alert(db, alert_id)
    if alert is None:
        raise RiskError(404, "告警不存在")
    event = crud.get_event(db, alert.risk_event_id)
    if event is None:
        raise RiskError(404, "告警关联的风险事件不存在")
    now = utc_now()
    if alert.ack_status != "acked":
        alert.ack_status = "acked"
        alert.ack_by = ack_by
        alert.ack_at = now
        alert.ack_note = ack_note
    if event.status == "open":
        event.status = "acked"
        event.ack_by = ack_by
        event.ack_at = now
    db.commit()
    return alert_detail(db, alert_id)


def save_alert_analysis_note(
    db: Session, alert_id: int, note: str, call_id: int | None = None
) -> AlertDetail:
    alert = crud.get_alert(db, alert_id)
    if alert is None:
        raise RiskError(404, "告警不存在")
    cleaned = " ".join((note or "").split()).strip()
    if not cleaned:
        raise RiskError(422, "分析结论不能为空")
    entry = f"【智能分析】{cleaned}"
    if call_id:
        entry += f"（调用 #{call_id}）"
    combined = f"{alert.ack_note}\n{entry}" if alert.ack_note else entry
    alert.ack_note = combined[-512:]
    db.commit()
    return alert_detail(db, alert_id)


def retry_alert(
    db: Session, alert_id: int, operator_id: int | None = None
) -> AlertRetryResult:
    alert = crud.get_alert(db, alert_id)
    if alert is None:
        raise RiskError(404, "告警不存在")
    event = crud.get_event(db, alert.risk_event_id)
    if event is None:
        raise RiskError(404, "告警关联的风险事件不存在")
    rule = crud.get_rule(db, event.rule_id)
    if rule is None:
        raise RiskError(404, "风险规则不存在")
    node = db.get(Node, event.node_id)
    if node is None:
        raise RiskError(404, "节点不存在")
    now = utc_now()
    evaluations, has_samples, dimensions = _evaluate_rule(
        db, rule, node.id, None, now, dimension=event.dimension
    )
    triggered = [evaluation for evaluation in evaluations if evaluation.triggered]
    if triggered:
        evaluation = triggered[0]
        event.current_value = evaluation.current_value
        event.baseline_value = evaluation.baseline_value
        event.deviation_ratio = evaluation.deviation_ratio
        event.risk_score = evaluation.risk_score
        event.last_triggered_at = now
        event.trigger_count += 1
        event.evidence_json = {**evaluation.evidence, "retry_by": operator_id}
        if event.status == "closed":
            event.status = "open"
            event.closed_at = None
            event.resolution_note = None
        risk_exists = True
    else:
        risk_exists = False
        if (
            has_samples
            and event.dimension in dimensions
            and event.status
            in (
                "open",
                "acked",
            )
        ):
            event.status = "closed"
            event.closed_at = now
            event.resolution_note = "重新检测后指标恢复正常，自动关闭"
    db.commit()
    detail = alert_detail(db, alert_id)
    risk_exists = detail.risk_event.status in ("open", "acked")
    return AlertRetryResult(
        alert=detail,
        risk_exists=risk_exists,
        risk_event_status=detail.risk_event.status,
        evaluated_rules=len(evaluations),
        triggered_rules=len(triggered),
    )
