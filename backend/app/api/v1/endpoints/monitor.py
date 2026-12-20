from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.schemas.monitor import MonitorHealthRead
from app.services import monitor as service

router = APIRouter(tags=["监控"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
EnvName = Literal["prod", "staging", "test"]


@router.get("/monitor/health", response_model=MonitorHealthRead)
def monitor_health(
    db: DB,
    env: Annotated[EnvName | None, Query()] = None,
):
    return service.environment_health(db, env)
