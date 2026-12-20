from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import metrics
from app.models.assets import Cluster, CollectRun, Node
from app.models.risk import AlertRecord, RiskEvent, RiskRule


def global_statistics(db: Session) -> dict[str, Any]:
    cluster_total = (
        db.scalar(select(func.count(Cluster.id)).where(Cluster.deleted_flag == 0)) or 0
    )
    filters = (Node.deleted_flag == 0, Cluster.deleted_flag == 0)
    statuses = {
        status: count
        for status, count in db.execute(
            select(Node.status, func.count(Node.id))
            .join(Cluster, Cluster.id == Node.cluster_id)
            .where(*filters)
            .group_by(Node.status)
        ).all()
    }
    monitored = (
        db.scalar(
            select(func.count(Node.id))
            .join(Cluster, Cluster.id == Node.cluster_id)
            .where(*filters, Node.monitor_enabled.is_(True))
        )
        or 0
    )
    resources = db.execute(
        select(
            func.coalesce(func.sum(Node.cpu_cores), 0),
            func.coalesce(func.sum(Node.mem_total_kb), 0),
            func.max(Node.last_collect_at),
        )
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(*filters)
    ).one()
    return {
        "clusters_total": int(cluster_total),
        "nodes_total": sum(statuses.values()),
        "online_nodes": statuses.get("online", 0),
        "offline_nodes": statuses.get("offline", 0),
        "unknown_nodes": sum(
            count
            for status, count in statuses.items()
            if status not in {"online", "offline"}
        ),
        "monitored_nodes": int(monitored),
        "cpu_cores_total": int(resources[0]),
        "mem_total_kb": int(resources[1]),
        "last_collect_at": resources[2],
    }


def global_risk_statistics(
    db: Session,
) -> tuple[dict[str, int], int, datetime | None]:
    filters = (
        RiskEvent.status.in_(("open", "acked")),
        Node.deleted_flag == 0,
        Cluster.deleted_flag == 0,
    )
    counts = {
        severity: count
        for severity, count in db.execute(
            select(RiskEvent.severity, func.count(RiskEvent.id))
            .join(Node, Node.id == RiskEvent.node_id)
            .join(Cluster, Cluster.id == Node.cluster_id)
            .where(*filters)
            .group_by(RiskEvent.severity)
        ).all()
    }
    nodes = (
        db.scalar(
            select(func.count(func.distinct(RiskEvent.node_id)))
            .join(Node, Node.id == RiskEvent.node_id)
            .join(Cluster, Cluster.id == Node.cluster_id)
            .where(*filters)
        )
        or 0
    )
    last_triggered = db.scalar(
        select(func.max(RiskEvent.last_triggered_at))
        .join(Node, Node.id == RiskEvent.node_id)
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(*filters)
    )
    return counts, int(nodes), last_triggered


def alert_statistics(db: Session, since: datetime) -> tuple[int, int]:
    pending = (
        db.scalar(
            select(func.count(AlertRecord.id)).where(
                AlertRecord.ack_status == "pending"
            )
        )
        or 0
    )
    recent = (
        db.scalar(
            select(func.count(AlertRecord.id)).where(AlertRecord.created_at >= since)
        )
        or 0
    )
    return int(pending), int(recent)


def collect_statistics(db: Session, since: datetime) -> tuple[int, int]:
    total = (
        db.scalar(
            select(func.count(CollectRun.id)).where(CollectRun.started_at >= since)
        )
        or 0
    )
    failed = (
        db.scalar(
            select(func.count(CollectRun.id)).where(
                CollectRun.started_at >= since, CollectRun.status == "failed"
            )
        )
        or 0
    )
    return int(total), int(failed)


def latest_collected_at(db: Session, model: Any, node_id: int) -> datetime | None:
    return db.scalar(
        select(func.max(model.collected_at)).where(model.node_id == node_id)
    )


