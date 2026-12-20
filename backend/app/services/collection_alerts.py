from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.registry import Command
from app.crud import risk as risk_crud
from app.db.base import utc_now
from app.models.assets import CollectPolicy, CollectRun, CollectRunItem, Node
from app.models.metrics import IpmiEvent, KernelEvent
from app.models.risk import RiskEvent, RiskRule
from app.services.notify import create_alert_for_event

SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
SEVERITIES = ("P0", "P1", "P2", "P3")


def _event_model(item_key: str, command: Command | None) -> Any:
    parser = command.parser if command is not None else ""
    if item_key == "ipmi_sel" or parser == "ipmi_sel":
        return IpmiEvent
    if item_key in {"dmesg", "journal_err"} or parser in {"dmesg", "log_events"}:
        return KernelEvent
    return None


def _event_text(event: Any) -> str:
    if isinstance(event, IpmiEvent):
        return f"{event.sensor} {event.event_type} {event.direction or ''} {event.raw_line}"
    return event.raw_line or ""


def _event_evidence(event: Any) -> dict[str, Any]:
    if isinstance(event, IpmiEvent):
        return {
            "source": "ipmi_sel",
            "record_id": event.record_id,
            "event_time": event.event_time_text,
            "sensor": event.sensor,
            "event_type": event.event_type,
            "direction": event.direction,
            "category": event.category,
            "raw_line": event.raw_line,
            "fingerprint": event.fingerprint,
        }
    return {
        "source": "log_event",
        "category": event.category,
        "severity": event.severity,
        "normalized_code": event.normalized_code,
        "raw_line": event.raw_line,
        "fingerprint": event.fingerprint,
    }


def _ensure_backing_rule(
    db: Session, policy: CollectPolicy, rule: dict[str, Any], enabled: bool
) -> RiskRule:
    rule_code = f"tpl_{policy.id}_{rule['id']}"
    scope_id = None if policy.scope_type == "global" else policy.scope_id
    parameters = {
        "template_id": policy.id,
        "template_name": policy.name,
        "alert_rule_id": rule["id"],
        "item_key": rule["item_key"],
        "min_severity": rule.get("min_severity", "P1"),
        "keywords": rule.get("keywords", ""),
        "only_new": bool(rule.get("only_new", True)),
    }
    existing = risk_crud.get_rule_by_code(db, rule_code)
    if existing is not None:
        existing.name = f"[模板] {rule['name']}"[:128]
        existing.severity = rule.get("min_severity", "P1")
        existing.enabled = enabled
        existing.scope_type = policy.scope_type
        existing.scope_id = scope_id
        existing.parameters_json = parameters
        existing.description = f"由采集模板“{policy.name}”事件告警规则生成"[:512]
        existing.version += 1
        return existing
    return risk_crud.insert_rule(
        db,
        {
            "rule_code": rule_code[:32],
            "name": f"[模板] {rule['name']}"[:128],
            "metric_code": "template_event_count",
            "operator": "gt",
            "threshold_value": Decimal(0),
            "duration_sec": 0,
            "compare_window_sec": 0,
            "severity": rule.get("min_severity", "P1"),
            "scope_type": policy.scope_type,
            "scope_id": scope_id,
            "dedup_window_sec": 300,
            "silence_window_sec": 1800,
            "enabled": enabled,
            "description": f"由采集模板“{policy.name}”事件告警规则生成"[:512],
            "created_by": None,
            "version": 1,
            "parameters_json": parameters,
        },
    )


