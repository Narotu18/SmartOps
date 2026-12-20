from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_operator
from app.collector.config import load_settings
from app.db.session import get_db
from app.schemas.collection import (
    BuiltinCollectItemWrite,
    CollectCatalogItem,
    CollectPolicyRead,
    CollectPolicyWrite,
    CollectPreview,
    CollectRunItemsRead,
    CustomCollectItemRead,
    CustomCollectItemWrite,
)
from app.services import collection_policy as policy_service
from app.services.collection import batch_collect, collect_node

router = APIRouter(tags=["采集"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
RecordId = Annotated[int, Path(gt=0)]


class CollectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_uuid: str
    node_id: int
    status: str
    started_at: datetime
    finished_at: datetime | None
    items_total: int
    items_success: int
    items_failed: int
    error_code: str | None
    error_msg: str | None


class BatchCollectRequest(BaseModel):
    node_ids: list[int] = Field(min_length=1, max_length=50)

    @field_validator("node_ids")
    @classmethod
    def validate_ids(cls, value: list[int]) -> list[int]:
        if any(item <= 0 for item in value) or len(set(value)) != len(value):
            raise ValueError("节点列表必须为正整数且不能重复")
        return value


class BatchCollectResponse(BaseModel):
    total: int
    success: int
    failed: int
    results: list[dict]


class SchedulerStatus(BaseModel):
    enabled: bool
    tick_sec: int


@router.post(
    "/nodes/batch-collect",
    response_model=BatchCollectResponse,
    dependencies=[Depends(require_operator)],
)
def collect_batch(data: BatchCollectRequest, db: DB):
    return batch_collect(db, data.node_ids)


@router.get("/collect/scheduler", response_model=SchedulerStatus)
def collect_scheduler(db: DB):
    settings = load_settings(db)
    return SchedulerStatus(
        enabled=settings.scheduler_enabled, tick_sec=settings.scheduler_tick_sec
    )


@router.get("/collect/custom-items", response_model=list[CustomCollectItemRead])
def list_custom_items(db: DB):
    return policy_service.list_custom_items(db)


@router.put(
    "/collect/builtin-items/{key}",
    response_model=CollectCatalogItem,
    dependencies=[Depends(require_operator)],
)
def update_builtin_item(key: str, data: BuiltinCollectItemWrite, db: DB):
    return policy_service.update_builtin_item(db, key, data)


@router.delete(
    "/collect/builtin-items/{key}",
    response_model=CollectCatalogItem,
    dependencies=[Depends(require_operator)],
)
def reset_builtin_item(key: str, db: DB):
    return policy_service.reset_builtin_item(db, key)


@router.post(
    "/collect/builtin-items/{key}/remove",
    dependencies=[Depends(require_operator)],
)
def remove_builtin_item(key: str, db: DB):
    return policy_service.remove_builtin_item(db, key)


@router.post(
    "/collect/builtin-items/{key}/restore",
    response_model=CollectCatalogItem,
    dependencies=[Depends(require_operator)],
)
def restore_builtin_item(key: str, db: DB):
    return policy_service.restore_builtin_item(db, key)


@router.post(
    "/collect/custom-items",
    response_model=CustomCollectItemRead,
    status_code=201,
    dependencies=[Depends(require_operator)],
)
def create_custom_item(data: CustomCollectItemWrite, db: DB):
    return policy_service.create_custom_item(db, data)


@router.put(
    "/collect/custom-items/{id}",
    response_model=CustomCollectItemRead,
    dependencies=[Depends(require_operator)],
)
def update_custom_item(id: RecordId, data: CustomCollectItemWrite, db: DB):
    return policy_service.update_custom_item(db, id, data)


@router.delete(
    "/collect/custom-items/{id}",
    dependencies=[Depends(require_operator)],
)
def delete_custom_item(id: RecordId, db: DB):
    policy_service.delete_custom_item(db, id)
    return {"deleted": True, "id": id}


@router.post(
    "/nodes/{id}/collect",
    response_model=CollectionRead,
    dependencies=[Depends(require_operator)],
)
def collect(id: RecordId, db: DB):
    return collect_node(db, id)


@router.get("/nodes/{id}/collect-preview", response_model=CollectPreview)
def collect_preview(id: RecordId, db: DB):
    return policy_service.preview_collect(db, id)


@router.get(
    "/nodes/{id}/collect-runs/{run_id}/items", response_model=CollectRunItemsRead
)
def collect_run_items(id: RecordId, run_id: RecordId, db: DB):
    return policy_service.run_items(db, id, run_id)


@router.get("/collect/catalog", response_model=list[CollectCatalogItem])
def collect_catalog(db: DB, include_hidden: bool = False):
    return policy_service.list_catalog(db, include_hidden=include_hidden)


@router.get("/collect/policies", response_model=list[CollectPolicyRead])
def list_collect_policies(db: DB):
    return policy_service.list_policies(db)


@router.post(
    "/collect/policies",
    response_model=CollectPolicyRead,
    status_code=201,
    dependencies=[Depends(require_operator)],
)
def create_collect_policy(data: CollectPolicyWrite, db: DB):
    return policy_service.create_policy(db, data)


@router.post(
    "/collect/policies/default",
    response_model=CollectPolicyRead,
    dependencies=[Depends(require_operator)],
)
def create_default_collect_policy(db: DB):
    return policy_service.ensure_default_policy(db)


@router.put(
    "/collect/policies/{id}",
    response_model=CollectPolicyRead,
    dependencies=[Depends(require_operator)],
)
def update_collect_policy(id: RecordId, data: CollectPolicyWrite, db: DB):
    return policy_service.update_policy(db, id, data)


@router.delete(
    "/collect/policies/{id}",
    dependencies=[Depends(require_operator)],
)
def delete_collect_policy(id: RecordId, db: DB):
    return policy_service.delete_policy(db, id)
