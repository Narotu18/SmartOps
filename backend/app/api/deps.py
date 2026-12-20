from typing import Annotated, Any

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.crud import system as crud
from app.db.session import get_db
from app.services import auth as service

bearer_scheme = HTTPBearer(auto_error=False)
WRITE_ROLES = ("admin", "operator")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    if credentials is None:
        raise service.AuthError(401, "未提供登录令牌")
    if credentials.scheme.lower() != "bearer":
        raise service.AuthError(401, "登录令牌无效")
    payload = service.verify_token(credentials.credentials)
    subject = payload.get("sub")
    if not isinstance(subject, int):
        raise service.AuthError(401, "登录令牌无效")
    user = crud.get_user(db, subject)
    if user is None:
        raise service.AuthError(401, "登录令牌对应的用户不存在")
    if not user.status:
        raise service.AuthError(403, "账号已禁用，请联系管理员")
    return {"sub": user.id, "username": user.username, "role": user.role}


def require_operator(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    if user.get("role") not in WRITE_ROLES:
        raise service.AuthError(403, "当前角色无权执行该操作")
    return user


CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]
OperatorUser = Annotated[dict[str, Any], Depends(require_operator)]
