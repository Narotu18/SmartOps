from datetime import UTC, datetime, timedelta, timezone

# 平台展示时区为 UTC+8；BMC SEL 等无时区时间文本按该时区解释后统一转 UTC 存储
PLATFORM_TZ = timezone(timedelta(hours=8))

RETENTION_UNITS: dict[str, int] = {
    "minute": 1,
    "hour": 60,
    "day": 1440,
    "week": 10080,
    "month": 43200,
}
RETENTION_UNIT_LABELS: dict[str, str] = {
    "minute": "分钟",
    "hour": "小时",
    "day": "天",
    "week": "周",
    "month": "月",
}
DEFAULT_IPMI_RETENTION_VALUE = 1
DEFAULT_IPMI_RETENTION_UNIT = "day"
DEFAULT_KERNEL_RETENTION_VALUE = 7
DEFAULT_KERNEL_RETENTION_UNIT = "day"


def retention_minutes(value: int, unit: str) -> int:
    if unit not in RETENTION_UNITS:
        raise ValueError("不支持的事件保留时间单位")
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError("事件保留时间必须为正整数")
    return value * RETENTION_UNITS[unit]


def retention_delta(value: int, unit: str) -> timedelta:
    return timedelta(minutes=retention_minutes(value, unit))


def retention_cutoff(value: int, unit: str, now: datetime) -> datetime:
    return now - retention_delta(value, unit)


def parse_event_time_text(text: str | None) -> datetime | None:
    if not text:
        return None
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            naive = datetime.strptime(str(text).strip(), fmt)
        except (ValueError, TypeError):
            continue
        return naive.replace(tzinfo=PLATFORM_TZ).astimezone(UTC)
    return None
