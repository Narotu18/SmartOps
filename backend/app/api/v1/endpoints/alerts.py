from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import OperatorUser, get_current_user
from app.db.session import get_db
from app.schemas.risk import (
    AlertAckRequest,
    AlertAnalysisNoteRequest,
    AlertDetail,
    AlertRead,
    AlertRetryRequest,
    AlertRetryResult,
    Page,
)
from app.services import risk as service

router = APIRouter(tags=["告警"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
AlertId = Annotated[int, Path(gt=0)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


@router.get("/alerts", response_model=Page[AlertRead])
def list_alerts(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    node_id: Annotated[int | None, Query(gt=0)] = None,
    cluster_id: Annotated[int | None, Query(gt=0)] = None,
    severity: Annotated[str | None, Query(pattern=r"^P[0-3]$")] = None,
    push_status: Annotated[
        str | None, Query(pattern=r"^(pending|success|failed|retry|suppressed)$")
    ] = None,
    ack_status: Annotated[str | None, Query(pattern=r"^(pending|acked)$")] = None,
    channel: Annotated[str | None, Query(max_length=16)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
):
    items, total = service.list_alerts(
        db,
        page,
        page_size,
        node_id,
        cluster_id,
        severity,
        push_status,
        ack_status,
        channel,
        start_at,
        end_at,
    )
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/alerts/{id}", response_model=AlertDetail)
def get_alert(id: AlertId, db: DB):
    return service.alert_detail(db, id)


@router.post(
    "/alerts/{id}/ack",
    response_model=AlertDetail,
)
def ack_alert(id: AlertId, data: AlertAckRequest, db: DB, user: OperatorUser):
    return service.ack_alert(db, id, user["sub"], data.ack_note)


@router.post(
    "/alerts/{id}/analysis-note",
    response_model=AlertDetail,
)
def save_alert_analysis_note(
    id: AlertId, data: AlertAnalysisNoteRequest, db: DB, user: OperatorUser
):
    return service.save_alert_analysis_note(db, id, data.note, data.call_id)


@router.post(
    "/alerts/{id}/retry",
    response_model=AlertRetryResult,
)
def retry_alert(id: AlertId, data: AlertRetryRequest, db: DB, user: OperatorUser):
    return service.retry_alert(db, id, user["sub"])
