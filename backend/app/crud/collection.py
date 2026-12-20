from datetime import datetime
from typing import Any

from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import metrics
from app.models.assets import (
    Cluster,
    CollectPolicy,
    CollectRun,
    CollectRunItem,
    Node,
    NodeCredential,
)


def list_policies(db: Session) -> list[CollectPolicy]:
    return list(db.scalars(select(CollectPolicy).order_by(CollectPolicy.id)))


def insert_policy(db: Session, values: dict[str, Any]) -> CollectPolicy:
    policy = CollectPolicy(**values)
    db.add(policy)
    db.flush()
    return policy


def find_policy_by_scope(
    db: Session,
    scope_type: str,
    scope_id: int | None,
    exclude_id: int | None = None,
    scope_region: str | None = None,
) -> CollectPolicy | None:
    if scope_type == "region":
        conditions = [
            CollectPolicy.scope_type == scope_type,
            CollectPolicy.scope_region == scope_region,
        ]
    else:
        conditions = [
            CollectPolicy.scope_type == scope_type,
            CollectPolicy.scope_id.is_(None)
            if scope_id is None
            else CollectPolicy.scope_id == scope_id,
        ]
    if exclude_id is not None:
        conditions.append(CollectPolicy.id != exclude_id)
    return db.scalar(select(CollectPolicy).where(*conditions).limit(1))


def find_scope_policy(
    db: Session,
    scope_type: str,
    scope_id: int | None,
    scope_region: str | None = None,
) -> CollectPolicy | None:
    if scope_type == "region":
        condition = CollectPolicy.scope_region == scope_region
    else:
        condition = (
            CollectPolicy.scope_id.is_(None)
            if scope_id is None
            else CollectPolicy.scope_id == scope_id
        )
    return db.scalar(
        select(CollectPolicy)
        .where(
            CollectPolicy.scope_type == scope_type,
            condition,
        )
        .order_by(CollectPolicy.id.desc())
        .limit(1)
    )


def policy_bound_node_count(db: Session, policy_id: int) -> int:
    return (
        db.scalar(
            select(func.count(Node.id)).where(
                Node.collect_policy_id == policy_id,
                Node.deleted_flag == 0,
            )
        )
        or 0
    )


def list_run_items(db: Session, run_id: int) -> list[CollectRunItem]:
    return list(
        db.scalars(
            select(CollectRunItem)
            .where(CollectRunItem.run_id == run_id)
            .order_by(CollectRunItem.id)
        )
    )


def get_policy(db: Session, policy_id: int) -> CollectPolicy | None:
    return db.get(CollectPolicy, policy_id)


def get_run(db: Session, run_id: int) -> CollectRun:
    run = db.get(CollectRun, run_id)
    if run is None:
        raise ValueError("采集任务不存在")
    return run


def get_item(db: Session, item_id: int) -> CollectRunItem:
    item = db.get(CollectRunItem, item_id)
    if item is None:
        raise ValueError("采集明细不存在")
    return item


def last_successful_collection(
    db: Session, node_id: int, command_key: str
) -> datetime | None:
    return db.scalar(
        select(CollectRun.started_at)
        .join(CollectRunItem, CollectRunItem.run_id == CollectRun.id)
        .where(
            CollectRun.node_id == node_id,
            CollectRunItem.command_key == command_key,
            CollectRunItem.parse_status == "success",
        )
        .order_by(CollectRun.started_at.desc())
        .limit(1)
    )


def successful_item_count(db: Session, run_id: int) -> int:
    return (
        db.scalar(
            select(func.count(CollectRunItem.id)).where(
                CollectRunItem.run_id == run_id,
                CollectRunItem.parse_status == "success",
            )
        )
        or 0
    )


def credential_for_node(db: Session, node_id: int) -> NodeCredential | None:
    return db.scalar(
        select(NodeCredential).where(
            NodeCredential.node_id == node_id, NodeCredential.is_active.is_(True)
        )
    )


def existing_run(db: Session, node_id: int, slot: datetime) -> CollectRun | None:
    return db.scalar(
        select(CollectRun).where(
            CollectRun.node_id == node_id, CollectRun.scheduled_slot == slot
        )
    )


def add_run(db: Session, values: dict[str, Any]) -> CollectRun:
    run = CollectRun(**values)
    db.add(run)
    db.flush()
    return run


def add_item(db: Session, values: dict[str, Any]) -> CollectRunItem:
    item = CollectRunItem(**values)
    db.add(item)
    db.flush()
    return item


