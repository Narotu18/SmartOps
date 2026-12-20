from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.risk import (
    AlertRecord,
    AlertSilence,
    DingtalkRobot,
    MetricBaseline,
    RiskEvent,
    RiskRule,
)


def list_rules(
    db: Session,
    page: int,
    page_size: int,
    enabled: bool | None,
    metric_code: str | None,
    scope_type: str | None,
    severity: str | None,
) -> tuple[Sequence[RiskRule], int]:
    query = select(RiskRule).where(
        RiskRule.metric_code != "template_event_count",
        RiskRule.deleted_flag.is_(False),
    )
    if enabled is not None:
        query = query.where(RiskRule.enabled.is_(enabled))
    if metric_code is not None:
        query = query.where(RiskRule.metric_code == metric_code)
    if scope_type is not None:
        query = query.where(RiskRule.scope_type == scope_type)
    if severity is not None:
        query = query.where(RiskRule.severity == severity)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(RiskRule.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def get_rule(db: Session, rule_id: int) -> RiskRule | None:
    return db.get(RiskRule, rule_id)


def get_rule_by_code(db: Session, rule_code: str) -> RiskRule | None:
    return db.scalar(select(RiskRule).where(RiskRule.rule_code == rule_code))


def insert_rule(db: Session, values: dict[str, Any]) -> RiskRule:
    rule = RiskRule(**values)
    db.add(rule)
    db.flush()
    return rule


def rules_for_node(db: Session, cluster_id: int, node_id: int) -> list[RiskRule]:
    rows = db.scalars(
        select(RiskRule)
        .where(
            RiskRule.enabled.is_(True),
            RiskRule.deleted_flag.is_(False),
            RiskRule.metric_code != "template_event_count",
        )
        .order_by(RiskRule.id)
    ).all()
    return [
        rule
        for rule in rows
        if rule.scope_type == "global"
        or (rule.scope_type == "cluster" and rule.scope_id == cluster_id)
        or (rule.scope_type == "node" and rule.scope_id == node_id)
    ]


def get_active_event(
    db: Session, node_id: int, rule_id: int, dimension: str
) -> RiskEvent | None:
    return db.scalar(
        select(RiskEvent)
        .where(
            RiskEvent.node_id == node_id,
            RiskEvent.rule_id == rule_id,
            RiskEvent.dimension == dimension,
            RiskEvent.status.in_(("open", "acked")),
        )
        .order_by(RiskEvent.id.desc())
        .limit(1)
    )


def get_event(db: Session, event_id: int) -> RiskEvent | None:
    return db.get(RiskEvent, event_id)


def insert_event(db: Session, values: dict[str, Any]) -> RiskEvent:
    event = RiskEvent(**values)
    db.add(event)
    db.flush()
    return event


def list_alerts(
    db: Session,
    page: int,
    page_size: int,
    node_id: int | None,
    cluster_id: int | None,
    severity: str | None,
    push_status: str | None,
    ack_status: str | None,
    channel: str | None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> tuple[Sequence[AlertRecord], int]:
    query = select(AlertRecord)
    if node_id is not None:
        query = query.where(AlertRecord.node_id == node_id)
    if cluster_id is not None:
        query = query.where(AlertRecord.cluster_id == cluster_id)
    if severity is not None:
        query = query.where(AlertRecord.severity == severity)
    if push_status is not None:
        query = query.where(AlertRecord.push_status == push_status)
    if ack_status is not None:
        query = query.where(AlertRecord.ack_status == ack_status)
    if channel is not None:
        query = query.where(AlertRecord.channel == channel)
    if start_at is not None:
        query = query.where(AlertRecord.created_at >= start_at)
    if end_at is not None:
        query = query.where(AlertRecord.created_at <= end_at)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AlertRecord.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, total


def get_alert(db: Session, alert_id: int) -> AlertRecord | None:
    return db.get(AlertRecord, alert_id)


def alert_event_rule(
    db: Session, alert_id: int
) -> tuple[AlertRecord, RiskEvent, RiskRule | None] | None:
    row = db.execute(
        select(AlertRecord, RiskEvent, RiskRule)
        .join(RiskEvent, RiskEvent.id == AlertRecord.risk_event_id)
        .outerjoin(RiskRule, RiskRule.id == RiskEvent.rule_id)
        .where(AlertRecord.id == alert_id)
    ).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def insert_alert(db: Session, values: dict[str, Any]) -> AlertRecord:
    alert = AlertRecord(**values)
    db.add(alert)
    db.flush()
    return alert


def robots_for_node(db: Session, cluster_id: int, node_id: int) -> list[DingtalkRobot]:
    rows = db.scalars(
        select(DingtalkRobot)
        .where(DingtalkRobot.enabled.is_(True))
        .order_by(DingtalkRobot.id)
    ).all()

    def priority(robot: DingtalkRobot) -> int:
        if robot.scope_type == "node" and robot.scope_id == node_id:
            return 0
        if robot.scope_type == "cluster" and robot.scope_id == cluster_id:
            return 1
        if robot.scope_type == "global":
            return 2
        return 3

    selected = [robot for robot in rows if priority(robot) < 3]
    return sorted(selected, key=lambda robot: (priority(robot), robot.id))


def get_robot(db: Session, robot_id: int) -> DingtalkRobot | None:
    return db.get(DingtalkRobot, robot_id)


def active_silence(
    db: Session,
    cluster_id: int,
    node_id: int,
    metric_code: str,
    severity: str,
    now: datetime,
) -> AlertSilence | None:
    rows = db.scalars(
        select(AlertSilence)
        .where(
            AlertSilence.enabled.is_(True),
            AlertSilence.start_at <= now,
            AlertSilence.end_at >= now,
        )
        .order_by(AlertSilence.id)
    ).all()
    for silence in rows:
        if silence.scope_type == "global":
            scope_matches = True
        elif silence.scope_type == "cluster":
            scope_matches = silence.scope_id == cluster_id
        elif silence.scope_type == "node":
            scope_matches = silence.scope_id == node_id
        else:
            scope_matches = False
        if not scope_matches:
            continue
        if silence.metric_code is not None and silence.metric_code != metric_code:
            continue
        if silence.severity is not None and silence.severity != severity:
            continue
        return silence
    return None


def last_alert_for_event(db: Session, risk_event_id: int) -> AlertRecord | None:
    return db.scalar(
        select(AlertRecord)
        .where(AlertRecord.risk_event_id == risk_event_id)
        .order_by(AlertRecord.id.desc())
        .limit(1)
    )


def count_recent_sent(db: Session, robot_id: int, since: datetime) -> int:
    return (
        db.scalar(
            select(func.count(AlertRecord.id)).where(
                AlertRecord.robot_id == robot_id,
                AlertRecord.sent_at.is_not(None),
                AlertRecord.sent_at >= since,
            )
        )
        or 0
    )


def pending_alerts(db: Session, now: datetime) -> list[AlertRecord]:
    return list(
        db.scalars(
            select(AlertRecord)
            .where(
                AlertRecord.push_status.in_(("pending", "retry", "suppressed")),
                AlertRecord.next_retry_at.is_not(None),
                AlertRecord.next_retry_at <= now,
            )
            .order_by(AlertRecord.next_retry_at, AlertRecord.id)
        ).all()
    )


def latest_baseline(
    db: Session, node_id: int, metric_code: str, dimension: str, window_days: int
) -> MetricBaseline | None:
    return db.scalar(
        select(MetricBaseline)
        .where(
            MetricBaseline.node_id == node_id,
            MetricBaseline.metric_code == metric_code,
            MetricBaseline.dimension == dimension,
            MetricBaseline.window_days == window_days,
        )
        .order_by(MetricBaseline.version.desc(), MetricBaseline.id.desc())
        .limit(1)
    )


def insert_baseline(db: Session, values: dict[str, Any]) -> MetricBaseline:
    baseline = MetricBaseline(**values)
    db.add(baseline)
    db.flush()
    return baseline


def open_events_for_node(db: Session, node_id: int) -> list[RiskEvent]:
    return list(
        db.scalars(
            select(RiskEvent)
            .where(
                RiskEvent.node_id == node_id,
                RiskEvent.status.in_(("open", "acked")),
            )
            .order_by(RiskEvent.id)
        ).all()
    )