def latest_cpu(db: Session, node_id: int) -> metrics.CpuMetric | None:
    return db.scalar(
        select(metrics.CpuMetric)
        .where(metrics.CpuMetric.node_id == node_id)
        .order_by(metrics.CpuMetric.collected_at.desc(), metrics.CpuMetric.id.desc())
        .limit(1)
    )


def latest_mem(db: Session, node_id: int) -> metrics.MemMetric | None:
    return db.scalar(
        select(metrics.MemMetric)
        .where(metrics.MemMetric.node_id == node_id)
        .order_by(metrics.MemMetric.collected_at.desc(), metrics.MemMetric.id.desc())
        .limit(1)
    )


def snapshot_rows(
    db: Session, model: Any, node_id: int, order_column: Any
) -> tuple[datetime | None, list[Any]]:
    collected_at = latest_collected_at(db, model, node_id)
    if collected_at is None:
        return None, []
    rows = db.scalars(
        select(model)
        .where(model.node_id == node_id, model.collected_at == collected_at)
        .order_by(order_column)
    ).all()
    return collected_at, list(rows)


def raid_snapshot(
    db: Session, node_id: int
) -> tuple[
    datetime | None,
    list[metrics.RaidController],
    dict[int, list[metrics.RaidVd]],
    dict[int, list[metrics.RaidPd]],
]:
    collected_at = latest_collected_at(db, metrics.RaidController, node_id)
    if collected_at is None:
        return None, [], {}, {}
    controllers = list(
        db.scalars(
            select(metrics.RaidController)
            .where(
                metrics.RaidController.node_id == node_id,
                metrics.RaidController.collected_at == collected_at,
            )
            .order_by(metrics.RaidController.controller_index)
        ).all()
    )
    controller_ids = [controller.id for controller in controllers]
    vds: dict[int, list[metrics.RaidVd]] = {
        controller_id: [] for controller_id in controller_ids
    }
    pds: dict[int, list[metrics.RaidPd]] = {
        controller_id: [] for controller_id in controller_ids
    }
    if controller_ids:
        for vd in db.scalars(
            select(metrics.RaidVd)
            .where(metrics.RaidVd.controller_id.in_(controller_ids))
            .order_by(metrics.RaidVd.vd_id)
        ).all():
            vds.setdefault(vd.controller_id, []).append(vd)
        for pd in db.scalars(
            select(metrics.RaidPd)
            .where(metrics.RaidPd.controller_id.in_(controller_ids))
            .order_by(metrics.RaidPd.enclosure_id, metrics.RaidPd.slot_id)
        ).all():
            pds.setdefault(pd.controller_id, []).append(pd)
    return collected_at, controllers, vds, pds


def service_snapshot(
    db: Session, node_id: int
) -> tuple[datetime | None, list[metrics.ServiceStatus]]:
    collected_at = latest_collected_at(db, metrics.ServiceStatus, node_id)
    if collected_at is None:
        return None, []
    rows = db.scalars(
        select(metrics.ServiceStatus)
        .where(
            metrics.ServiceStatus.node_id == node_id,
            metrics.ServiceStatus.collected_at == collected_at,
        )
        .order_by(metrics.ServiceStatus.service_name)
    ).all()
    return collected_at, list(rows)


def custom_output_snapshot(
    db: Session, node_id: int
) -> tuple[datetime | None, list[metrics.CustomCollectOutput]]:
    collected_at = latest_collected_at(db, metrics.CustomCollectOutput, node_id)
    if collected_at is None:
        return None, []
    rows = db.scalars(
        select(metrics.CustomCollectOutput)
        .where(
            metrics.CustomCollectOutput.node_id == node_id,
            metrics.CustomCollectOutput.collected_at == collected_at,
        )
        .order_by(metrics.CustomCollectOutput.item_key)
    ).all()
    return collected_at, list(rows)


