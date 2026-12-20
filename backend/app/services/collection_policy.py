import shlex
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.collector.config import load_settings
from app.collector.registry import Command, commands
from app.crud import collection as crud
from app.models.assets import (
    Cluster,
    CollectCustomItem,
    CollectItemOverride,
    CollectPolicy,
    CollectRun,
    Node,
)
from app.schemas.collection import (
    BuiltinCollectItemWrite,
    CollectCatalogItem,
    CollectPolicyRead,
    CollectPolicyWrite,
    CollectPreview,
    CollectPreviewItem,
    CollectRunItemRead,
    CollectRunItemsRead,
    CustomCollectItemRead,
    CustomCollectItemWrite,
    TemplateAlertRule,
)
from app.services.assets import AssetError

BASE_META: dict[str, tuple[str, str]] = {
    "lscpu": ("CPU 基础信息", "读取 CPU 型号、在线核数与架构，用于节点基础信息展示"),
    "proc_stat": (
        "CPU 使用率与负载",
        "读取 /proc/stat 与 /proc/loadavg，采样 1 秒计算 CPU 使用率、负载与进程队列",
    ),
    "free -m": ("内存使用情况", "读取内存总量、可用量、使用率与 Swap 使用率"),
    "df -h": ("文件系统容量", "读取各挂载点容量、使用率与 inode 使用率"),
    "iostat": ("磁盘 IO", "读取磁盘读写 IOPS、吞吐、await 与 IO 繁忙度"),
    "dmesg": ("内核错误日志", "读取内核 err/crit 级别日志，用于内核事件记录与分类"),
    "systemctl": ("服务状态", "读取 systemd 服务列表及运行、子状态与启用状态"),
    "nic_auto": (
        "网卡自动发现与流量",
        "自动发现全部网卡并读取链路状态、累计收发流量、丢包与错误计数",
    ),
    "ipmi_sel": (
        "硬件告警日志（带外管理）",
        "读取服务器带外管理硬件事件日志并归类硬件告警",
    ),
    "memory_edac": (
        "内存健康检查",
        "读取内存可纠正与不可纠正错误计数；硬件不支持时跳过，不误报",
    ),
    "smart_health": (
        "磁盘健康检查",
        "对物理磁盘执行健康自检并保存检查结果",
    ),
    "journal_err": (
        "系统错误日志",
        "读取本次启动的系统错误日志并归类为事件",
    ),
}
DEFAULT_DISABLED_KEYS = frozenset(
    {"ipmi_sel", "memory_edac", "smart_health", "journal_err"}
)
EVENT_PARSERS = frozenset({"dmesg", "log_events", "ipmi_sel"})
EVENT_KEYS = frozenset({"dmesg", "journal_err", "ipmi_sel"})
EVENT_HEALTH_KEYS = frozenset({"smart_health", "memory_edac"})
CUSTOM_PARSERS = frozenset({"raw", "dmesg", "log_events", "ipmi_sel"})
SHELL_META_CHARS = frozenset(";&|><`$()\n\r\x00")
READONLY_EXECUTABLES = frozenset(
    {
        "lscpu",
        "free",
        "df",
        "iostat",
        "dmesg",
        "systemctl",
        "ethtool",
        "ipmitool",
        "smartctl",
        "journalctl",
        "cat",
        "head",
        "tail",
        "grep",
        "wc",
        "echo",
        "hostname",
        "uname",
        "uptime",
        "nproc",
        "lsblk",
        "lspci",
        "dmidecode",
        "sensors",
        "ss",
        "vmstat",
        "mpstat",
        "sar",
        "ls",
        "stat",
        "date",
        "md5sum",
        "sha256sum",
        "mvcli",
        "storcli",
        "perccli64",
    }
)
SYSTEMCTL_READONLY = frozenset(
    {
        "list-units",
        "list-unit-files",
        "list-timers",
        "list-sockets",
        "list-jobs",
        "list-dependencies",
        "status",
        "show",
        "is-active",
        "is-enabled",
        "is-failed",
        "cat",
        "help",
    }
)
IPMITOOL_READONLY = frozenset({"sel", "sdr", "sensor", "fru", "mc", "chassis"})
IPMITOOL_BLOCKED = frozenset(
    {
        "clear",
        "delete",
        "erase",
        "reset",
        "power",
        "cycle",
        "identify",
        "set",
        "add",
        "del",
        "write",
        "download",
        "restore",
        "shelve",
        "raw",
        "user",
        "lan",
        "sol",
        "bootparam",
    }
)
SMARTCTL_ALLOWED_FLAGS = frozenset(
    {"-h", "-a", "-x", "-i", "-l", "-j", "--health", "--all", "--xall", "--info", "--scan"}
)
SMARTCTL_BLOCKED_FLAGS = frozenset(
    {
        "-s",
        "--smart",
        "--set",
        "-t",
        "--test",
        "-o",
        "-n",
        "--saveauto",
        "--offlineauto",
        "--abort",
        "-X",
    }
)
ETHTOOL_BLOCKED_FLAGS = frozenset(
    {
        "-s",
        "--change",
        "-K",
        "-L",
        "--set-channels",
        "-A",
        "--pause",
        "-G",
        "--set-ring",
        "-C",
        "--coalesce",
        "-N",
        "--config-nfc",
        "-W",
        "--set-dump",
        "-E",
        "--change-eeprom",
        "--set-eee",
        "--set-priv-flags",
    }
)
JOURNALCTL_BLOCKED = frozenset(
    {
        "--rotate",
        "--flush",
        "--sync",
        "--relinquish-var",
        "--setup-keys",
        "--update-catalog",
        "--smart-relinquish-var",
    }
)
DMESG_BLOCKED_FLAGS = frozenset({"-c", "-C", "--clear", "--read-clear"})
RAID_TOOLS = frozenset({"mvcli", "storcli", "perccli64"})
RAID_BLOCKED_TOKENS = frozenset(
    {
        "set",
        "add",
        "delete",
        "del",
        "download",
        "flash",
        "update",
        "create",
        "write",
        "start",
        "stop",
        "reboot",
        "reset",
        "erase",
        "clear",
        "import",
        "restore",
    }
)
RAID_META: dict[str, tuple[str, str]] = {
    "storcli": ("RAID 控制器（storcli）", "读取 RAID 控制器、虚拟盘与物理盘健康状态"),
    "perccli64": ("RAID 控制器（perccli64）", "读取 RAID 控制器、虚拟盘与物理盘健康状态"),
    "mvcli": ("RAID 控制器（mvcli）", "读取 RAID 控制器与物理盘健康状态"),
}


