from datetime import datetime
from typing import Literal

from pydantic import BaseModel

AttentionReason = Literal["never_collected", "collect_failed", "stale", "risk"]
MonitorHealth = Literal["healthy", "warning", "critical", "unknown"]


class MonitorAttentionNode(BaseModel):
    node_id: int
    hostname: str
    ip: str
    cluster_id: int
    cluster_code: str
    cluster_name: str
    reason: AttentionReason
    max_severity: str | None
    last_collect_at: datetime | None
    last_collect_status: str | None


class EnvHealthSummary(BaseModel):
    env: str
    cluster_count: int
    node_total: int
    monitored_nodes: int
    fresh_nodes: int
    stale_nodes: int
    never_collected_nodes: int
    collect_failed_nodes: int
    collect_failed_24h: int
    risk_nodes: int
    risks_by_severity: dict[str, int]
    health: MonitorHealth
    attention_nodes: list[MonitorAttentionNode]


class MonitorHealthRead(BaseModel):
    generated_at: datetime
    stale_factor: int
    attention_limit: int
    environments: list[EnvHealthSummary]