def ipmi_snapshot(
    db: Session, node_id: int, start: datetime | None = None
) -> tuple[datetime | None, list[metrics.IpmiEvent]]:
    """返回节点保留窗口内的硬件事件；按事件时间优先、采集时间兜底过滤。"""
    collected_at = latest_collected_at(db, metrics.IpmiEvent, node_id)
    if collected_at is None:
        return None, []
    anchor = func.coalesce(metrics.IpmiEvent.event_time, metrics.IpmiEvent.collected_at)
    filters: list[Any] = [metrics.IpmiEvent.node_id == node_id]
    if start is not None:
        filters.append(anchor >= start)
    rows = db.scalars(
        select(metrics.IpmiEvent)
        .where(*filters)
        .order_by(anchor.desc(), metrics.IpmiEvent.record_id)
    ).all()
    return collected_at, list(rows)


def kernel_event_filters(
    node_id: int,
    start: datetime | None,
    end: datetime | None,
    severity: str | None,
    category: str | None,
) -> list[Any]:
    anchor = func.coalesce(metrics.KernelEvent.event_time, metrics.KernelEvent.collected_at)
    filters: list[Any] = [metrics.KernelEvent.node_id == node_id]
    if start is not None:
        filters.append(anchor >= start)
    if end is not None:
        filters.append(anchor <= end)
    if severity is not None:
        filters.append(metrics.KernelEvent.severity == severity)
    if category is not None:
        filters.append(metrics.KernelEvent.category == category)
    return filters


def kernel_event_summary(
    db: Session, filters: list[Any]
) -> tuple[int, dict[str, int], dict[str, int], datetime | None]:
    total = db.scalar(select(func.count(metrics.KernelEvent.id)).where(*filters)) or 0
    severities = {
        str(severity): count
        for severity, count in db.execute(
            select(metrics.KernelEvent.severity, func.count(metrics.KernelEvent.id))
            .where(*filters)
            .group_by(metrics.KernelEvent.severity)
        ).all()
    }
    categories = {
        str(category): count
        for category, count in db.execute(
            select(metrics.KernelEvent.category, func.count(metrics.KernelEvent.id))
            .where(*filters)
            .group_by(metrics.KernelEvent.category)
        ).all()
    }
    anchor = func.coalesce(metrics.KernelEvent.event_time, metrics.KernelEvent.collected_at)
    last_event_at = db.scalar(select(func.max(anchor)).where(*filters))
    return int(total), severities, categories, last_event_at