def item_meta(key: str, category: str) -> tuple[str, str]:
    if key in BASE_META:
        return BASE_META[key]
    if key in RAID_META:
        return RAID_META[key]
    if key.startswith("ethtool:"):
        interface = key.split(":", 1)[1]
        return (
            f"网卡状态（{interface}）",
            f"读取网卡 {interface} 的链路状态、速率、收发流量与错误统计",
        )
    return (key, f"只读采集项（{category}）")


def custom_item_key(item_id: int) -> str:
    return f"custom:{item_id}"


def _filter_keywords(filters: Any) -> tuple[str, ...]:
    if not isinstance(filters, dict):
        return ()
    raw = filters.get("exclude_keywords")
    if not isinstance(raw, list):
        return ()
    result: list[str] = []
    for value in raw:
        item = str(value).strip()
        if item and item not in result:
            result.append(item)
    return tuple(result[:12])


def _stored_filters(exclude_keywords: list[str]) -> dict[str, Any] | None:
    cleaned = [item for item in exclude_keywords if item]
    return {"exclude_keywords": cleaned} if cleaned else None


def _custom_item_read(item: CollectCustomItem) -> CustomCollectItemRead:
    return CustomCollectItemRead(
        id=item.id,
        key=custom_item_key(item.id),
        name=item.name,
        category=item.category,
        description=item.description,
        command_text=item.command_text,
        parser_key=item.parser_key,
        default_enabled=item.default_enabled,
        exclude_keywords=list(_filter_keywords(item.filters_json)),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def list_custom_items(db: Session) -> list[CustomCollectItemRead]:
    rows = db.scalars(
        select(CollectCustomItem).order_by(CollectCustomItem.id)
    ).all()
    return [_custom_item_read(item) for item in rows]


def validate_command_text(command_text: str) -> str:
    """开发阶段放开命令白名单与管道限制，仅保留基础长度与可见字符校验。"""
    text = (command_text or "").strip()
    if not text or len(text) > 512:
        raise AssetError(422, "采集命令长度必须为 1 到 512 个字符")
    if any(ord(char) < 32 and char not in "\n\r\t" for char in text):
        raise AssetError(422, "采集命令不能包含不可见控制字符")
    return text


def _sync_item_enabled_to_policies(db: Session, key: str, enabled: bool) -> None:
    """采集项目录的启用/停用作为全局开关，同步写入全部模板的 items_json。"""
    for policy in crud.list_policies(db):
        items = dict(policy.items_json or {})
        if key in items and bool(items[key]) == bool(enabled):
            continue
        items[key] = bool(enabled)
        policy.items_json = items
        policy.version += 1


def catalog_default_map(db: Session) -> dict[str, bool]:
    return {item.key: item.default_enabled for item in _catalog_items(db)}


def create_custom_item(
    db: Session, data: CustomCollectItemWrite
) -> CustomCollectItemRead:
    command_text = validate_command_text(data.command_text)
    item = CollectCustomItem(
        name=data.name.strip(),
        category=data.category.strip(),
        description=data.description.strip(),
        command_text=command_text,
        parser_key=data.parser_key,
        default_enabled=bool(data.default_enabled),
        filters_json=_stored_filters(data.exclude_keywords),
    )
    try:
        db.add(item)
        db.flush()
        _sync_item_enabled_to_policies(
            db, custom_item_key(item.id), bool(data.default_enabled)
        )
        db.commit()
        db.refresh(item)
        return _custom_item_read(item)
    except Exception:
        db.rollback()
        raise


def update_custom_item(
    db: Session, item_id: int, data: CustomCollectItemWrite
) -> CustomCollectItemRead:
    item = db.get(CollectCustomItem, item_id)
    if item is None:
        raise AssetError(404, "自定义采集项不存在")
    command_text = validate_command_text(data.command_text)
    try:
        item.name = data.name.strip()
        item.category = data.category.strip()
        item.description = data.description.strip()
        item.command_text = command_text
        item.parser_key = data.parser_key
        item.default_enabled = bool(data.default_enabled)
        if getattr(data, "_exclude_keywords_provided", False):
            item.filters_json = _stored_filters(data.exclude_keywords)
        _sync_item_enabled_to_policies(
            db, custom_item_key(item.id), bool(data.default_enabled)
        )
        db.commit()
        db.refresh(item)
        return _custom_item_read(item)
    except Exception:
        db.rollback()
        raise


def delete_custom_item(db: Session, item_id: int) -> None:
    item = db.get(CollectCustomItem, item_id)
    if item is None:
        raise AssetError(404, "自定义采集项不存在")
    key = custom_item_key(item.id)
    try:
        for policy in crud.list_policies(db):
            items = dict(policy.items_json or {})
            overrides = dict(policy.command_overrides_json or {})
            rules = list(policy.alert_rules_json or [])
            changed = False
            if key in items:
                items.pop(key)
                changed = True
            if key in overrides:
                overrides.pop(key)
                changed = True
            kept_rules = [rule for rule in rules if rule.get("item_key") != key]
            if len(kept_rules) != len(rules):
                rules = kept_rules
                changed = True
            if changed:
                policy.items_json = items
                policy.command_overrides_json = overrides
                policy.alert_rules_json = rules
                policy.version += 1
        db.delete(item)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _custom_commands(db: Session) -> list[Command]:
    rows = db.scalars(
        select(CollectCustomItem).order_by(CollectCustomItem.id)
    ).all()
    return [
        Command(
            key=custom_item_key(item.id),
            text=item.command_text,
            category=item.category,
            parser=item.parser_key,
            label=item.name,
            exclude_keywords=_filter_keywords(item.filters_json),
        )
        for item in rows
    ]


def _builtin_overrides(db: Session) -> dict[str, CollectItemOverride]:
    rows = db.scalars(
        select(CollectItemOverride).order_by(CollectItemOverride.id)
    ).all()
    return {row.key: row for row in rows}


def _builtin_commands_map(settings: Any) -> dict[str, Command]:
    return {command.key: command for command in commands(settings)}


def update_builtin_item(
    db: Session, key: str, data: BuiltinCollectItemWrite
) -> CollectCatalogItem:
    settings = load_settings(db)
    builtin_map = _builtin_commands_map(settings)
    if key not in builtin_map:
        raise AssetError(404, "内置采集项不存在")
    row = db.scalar(
        select(CollectItemOverride).where(CollectItemOverride.key == key)
    )
    command_text = validate_command_text(data.command_text)
    try:
        if row is None:
            row = CollectItemOverride(key=key)
            db.add(row)
        row.label = data.name.strip()
        row.category = data.category.strip()
        row.description = data.description.strip()
        row.command_text = command_text
        row.default_enabled = bool(data.default_enabled)
        row.hidden = False
        if getattr(data, "_exclude_keywords_provided", False):
            row.filters_json = _stored_filters(data.exclude_keywords)
        _sync_item_enabled_to_policies(db, key, bool(data.default_enabled))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return next(item for item in _catalog_items(db) if item.key == key)


def reset_builtin_item(db: Session, key: str) -> CollectCatalogItem:
    settings = load_settings(db)
    if key not in _builtin_commands_map(settings):
        raise AssetError(404, "内置采集项不存在")
    try:
        row = db.scalar(
            select(CollectItemOverride).where(CollectItemOverride.key == key)
        )
        if row is not None:
            db.delete(row)
            _sync_item_enabled_to_policies(db, key, item_default_enabled(key))
            db.commit()
    except Exception:
        db.rollback()
        raise
    return next(item for item in _catalog_items(db) if item.key == key)


def _remove_item_from_policies(db: Session, key: str) -> None:
    for policy in crud.list_policies(db):
        items = dict(policy.items_json or {})
        overrides = dict(policy.command_overrides_json or {})
        rules = list(policy.alert_rules_json or [])
        changed = False
        if key in items:
            items.pop(key)
            changed = True
        if key in overrides:
            overrides.pop(key)
            changed = True
        kept_rules = [rule for rule in rules if rule.get("item_key") != key]
        if len(kept_rules) != len(rules):
            rules = kept_rules
            changed = True
        if changed:
            policy.items_json = items
            policy.command_overrides_json = overrides
            policy.alert_rules_json = rules
            policy.version += 1


def remove_builtin_item(db: Session, key: str) -> dict[str, Any]:
    settings = load_settings(db)
    builtin_map = _builtin_commands_map(settings)
    if key not in builtin_map:
        raise AssetError(404, "内置采集项不存在")
    row = db.scalar(
        select(CollectItemOverride).where(CollectItemOverride.key == key)
    )
    try:
        if row is None:
            command = builtin_map[key]
            label, description = item_meta(key, command.category)
            row = CollectItemOverride(
                key=key,
                label=command.label or label,
                category=command.category,
                description=description,
                command_text=command.text,
                default_enabled=item_default_enabled(key),
                hidden=True,
            )
            db.add(row)
        else:
            row.hidden = True
        _remove_item_from_policies(db, key)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted": True, "key": key}


def restore_builtin_item(db: Session, key: str) -> CollectCatalogItem:
    settings = load_settings(db)
    if key not in _builtin_commands_map(settings):
        raise AssetError(404, "内置采集项不存在")
    row = db.scalar(
        select(CollectItemOverride).where(CollectItemOverride.key == key)
    )
    if row is None or not row.hidden:
        raise AssetError(404, "该内置采集项未被移除")
    try:
        row.hidden = False
        _sync_item_enabled_to_policies(db, key, bool(row.default_enabled))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return next(item for item in _catalog_items(db) if item.key == key)


def delete_policy(db: Session, policy_id: int) -> dict[str, Any]:
    policy = get_policy(db, policy_id)
    bound = crud.policy_bound_node_count(db, policy.id)
    if bound:
        raise AssetError(
            409, f"仍有 {bound} 台节点显式绑定该采集模板，请先调整节点采集设置"
        )
    try:
        db.execute(
            update(CollectRun)
            .where(CollectRun.policy_id == policy.id)
            .values(policy_id=None)
        )
        db.delete(policy)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted": True, "id": policy_id}


def _event_capable(command: Command) -> bool:
    return command.key in EVENT_KEYS or command.parser in EVENT_PARSERS


def _item_type(key: str, parser: str = "") -> str:
    if key in EVENT_KEYS or key in EVENT_HEALTH_KEYS or parser in EVENT_PARSERS:
        return "event"
    return "resource"


def item_default_enabled(key: str) -> bool:
    return key not in DEFAULT_DISABLED_KEYS


def item_enabled(
    flags: dict[str, bool], key: str, default: bool | None = None
) -> bool:
    if key in flags:
        return bool(flags[key])
    return item_default_enabled(key) if default is None else bool(default)


def _catalog_items(db: Session, include_hidden: bool = False) -> list[CollectCatalogItem]:
    settings = load_settings(db)
    overrides = _builtin_overrides(db)
    result = []
    for command in commands(settings):
        label, description = item_meta(command.key, command.category)
        if command.label:
            label = command.label
        command_text = command.text
        category = command.category
        default_enabled = item_default_enabled(command.key)
        override = overrides.get(command.key)
        if override is not None:
            if override.hidden and not include_hidden:
                continue
            label = override.label
            description = override.description or description
            category = override.category or category
            command_text = override.command_text
            default_enabled = bool(override.default_enabled)
        result.append(
            CollectCatalogItem(
                key=command.key,
                label=label,
                description=description,
                category=category,
                command_text=command_text,
                default_enabled=default_enabled,
                source="builtin",
                parser=command.parser,
                event_capable=_event_capable(command),
                has_override=override is not None and not override.hidden,
                item_type=_item_type(command.key, command.parser),
                hidden=bool(override.hidden) if override is not None else False,
                exclude_keywords=(
                    list(_filter_keywords(override.filters_json))
                    if override is not None
                    else []
                ),
            )
        )
    for item in db.scalars(
        select(CollectCustomItem).order_by(CollectCustomItem.id)
    ).all():
        result.append(
            CollectCatalogItem(
                key=custom_item_key(item.id),
                label=item.name,
                description=item.description or "管理员自定义只读采集项",
                category=item.category,
                command_text=item.command_text,
                default_enabled=bool(item.default_enabled),
                source="custom",
                custom_id=item.id,
                parser=item.parser_key,
                event_capable=item.parser_key in EVENT_PARSERS,
                item_type=_item_type(custom_item_key(item.id), item.parser_key),
                hidden=False,
                exclude_keywords=list(_filter_keywords(item.filters_json)),
            )
        )
    return result


def list_catalog(
    db: Session, include_hidden: bool = False
) -> list[CollectCatalogItem]:
    return _catalog_items(db, include_hidden=include_hidden)


def _available_keys(db: Session) -> set[str]:
    return {item.key for item in _catalog_items(db)}


def effective_commands(
    db: Session, settings: Any, policy: CollectPolicy | None
) -> list[Command]:
    overrides = (
        policy.command_overrides_json
        if policy is not None and isinstance(policy.command_overrides_json, dict)
        else {}
    )
    builtin_overrides = _builtin_overrides(db)
    resolved: list[Command] = []
    for command in commands(settings):
        row = builtin_overrides.get(command.key)
        if row is not None:
            if row.hidden:
                continue
            command = Command(
                command.key,
                row.command_text,
                row.category or command.category,
                command.parser,
                row.label,
                _filter_keywords(row.filters_json),
            )
        resolved.append(command)
    result: list[Command] = []
    for command in [*resolved, *_custom_commands(db)]:
        override = overrides.get(command.key)
        if isinstance(override, str) and override.strip():
            command = Command(
                command.key,
                override.strip()[:512],
                command.category,
                command.parser,
                command.label,
                command.exclude_keywords,
            )
        result.append(command)
    return result


def _validate_items(
    items: Any, available: set[str], defaults: dict[str, bool] | None = None
) -> dict[str, bool]:
    if not isinstance(items, dict):
        raise AssetError(422, "采集项配置格式无效")
    unknown = sorted(set(items) - available)
    if unknown:
        raise AssetError(422, f"存在不支持的采集项：{', '.join(unknown)}")
    for key, value in items.items():
        if type(value) is not bool:
            raise AssetError(422, f"采集项 {key} 开关必须为布尔值")
    if not items:
        defaults = defaults or {}
        return {
            key: defaults.get(key, item_default_enabled(key))
            for key in sorted(available)
        }
    return {key: bool(items.get(key, False)) for key in sorted(available)}


def _validate_overrides(overrides: Any, available: set[str]) -> dict[str, str]:
    if not isinstance(overrides, dict):
        raise AssetError(422, "命令覆盖配置格式无效")
    unknown = sorted(set(overrides) - available)
    if unknown:
        raise AssetError(422, f"命令覆盖包含未知采集项：{', '.join(unknown)}")
    result: dict[str, str] = {}
    for key, value in overrides.items():
        if not isinstance(value, str) or not value.strip():
            continue
        result[key] = validate_command_text(value)
    return result


def _validate_alert_rules(
    rules: list[TemplateAlertRule], catalog: list[CollectCatalogItem]
) -> list[dict[str, Any]]:
    capable = {item.key: item for item in catalog if item.event_capable}
    result: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for rule in rules:
        if rule.item_key not in capable:
            item = capable.get(rule.item_key)
            if item is None:
                raise AssetError(
                    422,
                    f"告警规则“{rule.name}”绑定的采集项不支持事件告警（仅支持 IPMI SEL、内核/系统日志及事件解析类自定义项）",
                )
        rule_id = rule.id.strip() or uuid4().hex[:8]
        if rule_id in seen_ids:
            rule_id = uuid4().hex[:8]
        seen_ids.add(rule_id)
        result.append(
            {
                "id": rule_id,
                "name": rule.name.strip(),
                "item_key": rule.item_key,
                "min_severity": rule.min_severity,
                "keywords": rule.keywords.strip(),
                "only_new": bool(rule.only_new),
                "enabled": bool(rule.enabled),
            }
        )
    return result


def _scope_label(
    db: Session,
    scope_type: str,
    scope_id: int | None,
    scope_region: str | None = None,
) -> str:
    if scope_type == "global":
        return "全局（所有节点默认）"
    if scope_type == "region":
        return f"区域：{scope_region or '未命名区域'}"
    if scope_type == "cluster":
        cluster = db.get(Cluster, scope_id) if scope_id is not None else None
        return f"集群：{cluster.name}" if cluster is not None else f"集群 #{scope_id}"
    if scope_type == "node":
        node = db.get(Node, scope_id) if scope_id is not None else None
        return f"节点：{node.hostname}" if node is not None else f"节点 #{scope_id}"
    return scope_type


def _validate_scope_target(db: Session, data: CollectPolicyWrite) -> None:
    if data.scope_type == "global":
        return
    if data.scope_type == "region":
        region = (data.scope_region or "").strip()
        cluster = db.scalar(
            select(Cluster).where(
                Cluster.region == region, Cluster.deleted_flag == 0
            ).limit(1)
        )
        if cluster is None:
            raise AssetError(422, "该区域下没有可用集群，请先在集群管理中填写区域")
        return
    if data.scope_type == "cluster":
        cluster = db.scalar(
            select(Cluster).where(
                Cluster.id == data.scope_id, Cluster.deleted_flag == 0
            )
        )
        if cluster is None:
            raise AssetError(422, "作用域集群不存在或已删除")
        return
    node = db.scalar(
        select(Node).where(Node.id == data.scope_id, Node.deleted_flag == 0)
    )
    if node is None:
        raise AssetError(422, "作用域节点不存在或已删除")


def _policy_read(db: Session, policy: CollectPolicy) -> CollectPolicyRead:
    return CollectPolicyRead(
        id=policy.id,
        name=policy.name,
        scope_type=policy.scope_type,
        scope_id=policy.scope_id,
        scope_region=policy.scope_region,
        scope_label=_scope_label(
            db, policy.scope_type, policy.scope_id, policy.scope_region
        ),
        interval_sec=policy.interval_sec,
        raid_interval_sec=policy.raid_interval_sec,
        kernel_interval_sec=policy.kernel_interval_sec,
        ipmi_retention_value=policy.ipmi_retention_value,
        ipmi_retention_unit=policy.ipmi_retention_unit,
        kernel_retention_value=policy.kernel_retention_value,
        kernel_retention_unit=policy.kernel_retention_unit,
        timeout_sec=policy.timeout_sec,
        retry_times=policy.retry_times,
        items_json=dict(policy.items_json or {}),
        command_overrides=dict(policy.command_overrides_json or {}),
        alert_rules=[
            TemplateAlertRule(**rule)
            for rule in (policy.alert_rules_json or [])
            if isinstance(rule, dict)
        ],
        enabled=policy.enabled,
        version=policy.version,
        bound_node_count=crud.policy_bound_node_count(db, policy.id),
        created_at=policy.created_at,
        updated_at=policy.updated_at,
    )


def list_policies(db: Session) -> list[CollectPolicyRead]:
    return [_policy_read(db, policy) for policy in crud.list_policies(db)]


def get_policy(db: Session, policy_id: int) -> CollectPolicy:
    policy = crud.get_policy(db, policy_id)
    if policy is None:
        raise AssetError(404, "采集模板不存在")
    return policy


def create_policy(db: Session, data: CollectPolicyWrite) -> CollectPolicyRead:
    _validate_scope_target(db, data)
    existing = crud.find_policy_by_scope(
        db, data.scope_type, data.scope_id, scope_region=data.scope_region
    )
    if existing is not None:
        if data.scope_type == "global":
            raise AssetError(409, "全局采集模板已存在，请直接编辑默认模板")
        raise AssetError(409, "该作用域已存在采集模板，请直接编辑现有模板")
    catalog = _catalog_items(db)
    available = {item.key for item in catalog}
    defaults = {item.key: item.default_enabled for item in catalog}
    items = _validate_items(data.items_json, available, defaults)
    overrides = _validate_overrides(data.command_overrides, available)
    alert_rules = _validate_alert_rules(data.alert_rules, catalog)
    values = data.model_dump(exclude={"command_overrides", "alert_rules"})
    values["items_json"] = items
    values["command_overrides_json"] = overrides
    values["alert_rules_json"] = alert_rules
    values["version"] = 1
    try:
        policy = crud.insert_policy(db, values)
        db.commit()
        db.refresh(policy)
        return _policy_read(db, policy)
    except Exception:
        db.rollback()
        raise


def update_policy(
    db: Session, policy_id: int, data: CollectPolicyWrite
) -> CollectPolicyRead:
    policy = get_policy(db, policy_id)
    _validate_scope_target(db, data)
    existing = crud.find_policy_by_scope(
        db,
        data.scope_type,
        data.scope_id,
        exclude_id=policy.id,
        scope_region=data.scope_region,
    )
    if existing is not None:
        raise AssetError(409, "该作用域已存在采集模板，请直接编辑现有模板")
    catalog = _catalog_items(db)
    available = {item.key for item in catalog}
    defaults = {item.key: item.default_enabled for item in catalog}
    items = _validate_items(data.items_json, available, defaults)
    overrides = _validate_overrides(data.command_overrides, available)
    alert_rules = _validate_alert_rules(data.alert_rules, catalog)
    values = data.model_dump(exclude={"command_overrides", "alert_rules"})
    values["items_json"] = items
    values["command_overrides_json"] = overrides
    values["alert_rules_json"] = alert_rules
    values["version"] = policy.version + 1
    try:
        for key, value in values.items():
            setattr(policy, key, value)
        db.commit()
        db.refresh(policy)
        return _policy_read(db, policy)
    except Exception:
        db.rollback()
        raise


def ensure_default_policy(db: Session) -> CollectPolicyRead:
    existing = crud.find_policy_by_scope(db, "global", None)
    if existing is not None:
        return _policy_read(db, existing)
    data = CollectPolicyWrite(
        name="默认采集模板",
        scope_type="global",
        scope_id=None,
        items_json={},
    )
    return create_policy(db, data)


def resolve_effective_policy(db: Session, node: Node) -> CollectPolicy | None:
    if node.collect_policy_id is not None:
        return crud.get_policy(db, node.collect_policy_id)
    cluster = db.get(Cluster, node.cluster_id)
    region = (cluster.region or "").strip() if cluster is not None else ""
    scopes: list[tuple[str, int | None, str | None]] = [
        ("node", node.id, None),
        ("cluster", node.cluster_id, None),
    ]
    if region:
        scopes.append(("region", None, region))
    scopes.append(("global", None, None))
    for scope_type, scope_id, scope_region in scopes:
        policy = crud.find_scope_policy(
            db, scope_type, scope_id, scope_region=scope_region
        )
        if policy is not None:
            return policy
    return None


def preview_collect(db: Session, node_id: int) -> CollectPreview:
    node = db.get(Node, node_id)
    if node is None or node.deleted_flag != 0:
        raise AssetError(404, "节点不存在")
    cluster = db.get(Cluster, node.cluster_id)
    settings = load_settings(db)
    policy = resolve_effective_policy(db, node)
    catalog = _catalog_items(db)
    available = {item.key for item in catalog}
    flags = policy.items_json if policy is not None else {}
    if not isinstance(flags, dict) or any(
        key not in available or type(value) is not bool
        for key, value in flags.items()
    ):
        raise AssetError(422, "采集项配置必须为白名单键及布尔开关")
    command_map = {c.key: c for c in effective_commands(db, settings, policy)}
    items = [
        CollectPreviewItem(
            key=item.key,
            label=item.label,
            description=item.description,
            category=item.category,
            command_text=(
                command_map[item.key].text
                if item.key in command_map
                else item.command_text
            ),
            enabled=item_enabled(flags, item.key, item.default_enabled),
            parser=item.parser,
            source=item.source,
            exclude_keywords=(
                list(command_map[item.key].exclude_keywords)
                if item.key in command_map
                else list(item.exclude_keywords)
            ),
        )
        for item in catalog
    ]
    timeout = policy.timeout_sec if policy else settings.timeout_sec
    requested_retries = policy.retry_times if policy else 0
    policy_enabled = bool(policy.enabled) if policy else True
    cluster_enabled = bool(cluster.status) if cluster else False
    enabled_count = sum(1 for item in items if item.enabled)
    return CollectPreview(
        node_id=node.id,
        policy_id=policy.id if policy else None,
        policy_name=policy.name if policy else "系统内置默认（未创建采集模板）",
        policy_scope_label=(
            _scope_label(
                db, policy.scope_type, policy.scope_id, policy.scope_region
            )
            if policy
            else "未绑定模板，按内置默认执行"
        ),
        policy_version=policy.version if policy else None,
        policy_enabled=policy_enabled,
        using_default=policy is None,
        monitor_enabled=bool(node.monitor_enabled),
        cluster_enabled=cluster_enabled,
        manual_allowed=cluster_enabled and policy_enabled and enabled_count > 0,
        timeout_sec=timeout,
        retry_times=min(max(requested_retries, 0), 4),
        enabled_count=enabled_count,
        total_count=len(items),
        items=items,
    )


def run_items(db: Session, node_id: int, run_id: int) -> CollectRunItemsRead:
    node = db.get(Node, node_id)
    if node is None or node.deleted_flag != 0:
        raise AssetError(404, "节点不存在")
    run = crud.get_run(db, run_id)
    if run.node_id != node.id:
        raise AssetError(404, "采集批次不存在")
    catalog_labels = {item.key: item.label for item in _catalog_items(db)}
    reads = []
    for item in crud.list_run_items(db, run.id):
        if item.command_key in catalog_labels:
            label = catalog_labels[item.command_key]
        else:
            label, _ = item_meta(item.command_key, item.category)
        read = CollectRunItemRead.model_validate(item)
        reads.append(read.model_copy(update={"label": label}))
    return CollectRunItemsRead(
        run_id=run.id,
        node_id=run.node_id,
        status=run.status,
        policy_id=run.policy_id,
        policy_version=run.policy_version,
        policy_snapshot=run.policy_snapshot,
        items=reads,
    )
