from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.collector.parsers import KERNEL_RISK_CATALOG
from app.crud import assets as assets_crud
from app.crud import query as crud
from app.core.timeutil import (
    DEFAULT_IPMI_RETENTION_UNIT,
    DEFAULT_IPMI_RETENTION_VALUE,
    DEFAULT_KERNEL_RETENTION_UNIT,
    DEFAULT_KERNEL_RETENTION_VALUE,
    retention_minutes,
)
from app.db.base import utc_now
from app.models import metrics
from app.models.assets import Cluster, Node
from app.schemas import query as schemas
from app.schemas.risk import RiskEventSummary
from app.services.collection_policy import resolve_effective_policy

SEVERITIES = ("P0", "P1", "P2", "P3")
PD_FAILED_KEYWORDS = ("failed", "offline", "missing")
EVENT_WINDOW_MINUTES: dict[str, int] = {
    "5m": 5,
    "1h": 60,
    "1d": 1440,
    "1w": 10080,
    "1mo": 43200,
}


def _retention_window(db: Session, node: Node) -> dict[str, int]:
    policy = resolve_effective_policy(db, node)
    ipmi_minutes = retention_minutes(
        policy.ipmi_retention_value if policy else DEFAULT_IPMI_RETENTION_VALUE,
        policy.ipmi_retention_unit if policy else DEFAULT_IPMI_RETENTION_UNIT,
    )
    kernel_minutes = retention_minutes(
        policy.kernel_retention_value if policy else DEFAULT_KERNEL_RETENTION_VALUE,
        policy.kernel_retention_unit if policy else DEFAULT_KERNEL_RETENTION_UNIT,
    )
    return {"ipmi": ipmi_minutes, "kernel": kernel_minutes}


class QueryError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _get_node(db: Session, node_id: int) -> tuple[Node, Cluster]:
    node = assets_crud.get_node(db, node_id)
    if node is None:
        raise QueryError(404, "节点不存在")
    cluster = assets_crud.get_cluster(db, node.cluster_id)
    if cluster is None:
        raise QueryError(404, "集群不存在")
    return node, cluster


def _time_range(
    start: datetime | None, end: datetime | None, default_window: timedelta
) -> tuple[datetime, datetime]:
    normalized_end = _as_utc(end) or utc_now()
    normalized_start = _as_utc(start) or normalized_end - default_window
    if normalized_start >= normalized_end:
        raise QueryError(422, "起始时间必须早于结束时间")
    return normalized_start, normalized_end


def _state_contains(state: str | None, keywords: tuple[str, ...]) -> bool:
    if not state:
        return False
    value = state.lower()
    return any(keyword in value for keyword in keywords)


def dashboard_summary(db: Session) -> schemas.DashboardSummary:
    now = utc_now()
    since = now - timedelta(hours=24)
    statistics = crud.global_statistics(db)
    risks, risk_nodes, _ = crud.global_risk_statistics(db)
    alerts_pending, alerts_recent = crud.alert_statistics(db, since)
    runs_recent, runs_failed = crud.collect_statistics(db, since)
    return schemas.DashboardSummary(
        generated_at=now,
        **statistics,
        active_risk_events=sum(risks.values()),
        risk_nodes=risk_nodes,
        risks_by_severity={severity: risks.get(severity, 0) for severity in SEVERITIES},
        alerts_pending=alerts_pending,
        alerts_last_24h=alerts_recent,
        collect_runs_last_24h=runs_recent,
        collect_failed_last_24h=runs_failed,
    )


def _latest_metrics(db: Session, node_id: int) -> schemas.NodeMetricsSnapshot | None:
    cpu = crud.latest_cpu(db, node_id)
    memory = crud.latest_mem(db, node_id)
    _, filesystems = crud.snapshot_rows(
        db, metrics.FsMetric, node_id, metrics.FsMetric.mount_point
    )
    _, disk_io = crud.snapshot_rows(
        db, metrics.DiskIoMetric, node_id, metrics.DiskIoMetric.device
    )
    _, network = crud.snapshot_rows(
        db, metrics.NicMetric, node_id, metrics.NicMetric.iface
    )
    if (
        cpu is None
        and memory is None
        and not filesystems
        and not disk_io
        and not network
    ):
        return None
    return schemas.NodeMetricsSnapshot(
        cpu=schemas.CpuSnapshot.model_validate(cpu) if cpu is not None else None,
        memory=schemas.MemSnapshot.model_validate(memory)
        if memory is not None
        else None,
        filesystems=[schemas.FsSnapshot.model_validate(row) for row in filesystems],
        disk_io=[schemas.DiskIoSnapshot.model_validate(row) for row in disk_io],
        network=[schemas.NicSnapshot.model_validate(row) for row in network],
    )


