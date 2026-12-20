from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import OperatorUser, get_current_user, require_operator
from app.db.session import get_db
from app.schemas.assets import (
    ClusterCreate,
    ClusterRead,
    ClusterSummary,
    ClusterUpdate,
    BatchNodeUpdate,
    BatchNodeUpdateResult,
    ConnectionTestResult,
    NodeConnectionTestRequest,
    NodeCreate,
    NodeRead,
    NodeStatus,
    NodeUpdate,
    Page,
    SSHCredentialCreate,
)
from app.services import assets as service

router = APIRouter(tags=["资产"], dependencies=[Depends(get_current_user)])
DB = Annotated[Session, Depends(get_db)]
AssetId = Annotated[int, Path(gt=0)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


def _context(request: Request) -> service.AuditContext:
    client = request.client
    return service.AuditContext(
        method=request.method,
        path=request.url.path,
        client_ip=client.host if client is not None else None,
        user_agent=request.headers.get("user-agent"),
        request_id=request.headers.get("x-request-id"),
    )


@router.get("/clusters", response_model=Page[ClusterRead])
def list_clusters(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    env: Literal["prod", "staging", "test"] | None = None,
    status: bool | None = None,
):
    return service.list_clusters(db, page, page_size, env, status)


@router.post(
    "/clusters",
    response_model=ClusterRead,
    status_code=201,
    dependencies=[Depends(require_operator)],
)
def create_cluster(data: ClusterCreate, db: DB):
    return service.create_cluster(db, data)


@router.get("/clusters/{id}", response_model=ClusterRead)
def get_cluster(id: AssetId, db: DB):
    return service.get_cluster(db, id)


@router.patch("/clusters/{id}", response_model=ClusterRead)
def update_cluster(
    id: AssetId,
    data: ClusterUpdate,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    return service.update_cluster(
        db, id, data, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.delete("/clusters/{id}", status_code=204)
def delete_cluster(
    id: AssetId,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    service.delete_cluster(
        db, id, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.get("/clusters/{id}/summary", response_model=ClusterSummary)
def cluster_summary(id: AssetId, db: DB):
    return service.cluster_summary(db, id)


@router.get("/nodes", response_model=Page[NodeRead])
def list_nodes(
    db: DB,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    cluster_id: Annotated[int | None, Query(gt=0)] = None,
    status: NodeStatus | None = None,
    monitor_enabled: bool | None = None,
):
    return service.list_nodes(db, page, page_size, cluster_id, status, monitor_enabled)


@router.post(
    "/nodes",
    response_model=NodeRead,
    status_code=201,
    dependencies=[Depends(require_operator)],
)
def create_node(data: NodeCreate, db: DB):
    return service.create_node(db, data)


@router.get("/nodes/{id}", response_model=NodeRead)
def get_node(id: AssetId, db: DB):
    return service.get_node(db, id)


@router.post("/nodes/batch-update", response_model=BatchNodeUpdateResult)
def batch_update_nodes(
    data: BatchNodeUpdate,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    ids = service.batch_update_nodes(
        db, data, int(user["sub"]), str(user["username"]), _context(request)
    )
    return BatchNodeUpdateResult(updated=len(ids), node_ids=ids)


@router.patch("/nodes/{id}", response_model=NodeRead)
def update_node(
    id: AssetId,
    data: NodeUpdate,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    return service.update_node(
        db, id, data, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.delete("/nodes/{id}", status_code=204)
def delete_node(
    id: AssetId,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    service.delete_node(
        db, id, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.put("/nodes/{id}/credential", response_model=NodeRead)
def rotate_node_credential(
    id: AssetId,
    data: SSHCredentialCreate,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    return service.rotate_credential(
        db, id, data, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.post(
    "/nodes/test-connection",
    response_model=ConnectionTestResult,
    dependencies=[Depends(require_operator)],
)
def test_node_connection_preflight(
    data: NodeConnectionTestRequest,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    return service.test_connection_preflight(
        db, data, int(user["sub"]), str(user["username"]), _context(request)
    )


@router.post("/nodes/{id}/test-connection", response_model=ConnectionTestResult)
def test_node_connection(
    id: AssetId,
    db: DB,
    request: Request,
    user: OperatorUser,
):
    return service.test_connection(
        db, id, int(user["sub"]), str(user["username"]), _context(request)
    )
