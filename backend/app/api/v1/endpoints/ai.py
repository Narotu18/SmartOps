from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, OperatorUser, get_current_user
from app.db.session import get_db
from app.schemas import ai as schemas
from app.services import ai as service

router = APIRouter(
    prefix="/ai", tags=["智能助手"], dependencies=[Depends(get_current_user)]
)
DB = Annotated[Session, Depends(get_db)]
ModelId = Annotated[int, Path(gt=0)]


def _audit(request: Request, user: dict) -> service.AuditInfo:
    client = request.client
    return service.AuditInfo(
        user_id=user.get("sub"),
        username=user.get("username"),
        method=request.method,
        path=request.url.path,
        client_ip=client.host if client is not None else None,
        user_agent=request.headers.get("user-agent"),
        request_id=request.headers.get("x-request-id"),
    )


@router.get("/models", response_model=list[schemas.AiModelRead])
def list_models(db: DB):
    return [service._to_read(item) for item in service.list_models(db)]


@router.post("/models", response_model=schemas.AiModelRead)
def create_model(
    data: schemas.AiModelUpsert, request: Request, db: DB, user: OperatorUser
):
    payload = data.model_copy(update={"id": None})
    return service.upsert_model(db, payload, _audit(request, user))


@router.put("/models/{model_id}", response_model=schemas.AiModelRead)
def update_model(
    model_id: ModelId,
    data: schemas.AiModelUpsert,
    request: Request,
    db: DB,
    user: OperatorUser,
):
    payload = data.model_copy(update={"id": model_id})
    return service.upsert_model(db, payload, _audit(request, user))


@router.delete("/models/{model_id}")
def delete_model(model_id: ModelId, request: Request, db: DB, user: OperatorUser):
    service.delete_model(db, model_id, _audit(request, user))
    return {"deleted": True, "id": model_id}


@router.post("/models/{model_id}/batch-models", response_model=schemas.AiModelsBatchResult)
def batch_create_models(
    model_id: ModelId,
    data: schemas.AiModelsBatchCreate,
    request: Request,
    db: DB,
    user: OperatorUser,
):
    return service.batch_create_models(db, model_id, data, _audit(request, user))


@router.post("/models/{model_id}/default", response_model=schemas.AiModelRead)
def set_default_model(
    model_id: ModelId, request: Request, db: DB, user: OperatorUser
):
    return service.set_default_model(db, model_id, _audit(request, user))


@router.post("/models/{model_id}/test", response_model=schemas.AiModelTestResult)
async def test_model(model_id: ModelId, request: Request, db: DB, user: OperatorUser):
    return await service.test_model(db, model_id, _audit(request, user))


@router.get("/policy", response_model=schemas.AiPolicy)
def get_policy(db: DB):
    return service.get_policy(db)


@router.put("/policy", response_model=schemas.AiPolicy)
def update_policy(
    data: schemas.AiPolicy, request: Request, db: DB, user: OperatorUser
):
    return service.update_policy(db, data, _audit(request, user))


@router.post("/context/node/{node_id}", response_model=schemas.AiContextResponse)
def node_context(
    node_id: ModelId,
    data: schemas.AiContextRequest,
    db: DB,
):
    return service.build_node_context(db, node_id, data)


@router.post("/chat")
def chat(
    data: schemas.AiChatRequest,
    request: Request,
    db: DB,
    user: OperatorUser,
):
    prepared = service.prepare_chat(db, data, _audit(request, user))
    return StreamingResponse(
        service.stream_chat(prepared),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/feedback", response_model=schemas.AiFeedbackRead)
def create_feedback(
    data: schemas.AiFeedbackCreate,
    request: Request,
    db: DB,
    user: CurrentUser,
):
    return service.create_feedback(db, data, _audit(request, user))


@router.get("/usage", response_model=schemas.AiUsageSummary)
def usage_summary(db: DB):
    return service.usage_summary(db)


@router.get("/knowledge", response_model=list[schemas.AiKnowledgeRead])
def list_knowledge(
    db: DB,
    keyword: Annotated[str | None, Query(max_length=80)] = None,
    category: Annotated[str | None, Query(max_length=32)] = None,
):
    return [
        service._to_knowledge_read(item)
        for item in service.list_knowledge(db, keyword, category)
    ]


@router.post("/knowledge", response_model=schemas.AiKnowledgeRead)
def create_knowledge(
    data: schemas.AiKnowledgeUpsert, request: Request, db: DB, user: OperatorUser
):
    return service.upsert_knowledge(db, data, None, _audit(request, user))


@router.put("/knowledge/{knowledge_id}", response_model=schemas.AiKnowledgeRead)
def update_knowledge(
    knowledge_id: ModelId,
    data: schemas.AiKnowledgeUpsert,
    request: Request,
    db: DB,
    user: OperatorUser,
):
    return service.upsert_knowledge(db, data, knowledge_id, _audit(request, user))


@router.delete("/knowledge/{knowledge_id}")
def delete_knowledge(
    knowledge_id: ModelId, request: Request, db: DB, user: OperatorUser
):
    service.delete_knowledge(db, knowledge_id, _audit(request, user))
    return {"deleted": True, "id": knowledge_id}


@router.post("/attachments/parse", response_model=schemas.AiAttachmentParseResponse)
def parse_attachment(data: schemas.AiAttachmentParseRequest, user: OperatorUser):
    return service.parse_attachment(data)
