from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.crud import monitor as crud
from app.db.base import utc_now
from app.schemas import monitor as schemas

STALE_FACTOR = 3
ATTENTION_LIMIT = 10
SEVERITIES = ("P0", "P1", "P2", "P3")
ENV_ORDER = ("prod", "staging", "test")
SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
REASON_RANK = {
    "never_collected": 0,
    "collect_failed": 1,
    "stale": 2,
    "risk": 3,
}
DEFAULT_INTERVAL_SEC = 300


def _effective_interval(row: Any) -> int:
    if row.policy_interval_sec is not None and row.policy_enabled is not False:
        return max(int(row.policy_interval_sec), 1)
    return max(int(row.collect_interval_sec or DEFAULT_INTERVAL_SEC), 1)


def _max_severity(severities: dict[str, int]) -> str | None:
    present = [severity for severity in severities if severities[severity]]
    return min(present, key=lambda item: SEVERITY_RANK[item]) if present else None


def _node_reason(
    row: Any, severities: dict[str, int], now: Any
) -> str | None:
    if not row.monitor_enabled:
        return None
    if row.last_collect_at is None:
        return "never_collected"
    if row.last_collect_status == "failed":
        return "collect_failed"
    interval = _effective_interval(row)
    if now - row.last_collect_at > timedelta(seconds=interval * STALE_FACTOR):
        return "stale"
    severity = _max_severity(severities)
    if severity in ("P0", "P1"):
        return "risk"
    return None


def _env_health(
    monitored: int, stale_like: int, severities: dict[str, int]
) -> str:
    if monitored == 0:
        return "unknown"
    if severities.get("P0"):
        return "critical"
    if stale_like / monitored > 0.2:
        return "critical"
    if severities.get("P1") or severities.get("P2") or stale_like:
        return "warning"
    return "healthy"


def _env_sort_key(env: str) -> tuple[int, str]:
    if env in ENV_ORDER:
        return (ENV_ORDER.index(env), env)
    return (len(ENV_ORDER), env)


def environment_health(
    db: Session, env: str | None = None
) -> schemas.MonitorHealthRead:
    now = utc_now()
    rows = crud.monitored_node_rows(db)
    if env is not None:
        rows = [row for row in rows if row.env == env]
    node_risk: dict[int, dict[str, int]] = {}
    for node_id, severity, count in crud.active_risk_rows(db):
        node_risk.setdefault(int(node_id), {})[str(severity)] = int(count)
    failed_counts = {
        int(node_id): int(count)
        for node_id, count in crud.failed_run_rows(db, now - timedelta(hours=24))
    }
    grouped: dict[str, list[Any]] = {}
    for row in rows:
        grouped.setdefault(row.env or "unknown", []).append(row)

    environments: list[schemas.EnvHealthSummary] = []
    for env_name in sorted(grouped, key=_env_sort_key):
        env_rows = grouped[env_name]
        severities: dict[str, int] = {severity: 0 for severity in SEVERITIES}
        attention: list[schemas.MonitorAttentionNode] = []
        monitored = fresh = stale = never = failed = 0
        for row in env_rows:
            node_severities = node_risk.get(int(row.node_id), {})
            for severity, count in node_severities.items():
                severities[severity] = severities.get(severity, 0) + count
            if not row.monitor_enabled:
                continue
            monitored += 1
            reason = _node_reason(row, node_severities, now)
            if reason is None:
                fresh += 1
                continue
            if reason == "never_collected":
                never += 1
            elif reason == "stale":
                stale += 1
            elif reason == "collect_failed":
                failed += 1
            attention.append(
                schemas.MonitorAttentionNode(
                    node_id=int(row.node_id),
                    hostname=row.hostname,
                    ip=row.ip,
                    cluster_id=int(row.cluster_id),
                    cluster_code=row.cluster_code,
                    cluster_name=row.cluster_name,
                    reason=reason,
                    max_severity=_max_severity(node_severities),
                    last_collect_at=row.last_collect_at,
                    last_collect_status=row.last_collect_status,
                )
            )
        attention.sort(
            key=lambda item: (
                SEVERITY_RANK.get(item.max_severity or "", len(SEVERITY_RANK)),
                REASON_RANK[item.reason],
                item.node_id,
            )
        )
        environments.append(
            schemas.EnvHealthSummary(
                env=env_name,
                cluster_count=len({int(row.cluster_id) for row in env_rows}),
                node_total=len(env_rows),
                monitored_nodes=monitored,
                fresh_nodes=fresh,
                stale_nodes=stale,
                never_collected_nodes=never,
                collect_failed_nodes=failed,
                collect_failed_24h=sum(
                    failed_counts.get(int(row.node_id), 0) for row in env_rows
                ),
                risk_nodes=sum(
                    1 for row in env_rows if node_risk.get(int(row.node_id))
                ),
                risks_by_severity=severities,
                health=_env_health(monitored, stale + never, severities),
                attention_nodes=attention[:ATTENTION_LIMIT],
            )
        )
    return schemas.MonitorHealthRead(
        generated_at=now,
        stale_factor=STALE_FACTOR,
        attention_limit=ATTENTION_LIMIT,
        environments=environments,
    )
