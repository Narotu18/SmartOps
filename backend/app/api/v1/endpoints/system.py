from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import OperatorUser, get_current_user
from app.db.session import get_db
from app.schemas.system import (
    AlertSilenceCreate,
    AlertSilenceRead,
    AuditLogRead,
    DingtalkRobotCreate,
    DingtalkRobotRead,
    Page,
    SysConfigRead,
    SysConfigUpsert,
)
from app.services import system as service

router = APIRouter(tags=["系统设置"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
ScopeTypeQuery = Annotated[str | None, Query(pattern=r"^(global|cluster|node)$")]
ScopeIdQuery = Annotated[int | None, Query(gt=0)]
SeverityQuery = Annotated[str | None, Query(pattern=r"^P[0-3]$")]


def _context(request: Request) -> service.AuditContext:
    client = request.client
    return service.AuditContext(
        method=request.method,
        path=request.url.path,
        client_ip=client.host if client is not None else None,
        user_agent=request.headers.get("user-agent"),
        request_id=request.headers.get("x-request-id"),
    )


@router.get("/dingtalk/robots", response_model=Page[DingtalkRobotRead])
def list_robots(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    enabled: bool | None = None,
    scope_type: ScopeTypeQuery = None,
    scope_id: ScopeIdQuery = None,
):
    return service.list_robots(db, page, page_size, enabled, scope_type, scope_id)


@router.post(
    "/dingtalk/robots",
    response_model=DingtalkRobotRead,
)
def create_robot(
    data: DingtalkRobotCreate, request: Request, db: DB, user: OperatorUser
):
    return service.create_robot(db, data, _context(request), operator_id=user["sub"])


@router.get("/alert-silences", response_model=Page[AlertSilenceRead])
def list_silences(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    enabled: bool | None = None,
    scope_type: ScopeTypeQuery = None,
    scope_id: ScopeIdQuery = None,
    metric_code: Annotated[str | None, Query(max_length=64)] = None,
    severity: SeverityQuery = None,
    active: bool | None = None,
):
    return service.list_silences(
        db,
        page,
        page_size,
        enabled,
        scope_type,
        scope_id,
        metric_code,
        severity,
        active,
    )


@router.post(
    "/alert-silences",
    response_model=AlertSilenceRead,
)
def create_silence(
    data: AlertSilenceCreate, request: Request, db: DB, user: OperatorUser
):
    return service.create_silence(db, data, _context(request), operator_id=user["sub"])


@router.get("/system/configs", response_model=Page[SysConfigRead])
def list_configs(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    config_key: Annotated[str | None, Query(max_length=64)] = None,
):
    return service.list_configs(db, page, page_size, config_key)


@router.post(
    "/system/configs",
    response_model=SysConfigRead,
)
def upsert_config(data: SysConfigUpsert, request: Request, db: DB, user: OperatorUser):
    return service.upsert_config(db, data, _context(request), operator_id=user["sub"])


@router.get("/audit-logs", response_model=Page[AuditLogRead])
def list_audit_logs(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    user_id: Annotated[int | None, Query(gt=0)] = None,
    username: Annotated[str | None, Query(max_length=64)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    resource_type: Annotated[str | None, Query(max_length=32)] = None,
    resource_id: Annotated[str | None, Query(max_length=64)] = None,
    result: Annotated[str | None, Query(pattern=r"^(success|failed)$")] = None,
    request_id: Annotated[str | None, Query(max_length=64)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
):
    return service.list_audit_logs(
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