def save_records(
    db: Session,
    records: list[tuple[str, dict[str, Any]]],
    run: CollectRun,
    item: CollectRunItem,
    collected_at: datetime,
) -> int:
    allowed = {
        name: getattr(metrics, name)
        for name in (
            "CpuMetric",
            "MemMetric",
            "FsMetric",
            "DiskIoMetric",
            "NicMetric",
            "KernelEvent",
            "IpmiEvent",
            "RaidController",
            "RaidVd",
            "RaidPd",
            "ServiceStatus",
        )
    }
    allowed["CustomOutput"] = metrics.CustomCollectOutput
    common = {"node_id": run.node_id, "run_id": run.id, "collected_at": collected_at}
    count = 0
    ipmi_seen: set[str] | None = None
    kernel_rows: dict[str, metrics.KernelEvent] = {}
    for model_name, original in records:
        values = dict(original)
        virtual = values.pop("virtual_disks", [])
        physical = values.pop("physical_disks", [])
        if model_name not in allowed:
            raise ValueError("不支持的指标模型")
        if model_name == "RaidController":
            values["run_item_id"] = item.id
        if model_name in ("KernelEvent", "IpmiEvent"):
            values["source_item_key"] = item.command_key
        if model_name == "IpmiEvent":
            # SEL 为硬件历史缓冲区，按节点+指纹去重，避免每轮重复写入同一事件
            if ipmi_seen is None:
                ipmi_seen = set(
                    db.scalars(
                        select(metrics.IpmiEvent.fingerprint).where(
                            metrics.IpmiEvent.node_id == run.node_id
                        )
                    ).all()
                )
            fingerprint = values.get("fingerprint")
            if fingerprint in ipmi_seen:
                continue
            ipmi_seen.add(fingerprint)
        if model_name == "KernelEvent":
            # 同一采集项内相同日志聚合出现次数，保留首末发现时间
            fingerprint = str(values.get("fingerprint") or "")
            existing_row = kernel_rows.get(fingerprint)
            if existing_row is not None:
                existing_row.occurrence_count += int(
                    values.get("occurrence_count") or 1
                )
                event_time = values.get("event_time")
                if event_time is not None:
                    if (
                        existing_row.last_seen_at is None
                        or event_time > existing_row.last_seen_at
                    ):
                        existing_row.last_seen_at = event_time
                    if (
                        existing_row.first_seen_at is None
                        or event_time < existing_row.first_seen_at
                    ):
                        existing_row.first_seen_at = event_time
                continue
        if model_name == "NicMetric" and values.get("rx_bytes") is not None:
            previous = db.scalar(
                select(metrics.NicMetric)
                .where(
                    metrics.NicMetric.node_id == run.node_id,
                    metrics.NicMetric.iface == values.get("iface"),
                    metrics.NicMetric.collected_at < collected_at,
                )
                .order_by(
                    metrics.NicMetric.collected_at.desc(), metrics.NicMetric.id.desc()
                )
                .limit(1)
            )
            if previous is not None and previous.rx_bytes is not None:
                interval_ms = (
                    collected_at - previous.collected_at
                ).total_seconds() * 1000
                if (
                    interval_ms > 0
                    and values["rx_bytes"] >= previous.rx_bytes
                    and values.get("tx_bytes", 0) >= (previous.tx_bytes or 0)
                ):
                    values["sample_interval_ms"] = int(interval_ms)
                    seconds = Decimal(str(interval_ms)) / Decimal(1000)
                    values["rx_kbps"] = (
                        Decimal(values["rx_bytes"] - previous.rx_bytes)
                        / Decimal(1024)
                        / seconds
                    ).quantize(Decimal("0.0001"))
                    values["tx_kbps"] = (
                        Decimal(values["tx_bytes"] - (previous.tx_bytes or 0))
                        / Decimal(1024)
                        / seconds
                    ).quantize(Decimal("0.0001"))
        row = allowed[model_name](**common, **values)
        db.add(row)
        db.flush()
        count += 1
        if model_name == "KernelEvent":
            kernel_rows[str(values.get("fingerprint") or "")] = row
        for child_name, child in virtual + physical:
            if child_name not in {"RaidVd", "RaidPd"} or model_name != "RaidController":
                raise ValueError("无效RAID子记录")
            db.add(allowed[child_name](**common, **child, controller_id=row.id))
            count += 1
    db.flush()
    return count


def cleanup_expired_events(
    db: Session, node_id: int, ipmi_cutoff: datetime, kernel_cutoff: datetime
) -> int:
    ipmi_anchor = func.coalesce(
        metrics.IpmiEvent.event_time, metrics.IpmiEvent.collected_at
    )
    kernel_anchor = func.coalesce(
        metrics.KernelEvent.event_time, metrics.KernelEvent.collected_at
    )
    ipmi_deleted = db.execute(
        delete(metrics.IpmiEvent).where(
            metrics.IpmiEvent.node_id == node_id, ipmi_anchor < ipmi_cutoff
        )
    ).rowcount
    kernel_deleted = db.execute(
        delete(metrics.KernelEvent).where(
            metrics.KernelEvent.node_id == node_id, kernel_anchor < kernel_cutoff
        )
    ).rowcount
    db.commit()
    return int(ipmi_deleted or 0) + int(kernel_deleted or 0)


def schedulable_nodes(db: Session) -> list[int]:
    rows = db.execute(
        select(Node.id)
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(
            Cluster.deleted_flag == 0,
            Cluster.deleted_at.is_(None),
            Cluster.status.is_(True),
            Node.deleted_flag == 0,
            Node.deleted_at.is_(None),
            Node.monitor_enabled.is_(True),
        )
        .order_by(Node.id)
    ).all()
    return [row[0] for row in rows]
