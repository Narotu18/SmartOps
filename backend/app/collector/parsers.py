import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.timeutil import parse_event_time_text

MetricRecord = tuple[str, dict[str, Any]]


class ParseError(ValueError):
    pass


def _lines(output: str) -> list[str]:
    if not isinstance(output, str) or not output.strip():
        raise ParseError("输出为空或不是文本")
    return [line.strip() for line in output.splitlines() if line.strip()]


def _number(value: Any) -> Decimal:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(value)):
        raise ParseError("不支持的非负数格式")
    return Decimal(str(value))


def _integer(value: Any) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
        raise ParseError("不支持的非负整数格式")
    return int(value)


def _pct(value: Any, maximum: int = 100) -> Decimal:
    result = _number(value)
    if result > maximum:
        raise ParseError("百分比超出范围")
    return result


def _pairs(lines: list[str], separator: str = ":") -> dict[str, str]:
    result: dict[str, str] = {}
    for line in lines:
        if separator not in line:
            raise ParseError("不支持的键值格式")
        key, value = (part.strip() for part in line.split(separator, 1))
        if not key or key in result:
            raise ParseError("字段为空或重复")
        result[key] = value
    return result


def _required(data: dict[str, Any], key: str) -> Any:
    if key not in data or data[key] is None or data[key] == "":
        raise ParseError(f"缺少必需字段: {key}")
    return data[key]


def _capacity(value: Any, target: str, dialect: str = "explicit") -> Decimal:
    units = {
        "B": 1,
        "KiB": 1024,
        "MiB": 1024**2,
        "GiB": 1024**3,
        "TiB": 1024**4,
        "PiB": 1024**5,
        "KB": 1000,
        "MB": 1000**2,
        "GB": 1000**3,
        "TB": 1000**4,
        "PB": 1000**5,
    }
    if dialect == "df":
        units = {
            "B": 1,
            "K": 1024,
            "M": 1024**2,
            "G": 1024**3,
            "T": 1024**4,
            "P": 1024**5,
            "E": 1024**6,
        }
    elif dialect == "storcli":
        units.update(
            {"KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4, "PB": 1024**5}
        )
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)", str(value))
    if dialect == "df" and str(value) == "0":
        return Decimal(0)
    if match is None or match[2] not in units:
        raise ParseError("容量单位缺失、含糊或不支持")
    return _number(match[1]) * units[match[2]] / {"KiB": 1024, "GiB": 1024**3}[target]