def _raid_snapshot(db: Session, node_id: int) -> schemas.RaidSnapshot:
    collected_at, controllers, vds, pds = crud.raid_snapshot(db, node_id)
    controllers_read = [
        schemas.RaidControllerRead(
            id=controller.id,
            tool=controller.tool,
            controller_index=controller.controller_index,
            model=controller.model,
            vendor=controller.vendor,
            serial=controller.serial,
            firmware_version=controller.firmware_version,
            driver_version=controller.driver_version,
            status=controller.status,
            temperature_c=controller.temperature_c,
            cache_mode=controller.cache_mode,
            battery_state=controller.battery_state,
            vd_count=controller.vd_count,
            pd_count=controller.pd_count,
            virtual_disks=[
                schemas.RaidVdRead.model_validate(vd)
                for vd in vds.get(controller.id, [])
            ],
            physical_disks=[
                schemas.RaidPdRead.model_validate(pd)
                for pd in pds.get(controller.id, [])
            ],
        )
        for controller in controllers
    ]
    all_vds = [vd for controller_id in vds for vd in vds[controller_id]]
    all_pds = [pd for controller_id in pds for pd in pds[controller_id]]
    vd_degraded = sum(1 for vd in all_vds if _state_contains(vd.state, ("degrad",)))
    vd_offline = sum(1 for vd in all_vds if _state_contains(vd.state, ("offline",)))
    pd_failed = sum(
        1 for pd in all_pds if _state_contains(pd.state, PD_FAILED_KEYWORDS)
    )
    pd_predictive = sum(1 for pd in all_pds if pd.predictive_failure is True)
    if not controllers_read:
        health = "unknown"
    elif pd_failed or vd_degraded or vd_offline:
        health = "critical"
    elif pd_predictive:
        health = "warning"
    else:
        health = "healthy"
    return schemas.RaidSnapshot(
        node_id=node_id,
        collected_at=collected_at,
        controllers=controllers_read,
        vd_total=len(all_vds),
        pd_total=len(all_pds),
        pd_failed=pd_failed,
        pd_predictive_failure=pd_predictive,
        vd_degraded=vd_degraded,
        vd_offline=vd_offline,
        health=health,
    )


def _needs_attention(row: metrics.ServiceStatus) -> bool:
    state = (row.active_state or "").lower()
    if state in {"failed", "activating"}:
        return True
    return bool(
        row.is_critical
        and (row.enabled_state or "").lower() == "enabled"
        and state != "active"
    )


def _service_summary(
    rows: list[metrics.ServiceStatus], collected_at: datetime | None
) -> schemas.ServiceSummary:
    running = sum(1 for row in rows if (row.active_state or "").lower() == "active")
    failed = sum(1 for row in rows if (row.active_state or "").lower() == "failed")
    inactive = sum(1 for row in rows if (row.active_state or "").lower() == "inactive")
    critical_total = sum(1 for row in rows if row.is_critical)
    critical_not_running = sum(
        1
        for row in rows
        if row.is_critical and (row.active_state or "").lower() != "active"
    )
    attention = sum(1 for row in rows if _needs_attention(row))
    return schemas.ServiceSummary(
        total=len(rows),
        running=running,
        failed=failed,
        inactive=inactive,
        critical_total=critical_total,
        critical_not_running=critical_not_running,
        attention=attention,
        collected_at=collected_at,
    )


def _kernel_event_summary(
    db: Session, node_id: int, start: datetime | None = None
) -> schemas.KernelEventSummary:
    filters = crud.kernel_event_filters(node_id, start, None, None, None)
    total, by_severity, by_category, last_event_at = crud.kernel_event_summary(
        db, filters
    )
    return schemas.KernelEventSummary(
        total=total,
        by_severity=by_severity,
        by_category=by_category,
        last_event_at=last_event_at,
    )


def node_custom_outputs(db: Session, node_id: int) -> schemas.CustomOutputList:
    _get_node(db, node_id)
    collected_at, rows = crud.custom_output_snapshot(db, node_id)
    return schemas.CustomOutputList(
        node_id=node_id,
        collected_at=collected_at,
        items=[schemas.CustomOutputRead.model_validate(row) for row in rows],
    )


