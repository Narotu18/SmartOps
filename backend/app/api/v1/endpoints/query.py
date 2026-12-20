from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.schemas.query import (
    CollectRunRead,
    CustomOutputList,
    DashboardSummary,
    IpmiEventList,
    KernelEventList,
    NodeMetricsSeries,
    NodeOverview,
    Page,
    RaidSnapshot,
    ServiceStatusList,
)
from app.schemas.risk import RiskEventSummary
from app.services import query as service

router = APIRouter(tags=["查询"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
NodeId = Annotated[int, Path(gt=0)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
CollectStatus = Literal["queued", "running", "success", "partial", "failed"]
TriggerType = Literal["schedule", "manual"]
RiskStatus = Literal["open", "acked", "closed", "ignored"]
ServiceView = Literal["all", "attention", "failed", "critical"]
EventWindow = Literal["5m", "1h", "1d", "1w", "1mo"]


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(db: DB):
    return service.dashboard_summary(db)


@router.get("/nodes/{id}/overview", response_model=NodeOverview)
def node_overview(id: NodeId, db: DB):
    return service.node_overview(db, id)


@router.get("/nodes/{id}/metrics", response_model=NodeMetricsSeries)
def node_metrics(
    id: NodeId,
    db: DB,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
):
    return service.node_metrics(db, id, start, end, limit)


@router.get("/nodes/{id}/raid", response_model=RaidSnapshot)
def node_raid(id: NodeId, db: DB):
    return service.node_raid(db, id)


@router.get("/nodes/{id}/services", response_model=ServiceStatusList)
def node_services(
    id: NodeId,
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    view: ServiceView = "all",
    keyword: Annotated[str | None, Query(max_length=128)] = None,
):
    return service.node_services(db, id, page, page_size, view, keyword)


@router.get("/nodes/{id}/kernel-events", response_model=KernelEventList)
def node_kernel_events(
    id: NodeId,
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    start: datetime | None = None,
    end: datetime | None = None,
    severity: Annotated[str | None, Query(pattern=r"^P[0-3]$")] = None,
    category: Annotated[str | None, Query(max_length=32)] = None,
    window: EventWindow | None = None,
):
    return service.node_kernel_events(
        db, id, page, page_size, start, end, severity, category, window
    )


@router.get("/nodes/{id}/custom-outputs", response_model=CustomOutputList)
def node_custom_outputs(id: NodeId, db: DB):
    return service.node_custom_outputs(db, id)


@router.get("/nodes/{id}/ipmi-events", response_model=IpmiEventList)
def node_ipmi_events(id: NodeId, db: DB, window: EventWindow | None = None):
    return service.node_ipmi_events(db, id, window)


@router.get("/nodes/{id}/collect-runs", response_model=Page[CollectRunRead])
def node_collect_runs(
    id: NodeId,
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    status: CollectStatus | None = None,
    trigger_type: TriggerType | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
):
    return service.node_collect_runs(
        db, id, page, page_size, status, trigger_type, start, end
    )


@router.get("/nodes/{id}/risk-events", response_model=Page[RiskEventSummary])
def node_risk_events(
    id: NodeId,
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    status: RiskStatus | None = None,
    severity: Annotated[str | None, Query(pattern=r"^P[0-3]$")] = None,
    rule_id: Annotated[int | None, Query(gt=0)] = None,
    start: datetime | None = None,
    end: datetime | None = None,
):
    return service.node_risk_events(
        db, id, page, page_size, status, severity, rule_id, start, end
    )