def _kib(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def parse_lscpu(output: str) -> list[MetricRecord]:
    data = _pairs(_lines(output))
    online = data.get("On-line CPU(s) list")
    if online is not None:
        cpus: set[int] = set()
        for part in online.split(","):
            match = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", part)
            if match is None:
                raise ParseError("不支持的在线CPU列表")
            start = int(match[1])
            end = int(match[2] or match[1])
            if end < start or end > 1048575:
                raise ParseError("在线CPU范围无效")
            values = set(range(start, end + 1))
            if cpus & values:
                raise ParseError("在线CPU重复")
            cpus.update(values)
        count = len(cpus)
    else:
        raise ParseError("缺少在线CPU列表，不能将CPU总数当作在线数")
    if "CPU(s)" in data and count > _integer(data["CPU(s)"]):
        raise ParseError("在线CPU数大于总数")
    return [("CpuMetric", {"cpu_cores": count})]


def parse_free(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    expected = ["total", "used", "free", "shared", "buff/cache", "available"]
    if lines[0].split() != expected or len(lines) != 3:
        raise ParseError("仅支持free -m的现代英文表格")
    mem, swap = lines[1].split(), lines[2].split()
    if len(mem) != 7 or mem[0] != "Mem:" or len(swap) != 4 or swap[0] != "Swap:":
        raise ParseError("不支持的free -m行格式")
    total, used, free, shared, cache, available = map(_integer, mem[1:])
    stotal, sused, sfree = map(_integer, swap[1:])
    if total == 0 or max(used, free, shared, cache, available) > total:
        raise ParseError("内存数值超出总量")
    if max(sused, sfree) > stotal or sused + sfree > stotal:
        raise ParseError("Swap数值超出总量")
    fields: dict[str, Any] = {
        "mem_total_kb": total * 1024,
        "mem_free_kb": free * 1024,
        "mem_available_kb": available * 1024,
        "swap_total_kb": stotal * 1024,
        "swap_free_kb": sfree * 1024,
        "used_pct": Decimal(total - available) * 100 / total,
    }
    if stotal:
        fields["swap_used_pct"] = Decimal(stotal - sfree) * 100 / stotal
    return [("MemMetric", fields)]


def parse_df(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    if lines[0].split() != [
        "Filesystem",
        "Size",
        "Used",
        "Avail",
        "Use%",
        "Mounted",
        "on",
    ]:
        raise ParseError("仅支持df -h英文表格")
    records: list[MetricRecord] = []
    pending = ""
    mounts: set[str] = set()
    for line in lines[1:]:
        if pending:
            line = pending + " " + line
            pending = ""
        parts = line.split(maxsplit=5)
        if len(parts) == 1:
            pending = line
            continue
        if len(parts) != 6 or not parts[4].endswith("%"):
            raise ParseError("不支持的df -h行格式")
        device, total, used, avail, percent, mount = parts
        if not mount.startswith("/") or mount in mounts:
            raise ParseError("挂载点无效或重复")
        mounts.add(mount)
        records.append(
            (
                "FsMetric",
                {
                    "device": device,
                    "mount_point": mount,
                    "total_kb": _kib(_capacity(total, "KiB", "df")),
                    "used_kb": _kib(_capacity(used, "KiB", "df")),
                    "avail_kb": _kib(_capacity(avail, "KiB", "df")),
                    "used_pct": _number(percent[:-1]),
                },
            )
        )
    if pending or not records:
        raise ParseError("df表格截断或没有文件系统")
    return records


def parse_iostat(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    records: list[MetricRecord] = []
    header: list[str] | None = None
    devices: set[str] = set()
    for line in lines:
        parts = line.split()
        if parts[0].rstrip(":") == "Device":
            if header is not None:
                raise ParseError("不支持混合多个iostat采样，请传入单个采样块")
            header = [parts[0].rstrip(":"), *parts[1:]]
            if len(header) != len(set(header)):
                raise ParseError("iostat列重复")
            if not {"r/s", "w/s"}.issubset(header):
                raise ParseError("仅支持带r/s和w/s的iostat扩展设备表")
            continue
        if header is None:
            if line.startswith(("Linux ", "avg-cpu:", "Time:", "Time ")):
                continue
            if all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", p) for p in parts):
                continue
            raise ParseError("不支持的iostat前置内容")
        if len(parts) != len(header) or parts[0] in devices:
            raise ParseError("iostat设备行截断或重复")
        devices.add(parts[0])
        values = dict(zip(header[1:], map(_number, parts[1:]), strict=True))
        fields: dict[str, Any] = {
            "device": parts[0],
            "read_iops": values["r/s"],
            "write_iops": values["w/s"],
        }
        for prefix, field in (("r", "read_kbps"), ("w", "write_kbps")):
            candidates = [
                (key, scale)
                for key, scale in (
                    (f"{prefix}kB/s", 1),
                    (f"{prefix}MB/s", 1024),
                    (f"{prefix}KiB/s", 1),
                    (f"{prefix}MiB/s", 1024),
                )
                if key in values
            ]
            if len(candidates) != 1:
                raise ParseError("iostat吞吐单位缺失或冲突")
            key, scale = candidates[0]
            fields[field] = values[key] * scale
        if "await" in values:
            fields["await_ms"] = values["await"]
        elif {"r_await", "w_await"}.issubset(values):
            total = values["r/s"] + values["w/s"]
            if total:
                fields["await_ms"] = (
                    values["r/s"] * values["r_await"]
                    + values["w/s"] * values["w_await"]
                ) / total
        if "%util" in values:
            fields["util_pct"] = _pct(values["%util"])
        records.append(("DiskIoMetric", fields))
    if not records:
        raise ParseError("缺少iostat设备样本")
    return records


def parse_ethtool(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    match = re.fullmatch(r"Settings for ([A-Za-z0-9_.:@-]+):", lines[0])
    if match is None:
        raise ParseError("仅支持ethtool标准Settings输出")
    fields: dict[str, Any] = {"iface": match[1]}
    recognized: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        if key not in {"Speed", "Duplex", "Link detected"}:
            continue
        if key in recognized:
            raise ParseError("ethtool字段重复")
        recognized[key] = value
    for key, value in recognized.items():
        if key == "Speed":
            if value in {"Unknown!", "Unknown! (65535)"}:
                continue
            speed = re.fullmatch(r"([0-9]+)Mb/s", value)
            if speed is None:
                raise ParseError("不支持的网卡速率单位")
            fields["speed_mbps"] = _integer(speed[1])
        elif key == "Duplex":
            if value == "Unknown! (255)" or value == "Unknown!":
                continue
            if value not in {"Full", "Half"}:
                raise ParseError("不支持的双工状态")
            fields["duplex"] = value.lower()
        else:
            if value not in {"yes", "no"}:
                raise ParseError("不支持的链路状态")
            fields["link_state"] = "up" if value == "yes" else "down"
    if "Link detected" not in recognized:
        raise ParseError("缺少链路状态")
    return [("NicMetric", fields)]


def _cpu_times(line: str) -> list[int]:
    parts = line.split()
    if not parts or parts[0] != "cpu" or not 4 <= len(parts) - 1 <= 10:
        raise ParseError("CPU时间字段格式无效")
    values = [_integer(part) for part in parts[1:]]
    while len(values) < 8:
        values.append(0)
    return values


def parse_proc_stat(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    marker = "__SMARTOPS_CPU_SPLIT__"
    if marker not in lines or len(lines) < 4:
        raise ParseError("CPU采样输出不完整")
    marker_index = lines.index(marker)
    load_parts = lines[0].split()
    if len(load_parts) < 4 or "/" not in load_parts[3]:
        raise ParseError("负载格式无效")
    before = lines[1:marker_index]
    after = lines[marker_index + 1 :]
    first_cpu = next((line for line in before if line.split()[:1] == ["cpu"]), None)
    second_cpu = next((line for line in after if line.split()[:1] == ["cpu"]), None)
    if first_cpu is None or second_cpu is None:
        raise ParseError("缺少CPU汇总行")
    core_count = sum(
        1
        for line in before
        if line.split() and re.fullmatch(r"cpu[0-9]+", line.split()[0])
    )
    if core_count <= 0:
        raise ParseError("缺少CPU核心明细行")
    runnable_text, _ = load_parts[3].split("/", 1)
    procs_running = _integer(runnable_text)
    procs_blocked = 0
    for line in before:
        parts = line.split()
        if len(parts) == 2 and parts[0] == "procs_running":
            procs_running = _integer(parts[1])
        elif len(parts) == 2 and parts[0] == "procs_blocked":
            procs_blocked = _integer(parts[1])
    start = _cpu_times(first_cpu)
    end = _cpu_times(second_cpu)
    width = min(len(start), len(end), 8)
    deltas = [end[index] - start[index] for index in range(width)]
    if any(delta < 0 for delta in deltas):
        raise ParseError("CPU时间计数回退")
    total = sum(deltas)
    if total <= 0:
        raise ParseError("CPU采样间隔无有效时间增量")
    quantum = Decimal("0.01")

    def pct(*indexes: int) -> Decimal:
        ticks = sum(deltas[index] for index in indexes if index < len(deltas))
        return (Decimal(ticks) * Decimal(100) / Decimal(total)).quantize(
            quantum, rounding=ROUND_HALF_UP
        )

    full_end = _cpu_times(second_cpu)
    fields: dict[str, Any] = {
        "cpu_cores": core_count,
        "user_pct": pct(0, 1),
        "sys_pct": pct(2),
        "iowait_pct": pct(4),
        "idle_pct": pct(3),
        "irq_pct": pct(5),
        "softirq_pct": pct(6),
        "steal_pct": pct(7),
        "load1": _number(load_parts[0]),
        "load5": _number(load_parts[1]),
        "load15": _number(load_parts[2]),
        "procs_running": procs_running,
        "procs_blocked": procs_blocked,
        "user_ticks": full_end[0],
        "nice_ticks": full_end[1],
        "system_ticks": full_end[2],
        "idle_ticks": full_end[3],
        "iowait_ticks": full_end[4],
        "irq_ticks": full_end[5],
        "softirq_ticks": full_end[6],
        "steal_ticks": full_end[7],
    }
    if len(full_end) > 8:
        fields["guest_ticks"] = full_end[8]
    if len(full_end) > 9:
        fields["guest_nice_ticks"] = full_end[9]
    return [("CpuMetric", fields)]


def parse_nic_auto(output: str) -> list[MetricRecord]:
    lines = _lines(output)
    records: list[MetricRecord] = []
    seen: set[str] = set()
    iface: str | None = None
    values: list[str] = []

    def flush() -> None:
        nonlocal iface, values
        if iface is None:
            return
        if len(values) != 9:
            raise ParseError("网卡自动采集字段数量无效")
        link_state = values[0]
        if link_state not in {"up", "down", "unknown"}:
            raise ParseError("不支持的网卡链路状态")
        numbers = [_integer(value) for value in values[1:]]
        virtual_prefixes = (
            "lo",
            "tap",
            "veth",
            "ifb",
            "ovs-system",
            "docker",
            "virbr",
            "cni",
            "flannel",
            "cali",
            "kube",
        )
        if not iface.startswith(virtual_prefixes):
            records.append(
                (
                    "NicMetric",
                    {
                        "iface": iface,
                        "link_state": link_state,
                        "rx_bytes": numbers[0],
                        "tx_bytes": numbers[1],
                        "rx_packets": numbers[2],
                        "tx_packets": numbers[3],
                        "rx_errors": numbers[4],
                        "tx_errors": numbers[5],
                        "rx_dropped": numbers[6],
                        "tx_dropped": numbers[7],
                    },
                )
            )
        iface = None
        values = []

    for line in lines:
        if line.startswith("#IFACE "):
            flush()
            iface = line[len("#IFACE ") :].strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", iface):
                raise ParseError("网卡名称无效")
            if iface in seen:
                raise ParseError("网卡名称重复")
            seen.add(iface)
        else:
            if iface is None:
                raise ParseError("不支持的网卡自动采集格式")
            values.append(line)
    flush()
    return records


IPMI_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("memory", ("memory", "dimm", "ecc")),
    ("power", ("power supply", "psu", "ac lost", "voltage", "battery", "power unit")),
    ("thermal", ("temperature", "thermal", "fan", "overheat", "cooling")),
    ("cpu", ("processor", "cpu", "catastrophic", "i/o timeout")),
    ("storage", ("drive", "disk", "raid", "slot", "sata", "sas", "nvme", "media", "predictive")),
    ("network", ("nic", "network", "link")),
)


def _ipmi_category(text: str) -> str:
    for category, keywords in IPMI_CATEGORY_RULES:
        if any(keyword in text for keyword in keywords):
            return category
    return "other"


def _ipmi_severity(text: str) -> str:
    if any(
        keyword in text
        for keyword in (
            "uncorrectable",
            "critical",
            "fatal",
            "ac lost",
            "over temperature",
            "machine check",
            "catastrophic",
        )
    ):
        return "P0"
    if any(
        keyword in text
        for keyword in (
            "failure",
            "failed",
            "fault",
            "error",
            "degraded",
            "predictive",
            "disable",
            "removed",
        )
    ):
        return "P1"
    if any(keyword in text for keyword in ("correctable", "warning", "threshold", "non-critical")):
        return "P2"
    return "P3"


def parse_ipmi_sel(output: str) -> list[MetricRecord]:
    if not isinstance(output, str) or not output.strip():
        raise ParseError("输出为空或不是文本")
    lowered = output.lower()
    if "sel has no entries" in lowered or "sel is empty" in lowered:
        return []
    records: list[MetricRecord] = []
    seen_ids: set[str] = set()
    for line in _lines(output):
        if line.startswith("ID |") or set(line) <= {"-", "|", " "}:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 5:
            raise ParseError("不支持的IPMI SEL行格式")
        record_id, event_date, event_time, sensor, event_type = parts[:5]
        direction = parts[5] if len(parts) > 5 else ""
        if not re.fullmatch(r"[A-Za-z0-9]{1,32}", record_id) or record_id in seen_ids:
            raise ParseError("IPMI SEL记录编号无效或重复")
        if not event_date or not sensor or not event_type:
            raise ParseError("IPMI SEL字段缺失")
        seen_ids.add(record_id)
        time_text = f"{event_date} {event_time}".strip()
        if len(time_text) > 64 or len(sensor) > 128 or len(event_type) > 128:
            raise ParseError("IPMI SEL字段超出长度")
        if len(direction) > 32:
            raise ParseError("IPMI SEL方向字段超出长度")
        combined = f"{sensor} {event_type} {direction}".lower()
        records.append(
            (
                "IpmiEvent",
                {
                    "record_id": record_id,
                    "event_time_text": time_text,
                    "event_time": parse_event_time_text(time_text),
                    "sensor": sensor,
                    "event_type": event_type,
                    "direction": direction,
                    "category": _ipmi_category(combined),
                    "severity": _ipmi_severity(combined),
                    "raw_line": line,
                    "fingerprint": hashlib.sha256(
                        f"{record_id}|{time_text}|{sensor}|{event_type}|{direction}".encode()
                    ).hexdigest(),
                },
            )
        )
    return records


KERNEL_RISK_RULES: tuple[
    tuple[str, str, str, tuple[str, ...]], ...
] = (
    (
        "MCE_EVENT",
        "MCE",
        "P0",
        ("machine check", "mce:", "mce ", "hardware error"),
    ),
    (
        "KERNEL_PANIC_EVENT",
        "KERNEL",
        "P0",
        (
            "kernel panic",
            "general protection fault",
            "kernel oops",
            "bug: unable to handle",
            "oops:",
        ),
    ),
    (
        "CPU_LOCKUP_EVENT",
        "CPU",
        "P0",
        (
            "soft lockup",
            "hard lockup",
            "watchdog: bug",
            "cpu stuck",
            "hung task",
            "blocked for more than",
        ),
    ),
    (
        "OOM_EVENT",
        "OOM",
        "P0",
        ("out of memory", "oom-kill", "oom killer", "killed process"),
    ),
    (
        "EDAC_UE_EVENT",
        "EDAC",
        "P0",
        ("uncorrectable ecc", "uncorrected error", "ue_count", "uncorrectable error"),
    ),
    (
        "EDAC_CE_EVENT",
        "EDAC",
        "P2",
        ("edac", "ecc error", "ce_count", "corrected ecc"),
    ),
    (
        "EXT4_EVENT",
        "EXT4",
        "P1",
        (
            "ext4-fs error",
            "ext4-fs warning",
            "xfs error",
            "xfs corruption",
            "remounting filesystem read-only",
            "filesystem error",
            "metadata i/o error",
        ),
    ),
    (
        "IO_ERROR_EVENT",
        "IO_ERROR",
        "P1",
        (
            "i/o error",
            "buffer i/o error",
            "blk_update_request",
            "critical medium error",
        ),
    ),
    (
        "STORAGE_EVENT",
        "STORAGE",
        "P1",
        (
            "sense key",
            "medium error",
            "scsi error",
            "ata bus error",
            "ata link is down",
            "nvme error",
            "nvme timeout",
            "nvme reset",
        ),
    ),
    (
        "RAID_EVENT",
        "RAID",
        "P1",
        ("megaraid", "mpt3sas", "md/raid", "raid array", "raid controller"),
    ),
    (
        "NIC_EVENT",
        "NIC",
        "P2",
        (
            "link is down",
            "nic link",
            "ixgbe",
            "igb",
            "i40e",
            "e1000",
            "bnx2",
            "mlx",
            "tx timeout",
            "netdev watchdog",
        ),
    ),
    (
        "PCIE_EVENT",
        "PCI",
        "P1",
        ("pcie", "pci aer", "aer:", "pci error", "pci bus error"),
    ),
    (
        "THERMAL_EVENT",
        "THERMAL",
        "P1",
        ("thermal", "temperature above threshold", "overheat", "critical temperature"),
    ),
    (
        "MEMORY_EVENT",
        "MEMORY",
        "P2",
        (
            "memory failure",
            "dimm",
            "row hammer",
            "bad page",
            "page allocation failure",
        ),
    ),
    (
        "USB_EVENT",
        "USB",
        "P2",
        ("usb ", "xhci", "ehci", "over-current"),
    ),
)

KERNEL_RISK_CATALOG: dict[str, dict[str, str]] = {
    "MCE_EVENT": {
        "category": "MCE",
        "title": "CPU 硬件机器检查异常",
        "impact": "CPU、内存或总线检测到硬件级错误，可能导致宕机、重启或数据损坏",
        "advice": "核对 BMC SEL 与内存/CPU 硬件日志，保存厂商诊断信息并安排停机检修",
    },
    "KERNEL_PANIC_EVENT": {
        "category": "KERNEL",
        "title": "内核崩溃或严重异常",
        "impact": "内核发生 panic/oops，系统可能已重启或部分功能不可用",
        "advice": "保存崩溃堆栈，检查最近内核与驱动变更及硬件状态，必要时回退内核版本",
    },
    "CPU_LOCKUP_EVENT": {
        "category": "CPU",
        "title": "CPU 锁死或任务阻塞",
        "impact": "CPU 长时间无法调度或任务卡死，业务表现为无响应",
        "advice": "检查 CPU 占用、IO 等待与驱动问题，采集进程堆栈并评估是否需要重启",
    },
    "OOM_EVENT": {
        "category": "OOM",
        "title": "内存耗尽触发 OOM 终止",
        "impact": "内核强制终止进程，业务可能中断或出现数据异常",
        "advice": "检查内存占用与泄漏，补充内存或调整关键服务的内存限制",
    },
    "EDAC_UE_EVENT": {
        "category": "EDAC",
        "title": "内存不可纠正错误",
        "impact": "内存发生不可纠正 ECC 错误，可能导致数据损坏或系统宕机",
        "advice": "定位故障内存条或通道并更换，保留 EDAC 与 BMC SEL 记录",
    },
    "EDAC_CE_EVENT": {
        "category": "EDAC",
        "title": "内存可纠正错误",
        "impact": "内存出现可纠正 ECC 错误，持续增长可能演变为不可纠正错误",
        "advice": "关注错误计数增长趋势，检查内存接触与健康状态",
    },
    "EXT4_EVENT": {
        "category": "EXT4",
        "title": "文件系统错误或只读保护",
        "impact": "文件系统检测到错误并可能已切换只读，业务写入会失败",
        "advice": "检查挂载状态与磁盘健康，备份重要数据后在维护窗口执行文件系统校验",
    },
    "IO_ERROR_EVENT": {
        "category": "IO_ERROR",
        "title": "磁盘 IO 错误",
        "impact": "块设备读写失败，可能造成数据丢失或业务异常",
        "advice": "检查磁盘 SMART、RAID 状态与内核存储日志，必要时更换磁盘",
    },
    "STORAGE_EVENT": {
        "category": "STORAGE",
        "title": "存储设备异常",
        "impact": "SCSI/NVMe/ATA 设备出现错误或超时，读写可能失败",
        "advice": "检查硬盘健康、线缆与控制器状态，确认阵列是否降级",
    },
    "RAID_EVENT": {
        "category": "RAID",
        "title": "RAID 控制器或阵列异常",
        "impact": "RAID 控制器或阵列报错，可能导致阵列降级或数据不可用",
        "advice": "检查 RAID 控制器与物理盘状态，确认阵列一致性并安排更换故障盘",
    },
    "NIC_EVENT": {
        "category": "NIC",
        "title": "网卡链路或驱动异常",
        "impact": "网络链路断开或网卡报错，业务通信可能中断或丢包",
        "advice": "检查网线、交换机端口与网卡驱动状态，确认链路恢复",
    },
    "PCIE_EVENT": {
        "category": "PCI",
        "title": "PCIe 设备错误",
        "impact": "PCIe 总线或设备上报错误，可能导致设备通信失败",
        "advice": "检查对应 PCIe 设备与插槽，采集 lspci 与 AER 日志",
    },
    "THERMAL_EVENT": {
        "category": "THERMAL",
        "title": "温度或散热异常",
        "impact": "设备温度超过阈值，可能触发降频或保护性关机",
        "advice": "检查风扇、机房温度与散热通道，确认温度回落",
    },
    "MEMORY_EVENT": {
        "category": "MEMORY",
        "title": "内存分配或页错误",
        "impact": "内核内存分配失败或页面异常，可能引起进程失败",
        "advice": "检查可用内存、内存压力与内核日志",
    },
    "USB_EVENT": {
        "category": "USB",
        "title": "USB 设备异常",
        "impact": "USB 设备通信错误或过流，可能导致外设断开",
        "advice": "检查 USB 外设与供电，确认是否影响业务设备",
    },
}


def _kernel_classification(
    message: str, level: str | None
) -> tuple[str, str, str] | None:
    """只保留对系统运行有风险的内核日志；普通内核信息不落库。"""
    text = message.lower()
    for code, category, default_severity, keywords in KERNEL_RISK_RULES:
        if not any(keyword in text for keyword in keywords):
            continue
        severity = default_severity
        if code == "EXT4_EVENT" and (
            "remounting filesystem read-only" in text or "read-only" in text
        ):
            severity = "P0"
        if level in {"emerg", "alert", "crit"} and severity in {"P1", "P2"}:
            severity = "P0"
        return category, severity, code
    return None


def parse_dmesg(output: str) -> list[MetricRecord]:
    if isinstance(output, str) and not output.strip():
        return []
    records: list[MetricRecord] = []
    levels = ("emerg", "alert", "crit", "err", "warning", "notice", "info", "debug")
    for line in _lines(output):
        match = re.fullmatch(
            r"(?:<([0-9]+)>)?\[\s*([0-9]+(?:\.[0-9]{1,6})?)\]\s*(.+)", line
        )
        if match is None:
            raise ParseError("仅支持带启动相对秒数的dmesg文本")
        level: str | None = None
        if match[1] is not None:
            priority = _integer(match[1])
            if priority > 191:
                raise ParseError("syslog优先级无效")
            level = levels[priority % 8]
        classified = _kernel_classification(match[3], level)
        if classified is None:
            continue
        category, severity, code = classified
        fields: dict[str, Any] = {
            "monotonic_us": int(Decimal(match[2]) * 1000000),
            "raw_line": line,
            "fingerprint": hashlib.sha256(match[3].encode()).hexdigest(),
            "occurrence_count": 1,
            "category": category,
            "severity": severity,
            "normalized_code": code,
        }
        if level is not None:
            priority = _integer(match[1])
            fields["level"] = level
            fields["facility"] = str(priority // 8)
        records.append(("KernelEvent", fields))
    return records


def _mapping(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ParseError("应为JSON对象")
    return value


def _table(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ParseError("应为JSON对象数组")
    return [_mapping(row) for row in value]


def _copy(data: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for source, target in names.items():
        if source in data and data[source] not in (None, "", "N/A", "-", "Unknown"):
            if not isinstance(data[source], str):
                raise ParseError(f"文本字段格式错误: {source}")
            fields[target] = data[source]
    return fields


def _unique_json(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ParseError("JSON字段重复")
        result[key] = value
    return result


def _parse_storcli_like(output: str, tool: str) -> list[MetricRecord]:
    _lines(output)
    try:
        root = _mapping(json.loads(output, object_pairs_hook=_unique_json))
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ParseError(f"无效{tool} JSON") from exc
    controllers = _table(_required(root, "Controllers"))
    records: list[MetricRecord] = []
    indexes: set[int] = set()
    for entry in controllers:
        command = _mapping(_required(entry, "Command Status"))
        if _required(command, "Status") != "Success":
            raise ParseError("storcli命令未成功")
        index = _integer(_required(command, "Controller"))
        if index in indexes:
            raise ParseError("控制器编号重复")
        indexes.add(index)
        data = _mapping(_required(entry, "Response Data"))
        basics = _mapping(data.get("Basics", data))
        fields = _copy(basics, {"Model": "model", "Serial Number": "serial"})
        if not fields:
            raise ParseError("不支持的storcli控制器格式")
        if "Controller" in basics and _integer(basics["Controller"]) != index:
            raise ParseError("控制器编号冲突")
        fields.update({"tool": tool, "controller_index": index})
        version = _mapping(data.get("Version", {}))
        fields.update(
            _copy(
                version,
                {
                    "Firmware Version": "firmware_version",
                    "Driver Version": "driver_version",
                },
            )
        )
        status = _mapping(data.get("Status", {}))
        fields.update(
            _copy(
                status, {"Controller Status": "status", "BBU Status": "battery_state"}
            )
        )
        vds: list[MetricRecord] = []
        pds: list[MetricRecord] = []
        vd_ids: set[int] = set()
        pd_ids: set[int] = set()
        for row in _table(data.get("VD LIST", [])):
            identity = re.fullmatch(r"[0-9]+/([0-9]+)", str(_required(row, "DG/VD")))
            if identity is None:
                raise ParseError("无效DG/VD")
            vd_id = int(identity[1])
            if vd_id in vd_ids:
                raise ParseError("虚拟盘编号重复")
            vd_ids.add(vd_id)
            vd = _copy(
                row,
                {
                    "TYPE": "raid_level",
                    "State": "state",
                    "Name": "name",
                    "Cache": "cache_policy",
                },
            )
            vd.update(
                {
                    "vd_id": vd_id,
                    "capacity_gb": _capacity(_required(row, "Size"), "GiB", "storcli"),
                }
            )
            vds.append(("RaidVd", vd))
        for row in _table(data.get("PD LIST", [])):
            pd_id = _integer(_required(row, "DID"))
            if pd_id in pd_ids:
                raise ParseError("物理盘编号重复")
            pd_ids.add(pd_id)
            slot = re.fullmatch(r"([0-9]+|-):([0-9]+)", str(_required(row, "EID:Slt")))
            if slot is None:
                raise ParseError("无效EID:Slt")
            pd = _copy(row, {"State": "state", "Model": "model", "Med": "media_type"})
            pd.update(
                {
                    "pd_id": pd_id,
                    "slot_id": int(slot[2]),
                    "capacity_gb": _capacity(_required(row, "Size"), "GiB", "storcli"),
                }
            )
            if slot[1] != "-":
                pd["enclosure_id"] = int(slot[1])
            pds.append(("RaidPd", pd))
        for key, child, count_field in (
            ("VD LIST", vds, "vd_count"),
            ("PD LIST", pds, "pd_count"),
        ):
            if key in data:
                fields[count_field] = len(child)
        fields["virtual_disks"] = vds
        fields["physical_disks"] = pds
        records.append(("RaidController", fields))
    return records


def parse_storcli(output: str) -> list[MetricRecord]:
    return _parse_storcli_like(output, "storcli")


def parse_perccli64(output: str) -> list[MetricRecord]:
    return _parse_storcli_like(output, "perccli64")


_MVCLI_TITLES = {
    "Virtual Disk Information": "vd",
    "Physical Disk Information": "pd",
    "Adapter Information": "hba",
}


def _mvcli_header(line: str) -> tuple[str, int | None] | None:
    match = re.fullmatch(
        r"(?:Adapter\s+([0-9]+)\s+--\s+)?"
        r"(Virtual Disk Information|Physical Disk Information|Adapter Information)",
        line,
    )
    if match is None:
        return None
    return _MVCLI_TITLES[match[2]], int(match[1]) if match[1] is not None else None


def _mvcli_id(data: dict[str, str], names: tuple[str, ...]) -> int:
    present = [name for name in names if name in data]
    if not present:
        raise ParseError(f"缺少必需字段: {names[0]}")
    values = [_integer(data[name]) for name in present]
    if len(set(values)) != 1:
        raise ParseError("mvcli编号字段冲突")
    return values[0]


def _mvcli_has_data(data: dict[str, str]) -> bool:
    return any(key != "adapter" for key in data)


def parse_mvcli(
    output: str, *, controller_index: int | None = None
) -> list[MetricRecord]:
    sections: list[tuple[str, dict[str, str]]] = []
    kind: str | None = None
    section_adapter: int | None = None
    current: dict[str, str] = {}
    for line in _lines(output):
        header = _mvcli_header(line)
        if header is not None:
            if kind and _mvcli_has_data(current):
                sections.append((kind, current))
            kind, section_adapter = header
            current = (
                {"adapter": str(section_adapter)} if section_adapter is not None else {}
            )
            continue
        if set(line) in ({"-"}, {"="}):
            continue
        if line.startswith("Total # of "):
            if kind and _mvcli_has_data(current):
                sections.append((kind, current))
            current = (
                {"adapter": str(section_adapter)} if section_adapter is not None else {}
            )
            continue
        if kind is None or ":" not in line:
            raise ParseError("不支持的mvcli文本格式")
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key in current:
            if key == "adapter" and value == current["adapter"]:
                continue
            if key not in {"adapter", "id", "pd id", "vd id"}:
                raise ParseError("mvcli字段重复")
            carry = current.get(
                "adapter", str(section_adapter) if section_adapter is not None else None
            )
            sections.append((kind, current))
            current = (
                {"adapter": carry} if carry is not None and key != "adapter" else {}
            )
        current[key] = value
    if kind and _mvcli_has_data(current):
        sections.append((kind, current))
    if not sections:
        raise ParseError("缺少mvcli数据")
    groups: dict[int, dict[str, Any]] = {}
    seen: dict[int, set[str]] = {}
    for section, data in sections:
        explicit = data.get("adapter")
        if explicit is None and section == "hba":
            explicit = data.get("id")
        if explicit is None and controller_index is None:
            raise ParseError("mvcli未提供控制器编号，需传入已核实的controller_index")
        index = _integer(explicit if explicit is not None else controller_index)
        if controller_index is not None and index != _integer(controller_index):
            raise ParseError("mvcli控制器编号冲突")
        seen.setdefault(index, set()).add(section)
        fields = groups.setdefault(
            index,
            {
                "tool": "mvcli",
                "controller_index": index,
                "virtual_disks": [],
                "physical_disks": [],
            },
        )
        if section == "hba":
            fields.update(
                _copy(
                    data,
                    {
                        "model": "model",
                        "serial": "serial",
                        "serial number": "serial",
                        "firmware version": "firmware_version",
                        "firmware": "firmware_version",
                        "driver version": "driver_version",
                        "status": "status",
                    },
                )
            )
            continue
        if section == "vd":
            child = _copy(
                data,
                {
                    "name": "name",
                    "status": "state",
                    "state": "state",
                    "raid mode": "raid_level",
                    "raid level": "raid_level",
                    "cache mode": "cache_policy",
                },
            )
            child["vd_id"] = _mvcli_id(data, ("vd id", "id"))
            target, model, identity = "virtual_disks", "RaidVd", "vd_id"
        else:
            child = _copy(
                data,
                {
                    "model": "model",
                    "serial": "serial",
                    "serial number": "serial",
                    "status": "state",
                    "state": "state",
                    "media type": "media_type",
                    "firmware version": "firmware",
                    "firmware": "firmware",
                },
            )
            child["pd_id"] = _mvcli_id(data, ("pd id",))
            target, model, identity = "physical_disks", "RaidPd", "pd_id"
        child["capacity_gb"] = _capacity(_required(data, "size"), "GiB")
        if any(previous[1][identity] == child[identity] for previous in fields[target]):
            raise ParseError("mvcli磁盘编号重复")
        fields[target].append((model, child))
    for index, fields in groups.items():
        if "vd" in seen[index]:
            fields["vd_count"] = len(fields["virtual_disks"])
        if "pd" in seen[index]:
            fields["pd_count"] = len(fields["physical_disks"])
    return [("RaidController", fields) for fields in groups.values()]


CRITICAL_SERVICE_NAMES = frozenset(
    {
        "sshd.service",
        "ssh.service",
        "systemd-journald.service",
        "systemd-logind.service",
        "systemd-udevd.service",
        "systemd-networkd.service",
        "NetworkManager.service",
        "network.service",
        "firewalld.service",
        "docker.service",
        "containerd.service",
        "kubelet.service",
        "mariadb.service",
        "mariadb-monitor.service",
        "mysqld.service",
        "mysql.service",
        "postgresql.service",
        "redis.service",
        "redis-server.service",
        "nginx.service",
        "httpd.service",
        "auditd.service",
        "crond.service",
        "cron.service",
        "rsyslog.service",
        "chronyd.service",
        "chrony.service",
        "mdmonitor.service",
        "keepalived.service",
        "haproxy.service",
    }
)


def parse_systemctl(output: str) -> list[MetricRecord]:
    _lines(output)
    records: list[MetricRecord] = []
    names: set[str] = set()
    for block in re.split(r"\n\s*\n", output.strip()):
        data = _pairs(_lines(block), "=")
        name = _required(data, "Id")
        if not re.fullmatch(r"[A-Za-z0-9_.@:\\-]+\.service", name) or name in names:
            raise ParseError("服务名称无效或重复")
        names.add(name)
        fields = _copy(
            data,
            {
                "Id": "service_name",
                "Description": "display_name",
                "ActiveState": "active_state",
                "SubState": "sub_state",
                "UnitFileState": "enabled_state",
                "StatusText": "status_text",
                "ExecMainStartTimestamp": "exec_start",
            },
        )
        _required(data, "ActiveState")
        for source, target in (
            ("MainPID", "main_pid"),
            ("NRestarts", "restart_count"),
            ("MemoryCurrent", "memory_bytes"),
            ("CPUUsageNSec", "cpu_usage_nsec"),
        ):
            if source in data:
                value = data[source]
                if value in {"", "[not set]", "infinity", "18446744073709551615"}:
                    continue
                fields[target] = _integer(value)
        if name in CRITICAL_SERVICE_NAMES:
            fields["is_critical"] = True
        records.append(("ServiceStatus", fields))
    return records


def _journal_event_time(line: str) -> datetime | None:
    iso_match = re.match(
        r"^(20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2}))\s",
        line,
    )
    if iso_match:
        raw = iso_match.group(1).replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    short_match = re.match(
        r"^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s", line
    )
    if short_match:
        now = datetime.now(UTC)
        try:
            parsed = datetime.strptime(
                f"{now.year} {short_match.group(1)}", "%Y %b %d %H:%M:%S"
            ).replace(tzinfo=UTC)
        except ValueError:
            return None
        if parsed > now + timedelta(days=1):
            try:
                parsed = parsed.replace(year=parsed.year - 1)
            except ValueError:
                return None
        return parsed
    return None


def parse_log_events(output: str) -> list[MetricRecord]:
    if not isinstance(output, str) or not output.strip():
        return []
    records: list[MetricRecord] = []
    kernel_pattern = re.compile(r"\bkernel(?:\[\d+\])?:\s*(.+)$")
    for line in _lines(output):
        if line.startswith("-- ") or line.startswith("Hint:"):
            continue
        match = kernel_pattern.search(line)
        if match is None:
            # 系统错误日志中混有大量非内核用户态日志，只保留内核风险日志
            continue
        message = match.group(1).strip()
        classified = _kernel_classification(message, None)
        if classified is None:
            continue
        category, severity, code = classified
        fields: dict[str, Any] = {
            "monotonic_us": 0,
            "raw_line": line,
            "fingerprint": hashlib.sha256(message.encode()).hexdigest(),
            "occurrence_count": 1,
            "category": category,
            "severity": severity,
            "normalized_code": code,
            "facility": "kernel",
        }
        event_time = _journal_event_time(line)
        if event_time is not None:
            fields["event_time"] = event_time
            fields["first_seen_at"] = event_time
            fields["last_seen_at"] = event_time
        records.append(("KernelEvent", fields))
    return records


PARSERS: dict[str, Callable[[str], list[MetricRecord]]] = {
    "log_events": parse_log_events,
    "lscpu": parse_lscpu,
    "proc_stat": parse_proc_stat,
    "free -m": parse_free,
    "df -h": parse_df,
    "iostat": parse_iostat,
    "ethtool": parse_ethtool,
    "nic_auto": parse_nic_auto,
    "ipmi_sel": parse_ipmi_sel,
    "dmesg": parse_dmesg,
    "storcli": parse_storcli,
    "perccli64": parse_perccli64,
    "mvcli": parse_mvcli,
    "systemctl": parse_systemctl,
}


def parse_output(command_key: str, output: str) -> list[MetricRecord]:
    parser = PARSERS.get(command_key)
    if parser is None:
        raise ParseError("不支持的解析命令键")
    return parser(output)
