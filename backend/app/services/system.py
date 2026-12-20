import json
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from sqlalchemy.orm import Session

from app.core.asset_security import CredentialCipher
from app.crud import assets as assets_crud
from app.crud import system as crud
from app.db.base import utc_now
from app.models.risk import AlertSilence, DingtalkRobot
from app.models.system import SysUser
from app.schemas import system as schemas
from app.services.risk import METRIC_SPECS

MASKED_QUERY_KEYS = ("access_token", "key")
CONFIG_VALIDATORS = {
    "string": lambda value: True,
    "int": lambda value: _is_int(value),
    "json": lambda value: _is_json(value),
    "bool": lambda value: value.lower() in ("true", "false", "1", "0"),
}


class SystemError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class AuditContext:
    method: str
    path: str
    client_ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def _is_int(value: str) -> bool:
    try:
        int(value)
    except ValueError:
        return False
    return True


def _is_json(value: str) -> bool:
    try:
        json.loads(value)
    except ValueError:
        return False
    return True


def _truncate(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value if len(value) <= limit else value[:limit]


def _scope_target(
    db: Session, scope_type: str, scope_id: int | None, label: str
) -> None:
    if scope_type == "global":
        return
    if scope_id is None:
        raise SystemError(422, f"{label}必须指定所属范围ID")
    if scope_type == "cluster":
        if assets_crud.get_cluster(db, scope_id) is None:
            raise SystemError(422, f"{label}所属集群不存在")
        return
    if assets_crud.get_node(db, scope_id) is None:
        raise SystemError(422, f"{label}所属节点不存在")


def _get_user(db: Session, user_id: int) -> SysUser:
    user = crud.get_user(db, user_id)
    if user is None:
        raise SystemError(422, "操作用户不存在")
    return user


def _require_aware(value: datetime, label: str) -> None:
    if value.tzinfo is None:
        raise SystemError(422, f"{label}必须包含时区")


def _mask_webhook(webhook: str) -> str:
    parsed = urlparse(webhook)
    query = parse_qs(parsed.query)
    parts = []
    for key, values in query.items():
        for value in values:
            shown = "***" if key in MASKED_QUERY_KEYS else value
            parts.append(f"{key}={shown}")
    base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    return f"{base}?{'&'.join(parts)}" if parts else base


def _robot_read(robot: DingtalkRobot) -> schemas.DingtalkRobotRead:
    webhook_masked = None
    try:
        webhook, _ = _decrypt_robot(robot)
        webhook_masked = _mask_webhook(webhook)
    except ValueError:
        webhook_masked = None
    return schemas.DingtalkRobotRead(
        id=robot.id,
        name=robot.name,
        webhook_masked=webhook_masked,
        secret_configured=bool(robot.secret_cipher),
        encryption_key_id=robot.encryption_key_id,
        at_mobiles=robot.at_mobiles,
        at_all=robot.at_all,
        scope_type=robot.scope_type,
        scope_id=robot.scope_id,
        enabled=robot.enabled,
        rate_limit_per_min=robot.rate_limit_per_min,
        last_test_at=robot.last_test_at,
        last_test_result=robot.last_test_result,
        created_at=robot.created_at,
        updated_at=robot.updated_at,
    )


def _decrypt_robot(robot: DingtalkRobot) -> tuple[str, str | None]:
    cipher = CredentialCipher.from_environment()
    if robot.encryption_key_id != cipher.key_id:
        raise ValueError("机器人加密密钥版本不匹配")
    webhook = cipher.decrypt(
        robot.webhook_cipher, robot.webhook_iv, f"robot:{robot.id}:webhook"
    )
    secret = None
    if robot.secret_cipher and robot.secret_iv:
        secret = cipher.decrypt(
            robot.secret_cipher, robot.secret_iv, f"robot:{robot.id}:secret"
        )
    return webhook, secret


def _silence_read(silence: AlertSilence, now: datetime) -> schemas.AlertSilenceRead:
    active = bool(silence.enabled and silence.start_at <= now <= silence.end_at)
    return schemas.AlertSilenceRead.model_validate(silence).model_copy(
        update={"active": active}
    )


def _write_audit(
    db: Session,
    context: AuditContext | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    detail: dict,
    user_id: int | None = None,
    username: str | None = None,
    result: str = "success",
) -> None:
    crud.insert_audit_log(
        db,
        {
            "user_id": user_id,
            "username": username,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "method": context.method if context is not None else None,
            "path": _truncate(context.path if context is not None else None, 255),
            "request_id": _truncate(
                context.request_id if context is not None else None, 64
            ),
            "detail_json": detail,
            "client_ip": _truncate(
                context.client_ip if context is not None else None, 45
            ),
            "user_agent": _truncate(
                context.user_agent if context is not None else None, 255
            ),
            "result": result,
        },
    )
    db.commit()


def list_robots(
    db: Session,
    page: int,
    page_size: int,
    enabled: bool | None,
    scope_type: str | None,
    scope_id: int | None,
) -> schemas.Page[schemas.DingtalkRobotRead]:
    rows, total = crud.list_robots(db, page, page_size, enabled, scope_type, scope_id)
    return schemas.Page(
        items=[_robot_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def create_robot(
    db: Session,
    data: schemas.DingtalkRobotCreate,
    context: AuditContext | None = None,
    *,
    operator_id: int,
) -> schemas.DingtalkRobotRead:
    _scope_target(db, data.scope_type, data.scope_id, "机器人")
    webhook = data.webhook.get_secret_value()
    parsed = urlparse(webhook)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise SystemError(422, "Webhook必须为合法的http或https地址")
    try:
        cipher = CredentialCipher.from_environment()
    except ValueError as exc:
        raise SystemError(503, "凭据加密配置不可用，请联系管理员") from exc
    user = _get_user(db, operator_id)
    robot = crud.insert_robot(
        db,
        {
            "name": data.name,
            "webhook_cipher": "",
            "webhook_iv": "",
            "secret_cipher": None,
            "secret_iv": None,
            "encryption_key_id": cipher.key_id,
            "at_mobiles": data.at_mobiles,
            "at_all": data.at_all,
            "scope_type": data.scope_type,
            "scope_id": data.scope_id,
            "enabled": data.enabled,
            "rate_limit_per_min": data.rate_limit_per_min,
        },
    )
    robot.webhook_cipher, robot.webhook_iv = cipher.encrypt(
        webhook, f"robot:{robot.id}:webhook"
    )
    if data.secret is not None:
        robot.secret_cipher, robot.secret_iv = cipher.encrypt(
            data.secret.get_secret_value(), f"robot:{robot.id}:secret"
        )
    db.commit()
    db.refresh(robot)
    _write_audit(
        db,
        context,
        "dingtalk_robot.create",
        "dingtalk_robot",
        str(robot.id),
        {
            "name": robot.name,
            "scope_type": robot.scope_type,
            "scope_id": robot.scope_id,
            "enabled": robot.enabled,
            "webhook_masked": _mask_webhook(webhook),
            "secret_configured": data.secret is not None,
        },
        user_id=user.id,
        username=user.username,
    )
    return _robot_read(robot)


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
) -> schemas.Page[schemas.AlertSilenceRead]:
    now = utc_now()
    rows, total = crud.list_silences(
        db,
        page,
        page_size,
        enabled,
        scope_type,
        scope_id,
        metric_code,
        severity,
        active,
        now,
    )
    return schemas.Page(
        items=[_silence_read(row, now) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def create_silence(
    db: Session,
    data: schemas.AlertSilenceCreate,
    context: AuditContext | None = None,
    *,
    operator_id: int,
) -> schemas.AlertSilenceRead:
    _require_aware(data.start_at, "静默开始时间")
    _require_aware(data.end_at, "静默结束时间")
    if data.end_at <= data.start_at:
        raise SystemError(422, "静默结束时间必须晚于开始时间")
    _scope_target(db, data.scope_type, data.scope_id, "静默规则")
    if data.metric_code is not None and data.metric_code not in METRIC_SPECS:
        raise SystemError(422, "指标编码不存在")
    user = _get_user(db, operator_id)
    silence = crud.insert_silence(
        db,
        {
            "name": data.name,
            "scope_type": data.scope_type,
            "scope_id": data.scope_id,
            "metric_code": data.metric_code,
            "severity": data.severity,
            "start_at": data.start_at.astimezone(UTC),
            "end_at": data.end_at.astimezone(UTC),
            "reason": data.reason,
            "created_by": user.id,
            "enabled": data.enabled,
        },
    )
    db.commit()
    db.refresh(silence)
    _write_audit(
        db,
        context,
        "alert_silence.create",
        "alert_silence",
        str(silence.id),
        {
            "name": silence.name,
            "scope_type": silence.scope_type,
            "scope_id": silence.scope_id,
            "metric_code": silence.metric_code,
            "severity": silence.severity,
            "start_at": silence.start_at.isoformat(),
            "end_at": silence.end_at.isoformat(),
            "enabled": silence.enabled,
        },
        user_id=user.id,
        username=user.username,
    )
    return _silence_read(silence, utc_now())


def list_configs(
    db: Session, page: int, page_size: int, config_key: str | None
) -> schemas.Page[schemas.SysConfigRead]:
    rows, total = crud.list_configs(db, page, page_size, config_key)
    return schemas.Page(
        items=[schemas.SysConfigRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def upsert_config(
    db: Session,
    data: schemas.SysConfigUpsert,
    context: AuditContext | None = None,
    *,
    operator_id: int,
) -> schemas.SysConfigRead:
    validator = CONFIG_VALIDATORS.get(data.value_type)
    if validator is None or not validator(data.config_value):
        raise SystemError(422, "配置值与value_type不匹配")
    user = _get_user(db, operator_id)
    config = crud.upsert_config(
        db,
        {
            "config_key": data.config_key,
            "config_value": data.config_value,
            "value_type": data.value_type,
            "description": data.description,
            "updated_by": user.id,
        },
    )
    db.commit()
    db.refresh(config)
    _write_audit(
        db,
        context,
        "system_config.upsert",
        "sys_config",
        config.config_key,
        {
            "config_key": config.config_key,
            "config_value": config.config_value,
            "value_type": config.value_type,
            "description": config.description,
        },
        user_id=user.id,
        username=user.username,
    )
    return schemas.SysConfigRead.model_validate(config)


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
) -> schemas.Page[schemas.AuditLogRead]:
    if start_at is not None:
        _require_aware(start_at, "查询开始时间")
    if end_at is not None:
        _require_aware(end_at, "查询结束时间")
    if start_at is not None and end_at is not None and start_at >= end_at:
        raise SystemError(422, "查询开始时间必须早于结束时间")
    rows, total = crud.list_audit_logs(
        db,
        page,
        page_size,
        user_id,
        username,
        action,
        resource_type,
        resource_id,
        result,
        request_id,
        start_at,
        end_at,
    )
    return schemas.Page(
        items=[schemas.AuditLogRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
