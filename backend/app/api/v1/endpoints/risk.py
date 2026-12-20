from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import OperatorUser, get_current_user
from app.db.session import get_db
from app.schemas.risk import (
    MetricInfo,
    Page,
    RiskRuleRead,
    RiskRuleToggle,
    RiskRuleUpsert,
    RiskRuleValidateRequest,
    RiskRuleValidation,
)
from app.services import risk as service

router = APIRouter(tags=["风险规则"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


@router.get("/risk/metrics", response_model=list[MetricInfo])
def list_metrics():
    return service.list_metric_info()


@router.get("/risk/rules", response_model=Page[RiskRuleRead])
def list_rules(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    enabled: bool | None = None,
    metric_code: Annotated[str | None, Query(max_length=64)] = None,
    scope_type: Annotated[str | None, Query(pattern=r"^(global|cluster|node)$")] = None,
    severity: Annotated[str | None, Query(pattern=r"^P[0-3]$")] = None,
):
    items, total = service.list_rules(
        db, page, page_size, enabled, metric_code, scope_type, severity
    )
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.post(
    "/risk/rules",
    response_model=RiskRuleRead,
)
def upsert_rule(data: RiskRuleUpsert, db: DB, user: OperatorUser):
    return service.upsert_rule(db, data, created_by=user["sub"])


@router.post("/risk/rules/validate", response_model=RiskRuleValidation)
def validate_rule(data: RiskRuleValidateRequest):
    return service.validate_rule(data)


@router.patch("/risk/rules/{rule_id}/enabled", response_model=RiskRuleRead)
def toggle_rule_enabled(
    rule_id: int, data: RiskRuleToggle, db: DB, user: OperatorUser
):
    return service.set_rule_enabled(db, rule_id, data.enabled)


@router.delete("/risk/rules/{rule_id}")
def delete_rule(rule_id: int, db: DB, user: OperatorUser):
    service.delete_rule(db, rule_id)
    return {"deleted": True, "id": rule_id}
