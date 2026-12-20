from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.assets import Cluster, CollectPolicy, CollectRun, Node
from app.models.risk import RiskEvent


def monitored_node_rows(db: Session) -> list[Any]:
    rows = db.execute(
        select(
            Node.id.label("node_id"),
            Node.hostname,
            Node.ip,
            Node.cluster_id,
            Node.monitor_enabled,
            Node.collect_interval_sec,
            Node.last_collect_at,
            Node.last_collect_status,
            Cluster.env,
            Cluster.cluster_code,
            Cluster.name.label("cluster_name"),
            CollectPolicy.interval_sec.label("policy_interval_sec"),
            CollectPolicy.enabled.label("policy_enabled"),
        )
        .join(Cluster, Cluster.id == Node.cluster_id)
        .outerjoin(CollectPolicy, CollectPolicy.id == Node.collect_policy_id)
        .where(
            Node.deleted_flag == 0,
            Node.deleted_at.is_(None),
            Cluster.deleted_flag == 0,
            Cluster.deleted_at.is_(None),
        )
        .order_by(Node.id)
    ).all()
    return list(rows)


def active_risk_rows(db: Session) -> list[Any]:
    rows = db.execute(
        select(
            RiskEvent.node_id,
            RiskEvent.severity,
            func.count(RiskEvent.id),
        )
        .join(Node, Node.id == RiskEvent.node_id)
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(
            RiskEvent.status.in_(("open", "acked")),
            Node.deleted_flag == 0,
            Cluster.deleted_flag == 0,
        )
        .group_by(RiskEvent.node_id, RiskEvent.severity)
    ).all()
    return list(rows)


def failed_run_rows(db: Session, since: datetime) -> list[Any]:
    rows = db.execute(
        select(CollectRun.node_id, func.count(CollectRun.id))
        .where(CollectRun.started_at >= since, CollectRun.status == "failed")
        .group_by(CollectRun.node_id)
    ).all()
    return list(rows)