def node_ipmi_events(
    db: Session, node_id: int, window: str | None = None
) -> schemas.IpmiEventList:
    node, _ = _get_node(db, node_id)
    retention = _retention_window(db, node)
    if window is not None:
        window_minutes = EVENT_WINDOW_MINUTES.get(window, retention["ipmi"])
    else:
        window_minutes = retention["ipmi"]
    cutoff = utc_now() - timedelta(minutes=window_minutes)
    collected_at, rows = crud.ipmi_snapshot(db, node_id, cutoff)
    order = {severity: index for index, severity in enumerate(SEVERITIES)}
    items = [
        schemas.IpmiEventRead.model_validate(row)
        for row in sorted(
            rows,
            key=lambda row: (
                order.get(row.severity or "P3", len(SEVERITIES)),
                row.record_id,
            ),
        )
    ]
    by_severity: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for row in rows:
        severity = row.severity or "unclassified"
        category = row.category or "other"
        by_severity[severity] = by_severity.get(severity, 0) + 1
        by_category[category] = by_category.get(category, 0) + 1
    return schemas.IpmiEventList(
        node_id=node_id,
        summary=schemas.IpmiEventSummary(
            total=len(rows),
            by_severity=by_severity,
            by_category=by_category,
            collected_at=collected_at,
        ),
        items=items,
        window_minutes=window_minutes,
        retention_minutes=retention["ipmi"],
    )


def _node_risk_summary(db: Session, node_id: int) -> schemas.NodeRiskSummary:
    counts, last_triggered = crud.node_risk_statistics(db, node_id)
    return schemas.NodeRiskSummary(
        active_risk_events=sum(counts.values()),
        risks_by_severity={
            severity: counts.get(severity, 0) for severity in SEVERITIES
        },
        last_risk_at=last_triggered,
    )


def node_overview(db: Session, node_id: int) -> schemas.NodeOverview:
    node, cluster = _get_node(db, node_id)
    collected_at, services = crud.service_snapshot(db, node_id)
    retention = _retention_window(db, node)
    kernel_start = utc_now() - timedelta(minutes=retention["kernel"])
    run = crud.latest_run(db, node_id)
    return schemas.NodeOverview(
        node_id=node.id,
        cluster_id=cluster.id,
        cluster_code=cluster.cluster_code,
        cluster_name=cluster.name,
        hostname=node.hostname,
        ip=node.ip,
        ssh_user=node.ssh_user,
        status=node.status,
        monitor_enabled=node.monitor_enabled,
        node_role=node.node_role,
        rack=node.rack,
        room=node.room,
        tags=node.tags,
        last_collect_at=node.last_collect_at,
        last_collect_status=node.last_collect_status,
        last_collect_error=node.last_collect_error,
        latest_metrics=_latest_metrics(db, node_id),
        raid=_raid_snapshot(db, node_id),
        services=_service_summary(services, collected_at),
        kernel_events=_kernel_event_summary(db, node_id, kernel_start),
        risks=_node_risk_summary(db, node_id),
        latest_run=schemas.CollectRunBrief.model_validate(run)
        if run is not None
        else None,
    )


def node_metrics(
    db: Session,
    node_id: int,
    start: datetime | None,
    end: datetime | None,
    limit: int,
) -> schemas.NodeMetricsSeries:
    _get_node(db, node_id)
    start_time, end_time = _time_range(start, end, timedelta(hours=1))
    return schemas.NodeMetricsSeries(
        node_id=node_id,
        start_time=start_time,
        end_time=end_time,
        cpu=[
            schemas.CpuMetricPoint.model_validate(row)
            for row in crud.cpu_series(db, node_id, start_time, end_time, limit)
        ],
        memory=[
            schemas.MemMetricPoint.model_validate(row)
            for row in crud.mem_series(db, node_id, start_time, end_time, limit)
        ],
        filesystems=[
            schemas.FsMetricPoint.model_validate(row)
            for row in crud.fs_series(db, node_id, start_time, end_time, limit)
        ],
        disk_io=[
            schemas.DiskIoMetricPoint.model_validate(row)
            for row in crud.disk_io_series(db, node_id, start_time, end_time, limit)
        ],
        network=[
            schemas.NicMetricPoint.model_validate(row)
            for row in crud.nic_series(db, node_id, start_time, end_time, limit)
        ],
        current=_latest_metrics(db, node_id),
    )