def evaluate_template_alerts(
    db: Session,
    node: Node,
    run_id: int,
    policy: CollectPolicy,
    command_map: dict[str, Command],
) -> int:
    rules = policy.alert_rules_json if isinstance(policy.alert_rules_json, list) else []
    if not rules:
        return 0
    now = utc_now()
    created_count = 0
    for rule in rules:
        if not isinstance(rule, dict) or not rule.get("id"):
            continue
        item_key = str(rule.get("item_key", ""))
        model = _event_model(item_key, command_map.get(item_key))
        if model is None:
            continue
        backing = _ensure_backing_rule(db, policy, rule, bool(rule.get("enabled", True)))
        db.commit()
        if not rule.get("enabled", True) or not backing.enabled:
            continue
        current = list(
            db.scalars(
                select(model).where(
                    model.node_id == node.id,
                    model.run_id == run_id,
                )
            ).all()
        )
        if not current:
            continue
        threshold = SEVERITY_RANK.get(rule.get("min_severity", "P1"), 1)
        keywords = [
            keyword.strip().lower()
            for keyword in str(rule.get("keywords", "")).split(",")
            if keyword.strip()
        ]
        matching = []
        for event in current:
            rank = SEVERITY_RANK.get(event.severity or "", 3)
            if rank > threshold:
                continue
            if keywords and not any(
                keyword in _event_text(event).lower() for keyword in keywords
            ):
                continue
            matching.append(event)
        if not matching:
            continue
        if bool(rule.get("only_new", True)):
            current_run = db.get(CollectRun, run_id)
            if current_run is None:
                continue
            previous_run_id = db.scalar(
                select(CollectRunItem.run_id)
                .join(CollectRun, CollectRun.id == CollectRunItem.run_id)
                .where(
                    CollectRun.node_id == node.id,
                    CollectRun.id != run_id,
                    CollectRun.started_at <= current_run.started_at,
                    CollectRunItem.command_key == item_key,
                    CollectRunItem.parse_status == "success",
                )
                .order_by(CollectRun.started_at.desc(), CollectRun.id.desc())
                .limit(1)
            )
            if previous_run_id is None:
                continue
            previous_fingerprints = set(
                db.scalars(
                    select(model.fingerprint).where(
                        model.node_id == node.id,
                        model.run_id == previous_run_id,
                    )
                ).all()
            )
            matching = [
                event
                for event in matching
                if event.fingerprint not in previous_fingerprints
            ]
        for event in matching:
            dimension = f"{item_key[:48]}:{event.fingerprint[:64]}"
            active = risk_crud.get_active_event(
                db, node.id, backing.id, dimension
            )
            evidence = {
                "source": "template_event_rule",
                "policy_id": policy.id,
                "policy_version": policy.version,
                "alert_rule": {
                    "id": rule["id"],
                    "name": rule.get("name", ""),
                    "item_key": item_key,
                    "min_severity": rule.get("min_severity", "P1"),
                    "keywords": rule.get("keywords", ""),
                    "only_new": bool(rule.get("only_new", True)),
                },
                "event": _event_evidence(event),
                "triggered_at": now.isoformat(),
            }
            if active is not None:
                active.last_triggered_at = now
                active.trigger_count += 1
                active.run_id = run_id
                active.evidence_json = evidence
                db.commit()
                continue
            severity = (
                event.severity
                if event.severity in SEVERITY_RANK
                else backing.severity
            )
            rule_snapshot = {
                "rule_code": backing.rule_code,
                "name": backing.name,
                "metric_code": backing.metric_code,
                "severity": backing.severity,
                "scope_type": backing.scope_type,
                "scope_id": backing.scope_id,
                "parameters_json": backing.parameters_json,
                "version": backing.version,
            }
            created = risk_crud.insert_event(
                db,
                {
                    "event_no": f"RE{now:%Y%m%d%H%M%S}{uuid4().hex[:6]}",
                    "dedup_key": uuid4().hex,
                    "cluster_id": node.cluster_id,
                    "node_id": node.id,
                    "rule_id": backing.id,
                    "rule_version": backing.version,
                    "rule_snapshot": rule_snapshot,
                    "metric_code": "template_event_count",
                    "dimension": dimension,
                    "current_value": Decimal(1),
                    "baseline_value": Decimal(0),
                    "deviation_ratio": None,
                    "risk_score": Decimal("80.00"),
                    "severity": severity,
                    "status": "open",
                    "first_triggered_at": now,
                    "last_triggered_at": now,
                    "trigger_count": 1,
                    "run_id": run_id,
                    "evidence_json": evidence,
                },
            )
            db.commit()
            db.refresh(created)
            created_count += 1
            try:
                create_alert_for_event(db, created, node, backing, node.cluster_id)
                db.commit()
            except Exception:
                db.rollback()
    return created_count