def kernel_event_page(
    db: Session, filters: list[Any], page: int, page_size: int
) -> tuple[Sequence[metrics.KernelEvent], int]:
    total = db.scalar(select(func.count(metrics.KernelEvent.id)).where(*filters)) or 0
    rows = db.scalars(
        select(metrics.KernelEvent)
        .where(*filters)
        .order_by(
            metrics.KernelEvent.collected_at.desc(), metrics.KernelEvent.id.desc()
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, int(total)


def collect_run_page(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    status: str | None,
    trigger_type: str | None,
    start: datetime | None,
    end: datetime | None,
) -> tuple[Sequence[CollectRun], int]:
    filters: list[Any] = [CollectRun.node_id == node_id]
    if status is not None:
        filters.append(CollectRun.status == status)
    if trigger_type is not None:
        filters.append(CollectRun.trigger_type == trigger_type)
    if start is not None:
        filters.append(CollectRun.started_at >= start)
    if end is not None:
        filters.append(CollectRun.started_at <= end)
    total = db.scalar(select(func.count(CollectRun.id)).where(*filters)) or 0
    rows = db.scalars(
        select(CollectRun)
        .where(*filters)
        .order_by(CollectRun.started_at.desc(), CollectRun.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, int(total)


def risk_event_page(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    status: str | None,
    severity: str | None,
    rule_id: int | None,
    start: datetime | None,
    end: datetime | None,
) -> tuple[list[tuple[RiskEvent, str | None, str | None]], int]:
    filters: list[Any] = [RiskEvent.node_id == node_id]
    if status is not None:
        filters.append(RiskEvent.status == status)
    if severity is not None:
        filters.append(RiskEvent.severity == severity)
    if rule_id is not None:
        filters.append(RiskEvent.rule_id == rule_id)
    if start is not None:
        filters.append(RiskEvent.first_triggered_at >= start)
    if end is not None:
        filters.append(RiskEvent.first_triggered_at <= end)
    total = db.scalar(select(func.count(RiskEvent.id)).where(*filters)) or 0
    rows = db.execute(
        select(RiskEvent, RiskRule.rule_code, RiskRule.name)
        .outerjoin(RiskRule, RiskRule.id == RiskEvent.rule_id)
        .where(*filters)
        .order_by(RiskEvent.last_triggered_at.desc(), RiskEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [(row[0], row[1], row[2]) for row in rows], int(total)


def node_risk_statistics(
    db: Session, node_id: int
) -> tuple[dict[str, int], datetime | None]:
    filters = (
        RiskEvent.node_id == node_id,
        RiskEvent.status.in_(("open", "acked")),
    )
    counts = {
        severity: count
        for severity, count in db.execute(
            select(RiskEvent.severity, func.count(RiskEvent.id))
            .where(*filters)
            .group_by(RiskEvent.severity)
        ).all()
    }
    last_triggered = db.scalar(
        select(func.max(RiskEvent.last_triggered_at)).where(*filters)
    )
    return counts, last_triggered


def latest_run(db: Session, node_id: int) -> CollectRun | None:
    return db.scalar(
        select(CollectRun)
        .where(CollectRun.node_id == node_id)
        .order_by(CollectRun.started_at.desc(), CollectRun.id.desc())
        .limit(1)
    )


def cpu_series(
    db: Session, node_id: int, start: datetime, end: datetime, limit: int
) -> list[metrics.CpuMetric]:
    rows = db.scalars(
        select(metrics.CpuMetric)
        .where(
            metrics.CpuMetric.node_id == node_id,
            metrics.CpuMetric.collected_at >= start,
            metrics.CpuMetric.collected_at <= end,
        )
        .order_by(metrics.CpuMetric.collected_at.desc(), metrics.CpuMetric.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


def mem_series(
    db: Session, node_id: int, start: datetime, end: datetime, limit: int
) -> list[metrics.MemMetric]:
    rows = db.scalars(
        select(metrics.MemMetric)
        .where(
            metrics.MemMetric.node_id == node_id,
            metrics.MemMetric.collected_at >= start,
            metrics.MemMetric.collected_at <= end,
        )
        .order_by(metrics.MemMetric.collected_at.desc(), metrics.MemMetric.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


def fs_series(
    db: Session, node_id: int, start: datetime, end: datetime, limit: int
) -> list[metrics.FsMetric]:
    rows = db.scalars(
        select(metrics.FsMetric)
        .where(
            metrics.FsMetric.node_id == node_id,
            metrics.FsMetric.collected_at >= start,
            metrics.FsMetric.collected_at <= end,
        )
        .order_by(metrics.FsMetric.collected_at.desc(), metrics.FsMetric.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


def disk_io_series(
    db: Session, node_id: int, start: datetime, end: datetime, limit: int
) -> list[metrics.DiskIoMetric]:
    rows = db.scalars(
        select(metrics.DiskIoMetric)
        .where(
            metrics.DiskIoMetric.node_id == node_id,
            metrics.DiskIoMetric.collected_at >= start,
            metrics.DiskIoMetric.collected_at <= end,
        )
        .order_by(
            metrics.DiskIoMetric.collected_at.desc(), metrics.DiskIoMetric.id.desc()
        )
        .limit(limit)
    ).all()
    return list(reversed(rows))


def nic_series(
    db: Session, node_id: int, start: datetime, end: datetime, limit: int
) -> list[metrics.NicMetric]:
    rows = db.scalars(
        select(metrics.NicMetric)
        .where(
            metrics.NicMetric.node_id == node_id,
            metrics.NicMetric.collected_at >= start,
            metrics.NicMetric.collected_at <= end,
        )
        .order_by(metrics.NicMetric.collected_at.desc(), metrics.NicMetric.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))
