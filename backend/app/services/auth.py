import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import bcrypt
from sqlalchemy.orm import Session

from app.crud import system as crud
from app.db.base import utc_now
from app.models.system import SysUser
from app.schemas import auth as schemas

PASSWORD_MAX_BYTES = 72
DEFAULT_TOKEN_TTL_MINUTES = 480
MAX_TOKEN_TTL_MINUTES = 10080
AUTH_SECRET_MIN_LENGTH = 32
DUMMY_PASSWORD_HASH = bcrypt.hashpw(b"smartops-dummy-password", bcrypt.gensalt())


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class AuthContext:
    method: str
    path: str
    client_ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def _truncate(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value if len(value) <= limit else value[:limit]


def _auth_secret() -> bytes:
    secret = os.getenv("SMARTOPS_AUTH_SECRET", "")
    if len(secret) < AUTH_SECRET_MIN_LENGTH:
        raise AuthError(503, "登录令牌密钥未正确配置，请联系管理员")
    return secret.encode("utf-8")


def _token_ttl_minutes() -> int:
    raw = os.getenv("SMARTOPS_TOKEN_TTL_MINUTES", str(DEFAULT_TOKEN_TTL_MINUTES))
    try:
        minutes = int(raw)
    except ValueError as exc:
        raise AuthError(503, "登录令牌有效期配置无效") from exc
    if minutes < 1 or minutes > MAX_TOKEN_TTL_MINUTES:
        raise AuthError(503, "登录令牌有效期配置无效")
    return minutes


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise AuthError(401, "登录令牌无效") from exc


def _signature(secret: bytes, payload: str) -> str:
    return _b64encode(
        hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest()
    )


def _encode_token(
    user: SysUser, now: datetime, ttl_minutes: int
) -> tuple[str, datetime]:
    expires_at = now + timedelta(minutes=ttl_minutes)
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_hex(8),
    }
    payload_b64 = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    return f"{payload_b64}.{_signature(_auth_secret(), payload_b64)}", expires_at


def verify_token(token: str) -> dict[str, Any]:
    payload_b64, separator, signature = token.partition(".")
    if not separator or not payload_b64 or not signature:
        raise AuthError(401, "登录令牌无效")
    if not hmac.compare_digest(_signature(_auth_secret(), payload_b64), signature):
        raise AuthError(401, "登录令牌无效")
    try:
        payload = json.loads(_b64decode(payload_b64).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthError(401, "登录令牌无效") from exc
    if not isinstance(payload, dict):
        raise AuthError(401, "登录令牌无效")
    expires_at = payload.get("exp")
    if not isinstance(expires_at, int) or expires_at <= int(utc_now().timestamp()):
        raise AuthError(401, "登录令牌已过期，请重新登录")
    return payload


def _password_matches(password: str, stored_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:PASSWORD_MAX_BYTES],
            stored_hash.encode("utf-8"),
        )
    except ValueError as exc:
        raise AuthError(503, "密码哈希格式不受支持，请联系管理员") from exc


def _write_audit(
    db: Session,
    context: AuthContext,
    *,
    user_id: int | None,
    username: str | None,
    detail: dict[str, Any],
    result: str,
) -> None:
    crud.insert_audit_log(
        db,
        {
            "user_id": user_id,
            "username": _truncate(username, 64),
            "action": "auth.login",
            "resource_type": "sys_user",
            "resource_id": str(user_id) if user_id is not None else None,
            "method": _truncate(context.method, 16),
            "path": _truncate(context.path, 255),
            "request_id": _truncate(context.request_id, 64),
            "detail_json": detail,
            "client_ip": _truncate(context.client_ip, 45),
            "user_agent": _truncate(context.user_agent, 255),
            "result": result,
        },
    )
    db.commit()


def login(
    db: Session, data: schemas.LoginRequest, context: AuthContext
) -> schemas.LoginResponse:
    _auth_secret()
    ttl_minutes = _token_ttl_minutes()
    password = data.password.get_secret_value()
    user = crud.get_user_by_username(db, data.username)

    if user is None:
        bcrypt.checkpw(
            password.encode("utf-8")[:PASSWORD_MAX_BYTES], DUMMY_PASSWORD_HASH
        )
        _write_audit(
            db,
            context,
            user_id=None,
            username=data.username,
            detail={"reason": "unknown_user"},
            result="failed",
        )
        raise AuthError(401, "用户名或密码错误")

    if not _password_matches(password, user.password_hash):
        _write_audit(
            db,
            context,
            user_id=user.id,
            username=user.username,
            detail={"reason": "invalid_password"},
            result="failed",
        )
        raise AuthError(401, "用户名或密码错误")

    if not user.status:
        _write_audit(
            db,
            context,
            user_id=user.id,
            username=user.username,
            detail={"reason": "disabled"},
            result="failed",
        )
        raise AuthError(403, "账号已禁用，请联系管理员")

    now = utc_now()
    crud.update_last_login(db, user, now)
    token, expires_at = _encode_token(user, now, ttl_minutes)
    _write_audit(
        db,
        context,
        user_id=user.id,
        username=user.username,
        detail={"role": user.role},
        result="success",
    )
    return schemas.LoginResponse(
        access_token=token,
        expires_in=ttl_minutes * 60,
        expires_at=expires_at,
        user=schemas.LoginUser.model_validate(user),
    )
