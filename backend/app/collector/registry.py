import re
from dataclasses import dataclass

from app.collector.config import Settings

VERSION = "1.4.0"


@dataclass(frozen=True)
class Command:
    key: str
    text: str
    category: str
    parser: str = ""
    label: str = ""
    exclude_keywords: tuple[str, ...] = ()


def commands(settings: Settings) -> tuple[Command, ...]:
    result = [
        Command("lscpu", "lscpu", "cpu"),
        Command(
            "proc_stat",
            "sh -c 'cat /proc/loadavg /proc/stat; echo __SMARTOPS_CPU_SPLIT__; sleep 1; head -n 1 /proc/stat'",
            "cpu",
        ),
        Command("free -m", "free -m", "memory"),
        Command("df -h", "df -hP", "filesystem"),
        Command("iostat", "iostat -dxk", "disk"),
        Command("dmesg", "dmesg -l err,crit", "kernel"),
        Command(
            "systemctl",
            "systemctl list-units --type=service --all --no-pager --no-legend --plain",
            "services",
        ),
    ]
    for interface in settings.interfaces:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", interface):
            raise ValueError("网卡名称无效")
        result.append(
            Command(f"ethtool:{interface}", f"ethtool {interface}", "network")
        )
    result.append(
        Command(
            "nic_auto",
            "sh -c 'for i in /sys/class/net/*; do if [ -d \"$i\" ]; then n=${i##*/}; echo \"#IFACE $n\"; cat $i/operstate $i/statistics/rx_bytes $i/statistics/tx_bytes $i/statistics/rx_packets $i/statistics/tx_packets $i/statistics/rx_errors $i/statistics/tx_errors $i/statistics/rx_dropped $i/statistics/tx_dropped; fi; done'",
            "network",
        )
    )
    result.append(
        Command(
            "memory_edac",
            "sh -c 'found=0; for f in /sys/devices/system/edac/mc/mc*/ce_count /sys/devices/system/edac/mc/mc*/ue_count; do if [ -f \"$f\" ]; then echo \"$f $(cat $f)\"; found=1; fi; done; if [ \"$found\" = \"0\" ]; then echo EDAC_NOT_AVAILABLE; fi'",
            "hardware",
            "raw",
            "内存健康检查",
        )
    )
    result.append(
        Command(
            "smart_health",
            "sh -c 'for d in /dev/sd? /dev/nvme?n1; do if [ -b \"$d\" ]; then echo \"== $d ==\"; smartctl -H \"$d\"; fi; done'",
            "hardware",
            "raw",
            "磁盘健康检查",
        )
    )
    result.append(
        Command(
            "journal_err",
            "journalctl -p err -b --no-pager -n 200 -o short-iso",
            "kernel",
            "log_events",
            "系统错误日志",
        )
    )
    result.append(Command("ipmi_sel", "ipmitool sel elist", "ipmi"))
    for tool in settings.raid_tools:
        if tool == "storcli":
            result.append(
                Command("storcli", "storcli /call show all J", "raid")
            )
        elif tool == "perccli64":
            result.append(
                Command("perccli64", "perccli64 /call show all J", "raid")
            )
        elif tool == "mvcli":
            result.append(Command("mvcli", "mvcli info -o pd", "raid"))
        else:
            raise ValueError("不支持的RAID工具")
    if len({item.key for item in result}) != len(result):
        raise ValueError("白名单采集项重复")
    return tuple(result)