def node_raid(db: Session, node_id: int) -> schemas.RaidSnapshot:
    _get_node(db, node_id)
    return _raid_snapshot(db, node_id)


def node_services(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    view: str = "all",
    keyword: str | None = None,
) -> schemas.ServiceStatusList:
    _get_node(db, node_id)
    collected_at, rows = crud.service_snapshot(db, node_id)
    filtered = list(rows)
    if keyword and keyword.strip():
        needle = keyword.strip().lower()
        filtered = [
            row
            for row in filtered
            if needle in (row.service_name or "").lower()
            or needle in (row.display_name or "").lower()
        ]
    if view == "attention":
        filtered = [row for row in filtered if _needs_attention(row)]
    elif view == "failed":
        filtered = [
            row for row in filtered if (row.active_state or "").lower() == "failed"
        ]
    elif view == "critical":
        filtered = [row for row in filtered if row.is_critical]
    offset = (page - 1) * page_size
    items = [
        schemas.ServiceStatusRead.model_validate(row)
        for row in filtered[offset : offset + page_size]
    ]
    return schemas.ServiceStatusList(
        node_id=node_id,
        summary=_service_summary(rows, collected_at),
        items=items,
        total=len(filtered),
        page=page,
        page_size=page_size,
    )


def node_kernel_events(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    start: datetime | None,
    end: datetime | None,
    severity: str | None,
    category: str | None,
    window: str | None = None,
) -> schemas.KernelEventList:
    node, _ = _get_node(db, node_id)
    retention = _retention_window(db, node)
    start_time = _as_utc(start)
    end_time = _as_utc(end)
    if window is not None:
        window_minutes = EVENT_WINDOW_MINUTES.get(window, retention["kernel"])
    else:
        window_minutes = retention["kernel"]
    if start_time is None:
        start_time = utc_now() - timedelta(minutes=window_minutes)
    filters = crud.kernel_event_filters(
        node_id,
        start_time,
        end_time,
        severity,
        category,
    )
    total, by_severity, by_category, last_event_at = crud.kernel_event_summary(
        db, filters
    )
    rows, _ = crud.kernel_event_page(db, filters, page, page_size)
    items: list[schemas.KernelEventRead] = []
    for row in rows:
        item = schemas.KernelEventRead.model_validate(row)
        meta = KERNEL_RISK_CATALOG.get(row.normalized_code or "")
        if meta is not None:
            item = item.model_copy(
                update={
                    "risk_title": meta["title"],
                    "risk_impact": meta["impact"],
                    "risk_advice": meta["advice"],
                }
            )
        items.append(item)
    return schemas.KernelEventList(
        node_id=node_id,
        summary=schemas.KernelEventSummary(
            total=total,
            by_severity=by_severity,
            by_category=by_category,
            last_event_at=last_event_at,
        ),
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        window_minutes=window_minutes,
        retention_minutes=retention["kernel"],
    )


def node_collect_runs(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    status: str | None,
    trigger_type: str | None,
    start: datetime | None,
    end: datetime | None,
) -> schemas.Page[schemas.CollectRunRead]:
    _get_node(db, node_id)
    rows, total = crud.collect_run_page(
        db,
        node_id,
        page,
        page_size,
        status,
        trigger_type,
        _as_utc(start),
        _as_utc(end),
    )
    return schemas.Page(
        items=[schemas.CollectRunRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def node_risk_events(
    db: Session,
    node_id: int,
    page: int,
    page_size: int,
    status: str | None,
    severity: str | None,
    rule_id: int | None,
    start: datetime | None,
    end: datetime | None,
) -> schemas.Page[RiskEventSummary]:
    _get_node(db, node_id)
    rows, total = crud.risk_event_page(
        db,
        node_id,
        page,
        page_size,
        status,
        severity,
        rule_id,
        _as_utc(start),
        _as_utc(end),
    )
    from app.services.risk import METRIC_LABELS, metric_info

    items = []
    for event, rule_code, rule_name in rows:
        info = metric_info(event.metric_code)
        items.append(
            RiskEventSummary.model_validate(event).model_copy(
                update={
                    "rule_code": rule_code,
                    "rule_name": rule_name,
                    "metric_label": METRIC_LABELS.get(
                        event.metric_code, event.metric_code
                    ),
                    "metric_unit": info.unit if info is not None else None,
                    "dimension_label": info.dimension_label if info else None,
                }
            )
        )
    return schemas.Page(items=items, total=total, page=page, page_size=page_size)
