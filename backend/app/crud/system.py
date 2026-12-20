from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.risk import AlertSilence, DingtalkRobot
from app.models.system import AuditLog, SysConfig, SysUser


def list_robots(
    db: Session,
    page: int,
    page_size: int,
    enabled: bool | None,
    scope_type: str | None,
    scope_id: int | None,
) -> tuple[Sequence[DingtalkRobot], int]:
    query = select(DingtalkRobot)
    if enabled is not None:
        query = query.where(DingtalkRobot.enabled.is_(enabled))
    if scope_type is not None:
        query = query.where(DingtalkRobot.scope_type == scope_type)
    if scope_id is not None:
        query = query.where(DingtalkRobot.scope_id == scope_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(DingtalkRobot.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def get_robot(db: Session, robot_id: int) -> DingtalkRobot | None:
    return db.get(DingtalkRobot, robot_id)


def insert_robot(db: Session, values: dict[str, Any]) -> DingtalkRobot:
    robot = DingtalkRobot(**values)
    db.add(robot)
    db.flush()
    return robot


def list_silences(
    db: Session,
    page: int,
    page_size: int,
    enabled: bool | None,
    scope_type: str | None,
    scope_id: int | None,
    metric_code: str | None,
    severity: str | None,
    active: bool | None,
    now: datetime,
) -> tuple[Sequence[AlertSilence], int]:
    query = select(AlertSilence)
    if enabled is not None:
        query = query.where(AlertSilence.enabled.is_(enabled))
    if scope_type is not None:
        query = query.where(AlertSilence.scope_type == scope_type)
    if scope_id is not None:
        query = query.where(AlertSilence.scope_id == scope_id)
    if metric_code is not None:
        query = query.where(AlertSilence.metric_code == metric_code)
    if severity is not None:
        query = query.where(AlertSilence.severity == severity)
    if active is True:
        query = query.where(AlertSilence.start_at <= now, AlertSilence.end_at >= now)
    elif active is False:
        query = query.where((AlertSilence.start_at > now) | (AlertSilence.end_at < now))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AlertSilence.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, total


def get_silence(db: Session, silence_id: int) -> AlertSilence | None:
    return db.get(AlertSilence, silence_id)


def insert_silence(db: Session, values: dict[str, Any]) -> AlertSilence:
    silence = AlertSilence(**values)
    db.add(silence)
    db.flush()
    return silence


def list_configs(
    db: Session, page: int, page_size: int, config_key: str | None
) -> tuple[Sequence[SysConfig], int]:
    query = select(SysConfig)
    if config_key is not None:
        query = query.where(SysConfig.config_key.like(f"%{config_key}%"))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(SysConfig.config_key)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, total


def get_config(db: Session, config_key: str) -> SysConfig | None:
    return db.get(SysConfig, config_key)


def upsert_config(db: Session, values: dict[str, Any]) -> SysConfig:
    config = db.get(SysConfig, values["config_key"])
    if config is None:
        config = SysConfig(**values)
        db.add(config)
    else:
        for field, value in values.items():
            setattr(config, field, value)
    db.flush()
    return config


def get_user(db: Session, user_id: int) -> SysUser | None:
    return db.get(SysUser, user_id)


def list_audit_logs(
    db: Session,
    page: int,
    page_size: int,
    user_id: int | None,
    username: str | None,
    action: str | None,
    resource_type: str | None,
    resource_id: str | None,
    result: str | None,
    request_id: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
) -> tuple[Sequence[AuditLog], int]:
    query = select(AuditLog)
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
    if username is not None:
        query = query.where(AuditLog.username == username)
    if action is not None:
        query = query.where(AuditLog.action == action)
    if resource_type is not None:
        query = query.where(AuditLog.resource_type == resource_type)
    if resource_id is not None:
        query = query.where(AuditLog.resource_id == resource_id)
    if result is not None:
        query = query.where(AuditLog.result == result)
    if request_id is not None:
        query = query.where(AuditLog.request_id == request_id)
    if start_at is not None:
        query = query.where(AuditLog.created_at >= start_at)
    if end_at is not None:
        query = query.where(AuditLog.created_at <= end_at)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, total


def insert_audit_log(db: Session, values: dict[str, Any]) -> AuditLog:
    log = AuditLog(**values)
    db.add(log)
    db.flush()
    return log


def get_user_by_username(db: Session, username: str) -> SysUser | None:
    return db.scalar(select(SysUser).where(SysUser.username == username))


def update_last_login(db: Session, user: SysUser, at: datetime) -> None:
    user.last_login_at = at
    db.flush()
