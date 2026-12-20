from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models.assets import Cluster, CollectPolicy, Node, NodeCredential
from app.models.risk import RiskEvent


def get_cluster(db: Session, cluster_id: int) -> Cluster | None:
    return db.scalar(
        select(Cluster).where(Cluster.id == cluster_id, Cluster.deleted_flag == 0)
    )


def list_clusters(
    db: Session, page: int, page_size: int, env: str | None, status: bool | None
) -> tuple[Sequence[Cluster], int]:
    query = select(Cluster).where(Cluster.deleted_flag == 0)
    if env is not None:
        query = query.where(Cluster.env == env)
    if status is not None:
        query = query.where(Cluster.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Cluster.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def insert_cluster(db: Session, values: dict[str, Any]) -> Cluster:
    cluster = Cluster(**values)
    db.add(cluster)
    db.flush()
    return cluster


def update_cluster(cluster: Cluster, values: dict[str, Any], db: Session) -> Cluster:
    for key, value in values.items():
        setattr(cluster, key, value)
    db.flush()
    return cluster


def count_active_cluster_nodes(db: Session, cluster_id: int) -> int:
    return db.scalar(
        select(func.count(Node.id)).where(
            Node.cluster_id == cluster_id, Node.deleted_flag == 0
        )
    ) or 0


def soft_delete_cluster(db: Session, cluster: Cluster) -> None:
    cluster.deleted_flag = cluster.id
    cluster.deleted_at = utc_now()
    cluster.status = False
    db.flush()


def get_node(db: Session, node_id: int) -> Node | None:
    return db.scalar(
        select(Node)
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(Node.id == node_id, Node.deleted_flag == 0, Cluster.deleted_flag == 0)
    )


def list_nodes(
    db: Session,
    page: int,
    page_size: int,
    cluster_id: int | None,
    status: str | None,
    monitor_enabled: bool | None,
) -> tuple[Sequence[Node], int]:
    query = (
        select(Node)
        .join(Cluster, Cluster.id == Node.cluster_id)
        .where(Node.deleted_flag == 0, Cluster.deleted_flag == 0)
    )
    if cluster_id is not None:
        query = query.where(Node.cluster_id == cluster_id)
    if status is not None:
        query = query.where(Node.status == status)
    if monitor_enabled is not None:
        query = query.where(Node.monitor_enabled == monitor_enabled)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Node.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def insert_node(db: Session, values: dict[str, Any]) -> Node:
    node = Node(**values)
    db.add(node)
    db.flush()
    return node


def insert_credential(db: Session, values: dict[str, Any]) -> None:
    db.add(NodeCredential(**values))
    db.flush()


def update_node(db: Session, node: Node, values: dict[str, Any]) -> None:
    for key, value in values.items():
        setattr(node, key, value)
    db.flush()


def get_credential(db: Session, node_id: int) -> NodeCredential | None:
    return db.scalar(select(NodeCredential).where(NodeCredential.node_id == node_id))


def soft_delete_node(db: Session, node: Node) -> None:
    node.deleted_flag = node.id
    node.deleted_at = utc_now()
    db.flush()


def deactivate_credential(db: Session, node_id: int) -> None:
    credential = get_credential(db, node_id)
    if credential is not None:
        credential.is_active = False
        db.flush()


def update_credential(
    db: Session, credential: NodeCredential, values: dict[str, Any]
) -> None:
    for key, value in values.items():
        setattr(credential, key, value)
    db.flush()


def get_policy(db: Session, policy_id: int) -> CollectPolicy | None:
    return db.get(CollectPolicy, policy_id)


def node_statistics(db: Session, cluster_id: int) -> dict[str, Any]:
    filters = (Node.cluster_id == cluster_id, Node.deleted_flag == 0)
    statuses = {
        status: count
        for status, count in db.execute(
            select(Node.status, func.count(Node.id))
            .where(*filters)
            .group_by(Node.status)
        ).all()
    }
    monitored = (
        db.scalar(
            select(func.count(Node.id)).where(*filters, Node.monitor_enabled.is_(True))
        )
        or 0
    )
    resources = db.execute(
        select(
            func.coalesce(func.sum(Node.cpu_cores), 0),
            func.coalesce(func.sum(Node.mem_total_kb), 0),
            func.max(Node.last_collect_at),
        ).where(*filters)
    ).one()
    last_collect_at: datetime | None = resources[2]
    return {
        "total_nodes": sum(statuses.values()),
        "online_nodes": statuses.get("online", 0),
        "offline_nodes": statuses.get("offline", 0),
        "unknown_nodes": sum(
            count
            for status, count in statuses.items()
            if status not in {"online", "offline"}
        ),
        "monitored_nodes": monitored,
        "cpu_cores_total": int(resources[0]),
        "mem_total_kb": int(resources[1]),
        "last_collect_at": last_collect_at,
    }


def active_risk_statistics(db: Session, cluster_id: int) -> tuple[dict[str, int], int]:
    filters = (
        RiskEvent.cluster_id == cluster_id,
        RiskEvent.status.in_(("open", "acked")),
        Node.deleted_flag == 0,
        Node.cluster_id == cluster_id,
    )
    counts = {
        severity: count
        for severity, count in db.execute(
            select(RiskEvent.severity, func.count(RiskEvent.id))
            .join(Node, Node.id == RiskEvent.node_id)
            .where(*filters)
            .group_by(RiskEvent.severity)
        ).all()
    }
    nodes = (
        db.scalar(
            select(func.count(func.distinct(RiskEvent.node_id)))
            .join(Node, Node.id == RiskEvent.node_id)
            .where(*filters)
        )
        or 0
    )
    return counts, nodes
