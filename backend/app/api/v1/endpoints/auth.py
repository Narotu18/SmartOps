from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.auth import LoginRequest, LoginResponse
from app.services import auth as service

router = APIRouter(tags=["认证"])
DB = Annotated[Session, Depends(get_db)]


def _context(request: Request) -> service.AuthContext:
    client = request.client
    return service.AuthContext(
        method=request.method,
        path=request.url.path,
        client_ip=client.host if client is not None else None,
        user_agent=request.headers.get("user-agent"),
        request_id=request.headers.get("x-request-id"),
    )


@router.post("/login", response_model=LoginResponse)
def login(data: LoginRequest, request: Request, db: DB):
    return service.login(db, data, _context(request))
