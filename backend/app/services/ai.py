import asyncio
import base64
import io
import json
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.asset_security import CredentialCipher
from app.crud import system as system_crud
from app.db.session import SessionLocal
from app.models.ai import AiCallLog, AiFeedback, AiKnowledge, AiModel
from app.models.system import SysConfig
from app.schemas import ai as schemas
from app.services import query as query_service
from app.services.query import QueryError

LOCAL_MODEL_URL = os.getenv("SMARTOPS_LOCAL_MODEL_URL", "http://127.0.0.1:11434/v1")
LOCAL_MODEL_NAME = os.getenv("SMARTOPS_LOCAL_MODEL_NAME", "qwen2.5:7b")
MAX_CONCURRENCY = max(1, int(os.getenv("SMARTOPS_AI_MAX_CONCURRENCY", "4")))
_CHAT_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENCY)

POLICY_CONFIG_KEYS = {
    "mask_sensitive": "ai.security.mask_sensitive",
    "only_necessary_context": "ai.security.only_necessary_context",
    "allow_upload": "ai.security.allow_upload",
    "retain_history": "ai.security.retain_history",
}
POLICY_DESCRIPTIONS = {
    "mask_sensitive": "智能分析发送模型前自动脱敏敏感信息",
    "only_necessary_context": "智能分析仅携带用户明确选择的上下文",
    "allow_upload": "允许智能分析上传文件与图片附件",
    "retain_history": "保留智能分析本地会话记录",
}


class AiError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass
class AuditInfo:
    user_id: int | None
    username: str | None
    method: str | None
    path: str | None
    client_ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


@dataclass
class PreparedChat:
    model_id: int
    model_name: str
    mode: str
    provider: str
    chat_url: str
    headers: dict[str, str]
    provider_payload: dict[str, Any]
    timeout_sec: int
    call_log_id: int
    masked: bool
    audit: AuditInfo
    prompt_chars: int


def _normalize_url(value: str) -> str:
    url = value.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AiError(422, "服务地址必须为合法的 http 或 https 地址")
    return url


def _chat_url(base_url: str, full_url: bool) -> str:
    url = _normalize_url(base_url)
    return url if full_url else f"{url}/chat/completions"


def _models_url(base_url: str, full_url: bool) -> str:
    root = _normalize_url(base_url)
    if full_url:
        for suffix in ("/chat/completions", "/completions"):
            if root.endswith(suffix):
                root = root[: -len(suffix)]
                break
    return f"{root}/models"


def _split_efforts(value: str | None) -> list[str]:
    if not value:
        return []
    result: list[str] = []
    for raw in re.split(r"[,，]", value):
        item = raw.strip()
        if item and item not in result:
            result.append(item)
    return result


def _set_nested(payload: dict[str, Any], path: str, value: Any) -> None:
    parts = [part for part in path.split(".") if part]
    if not parts:
        raise AiError(422, "思考参数路径不合法")
    target = payload
    for part in parts[:-1]:
        current = target.get(part)
        if not isinstance(current, dict):
            current = {}
            target[part] = current
        target = current
    target[parts[-1]] = value


def _encrypt_key(model: AiModel, secret: str) -> None:
    try:
        cipher = CredentialCipher.from_environment()
    except ValueError as exc:
        raise AiError(503, "凭据加密配置不可用，无法保存 API Key") from exc
    if not model.secret_context:
        model.secret_context = uuid4().hex
    context = f"ai_model:{model.secret_context}"
    ciphertext, nonce = cipher.encrypt(secret, context)
    model.api_key_cipher = ciphertext
    model.api_key_nonce = nonce
    model.api_key_key_id = cipher.key_id


def _decrypt_key(model: AiModel) -> str | None:
    if not model.api_key_cipher or not model.api_key_nonce or not model.secret_context:
        return None
    try:
        cipher = CredentialCipher.from_environment()
    except ValueError as exc:
        raise AiError(503, "凭据加密配置不可用，无法读取 API Key") from exc
    if model.api_key_key_id and model.api_key_key_id != cipher.key_id:
        raise AiError(503, "模型密钥版本已变更，请重新保存 API Key")
    context = f"ai_model:{model.secret_context}"
    try:
        return cipher.decrypt(model.api_key_cipher, model.api_key_nonce, context)
    except ValueError as exc:
        raise AiError(500, "模型 API Key 解密失败，请重新保存") from exc


def _clear_key(model: AiModel) -> None:
    model.api_key_cipher = None
    model.api_key_nonce = None
    model.api_key_key_id = None
    model.secret_context = None


def _to_read(model: AiModel) -> schemas.AiModelRead:
    return schemas.AiModelRead(
        id=model.id,
        name=model.name,
        mode=model.mode,
        provider=model.provider,
        base_url=model.base_url,
        model=model.model_name,
        has_api_key=bool(model.api_key_cipher),
        is_default=bool(model.is_default),
        timeout_sec=model.timeout_sec,
        temperature=model.temperature,
        top_p=model.top_p,
        presence_penalty=model.presence_penalty,
        frequency_penalty=model.frequency_penalty,
        max_tokens=model.max_tokens,
        input_tokens=model.input_tokens,
        full_url=bool(model.full_url),
        supports_vision=bool(model.supports_vision),
        model_series=model.model_series or "default",
        reasoning_param=model.reasoning_param,
        reasoning_efforts=model.reasoning_efforts,
        default_reasoning_effort=model.default_reasoning_effort,
        note=model.note,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _seed_default_model(db: Session) -> None:
    existing = db.scalar(select(func.count()).select_from(AiModel)) or 0
    if existing:
        return
    model = AiModel(
        name="本地离线模型",
        mode="local",
        provider="local",
        base_url=_normalize_url(LOCAL_MODEL_URL),
        model_name=LOCAL_MODEL_NAME,
        timeout_sec=60,
        temperature=0.2,
        max_tokens=8192,
        note="随服务启动的本地离线模型",
        is_default=True,
    )
    db.add(model)
    db.commit()
    db.refresh(model)


def list_models(db: Session) -> list[AiModel]:
    _seed_default_model(db)
    rows = db.scalars(select(AiModel).order_by(AiModel.is_default.desc(), AiModel.id)).all()
    return list(rows)


def get_model(db: Session, model_id: int) -> AiModel:
    _seed_default_model(db)
    model = db.get(AiModel, model_id)
    if model is None:
        raise AiError(404, "模型记录不存在")
    return model


def write_audit(
    db: Session,
    audit: AuditInfo,
    action: str,
    resource_type: str,
    resource_id: str | None,
    detail: dict[str, Any],
    result: str = "success",
) -> None:
    system_crud.insert_audit_log(
        db,
        {
            "user_id": audit.user_id,
            "username": audit.username,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "method": audit.method,
            "path": (audit.path or "")[:255] or None,
            "request_id": (audit.request_id or "")[:64] or None,
            "detail_json": detail,
            "client_ip": (audit.client_ip or "")[:45] or None,
            "user_agent": (audit.user_agent or "")[:255] or None,
            "result": result,
        },
    )


def upsert_model(
    db: Session,
    payload: schemas.AiModelUpsert,
    audit: AuditInfo,
) -> schemas.AiModelRead:
    base_url = _normalize_url(payload.base_url)
    if payload.id is None:
        total = db.scalar(select(func.count()).select_from(AiModel)) or 0
        model = AiModel(is_default=(total == 0))
        db.add(model)
    else:
        model = get_model(db, payload.id)
    model.name = payload.name
    model.mode = payload.mode
    model.provider = "local" if payload.mode == "local" else payload.provider
    model.base_url = base_url
    model.model_name = payload.model
    model.timeout_sec = payload.timeout_sec
    model.temperature = payload.temperature
    model.top_p = payload.top_p
    model.presence_penalty = payload.presence_penalty
    model.frequency_penalty = payload.frequency_penalty
    model.max_tokens = payload.max_tokens
    model.input_tokens = payload.input_tokens
    model.full_url = payload.full_url
    model.supports_vision = payload.supports_vision
    model.model_series = payload.model_series
    model.reasoning_param = payload.reasoning_param
    model.reasoning_efforts = payload.reasoning_efforts
    model.default_reasoning_effort = payload.default_reasoning_effort
    model.note = payload.note

    if payload.mode == "local" or payload.clear_api_key:
        _clear_key(model)
    elif payload.api_key is not None and payload.api_key.get_secret_value().strip():
        _encrypt_key(model, payload.api_key.get_secret_value().strip())

    db.commit()
    db.refresh(model)
    action = "ai_model.create" if payload.id is None else "ai_model.update"
    write_audit(
        db,
        audit,
        action,
        "ai_model",
        str(model.id),
        {
            "name": model.name,
            "mode": model.mode,
            "provider": model.provider,
            "base_url": model.base_url,
            "model": model.model_name,
            "has_api_key": bool(model.api_key_cipher),
            "full_url": bool(model.full_url),
            "model_series": model.model_series,
            "supports_vision": bool(model.supports_vision),
            "reasoning_param": model.reasoning_param,
            "note": model.note,
        },
    )
    db.commit()
    return _to_read(model)


def batch_create_models(
    db: Session,
    source_id: int,
    payload: schemas.AiModelsBatchCreate,
    audit: AuditInfo,
) -> schemas.AiModelsBatchResult:
    source = get_model(db, source_id)
    existing_rows = db.scalars(select(AiModel)).all()
    existing = {(item.base_url, item.mode, item.model_name) for item in existing_rows}
    created: list[AiModel] = []
    skipped: list[str] = []
    for model_name in payload.models:
        key = (source.base_url, source.mode, model_name)
        if key in existing:
            skipped.append(model_name)
            continue
        item = AiModel(
            name=model_name[:80],
            mode=source.mode,
            provider=source.provider,
            base_url=source.base_url,
            model_name=model_name,
            api_key_cipher=source.api_key_cipher,
            api_key_nonce=source.api_key_nonce,
            api_key_key_id=source.api_key_key_id,
            secret_context=source.secret_context,
            timeout_sec=source.timeout_sec,
            temperature=source.temperature,
            top_p=source.top_p,
            presence_penalty=source.presence_penalty,
            frequency_penalty=source.frequency_penalty,
            max_tokens=source.max_tokens,
            input_tokens=source.input_tokens,
            full_url=source.full_url,
            supports_vision=source.supports_vision,
            model_series=source.model_series,
            reasoning_param=source.reasoning_param,
            reasoning_efforts=source.reasoning_efforts,
            default_reasoning_effort=source.default_reasoning_effort,
            note=source.note,
            is_default=False,
        )
        db.add(item)
        created.append(item)
        existing.add(key)
    db.commit()
    for item in created:
        db.refresh(item)
    write_audit(
        db,
        audit,
        "ai_model.batch_create",
        "ai_model",
        str(source.id),
        {
            "source_id": source.id,
            "source_name": source.name,
            "base_url": source.base_url,
            "created_ids": [item.id for item in created],
            "created_models": [item.model_name for item in created],
            "skipped": skipped,
        },
    )
    db.commit()
    return schemas.AiModelsBatchResult(
        created=[_to_read(item) for item in created], skipped=skipped
    )


def delete_model(db: Session, model_id: int, audit: AuditInfo) -> None:
    model = get_model(db, model_id)
    total = db.scalar(select(func.count()).select_from(AiModel)) or 0
    if total <= 1:
        raise AiError(409, "至少保留一个模型，可先添加新模型后再删除")
    was_default = bool(model.is_default)
    db.execute(update(AiCallLog).where(AiCallLog.model_id == model_id).values(model_id=None))
    db.execute(update(AiFeedback).where(AiFeedback.model_id == model_id).values(model_id=None))
    db.delete(model)
    db.flush()
    if was_default:
        fallback = db.scalar(select(AiModel).order_by(AiModel.id))
        if fallback is not None:
            fallback.is_default = True
    db.commit()
    write_audit(
        db,
        audit,
        "ai_model.delete",
        "ai_model",
        str(model_id),
        {"id": model_id, "name": model.name, "was_default": was_default},
    )
    db.commit()


def set_default_model(
    db: Session, model_id: int, audit: AuditInfo
) -> schemas.AiModelRead:
    model = get_model(db, model_id)
    db.execute(update(AiModel).where(AiModel.id != model_id).values(is_default=False))
    model.is_default = True
    db.commit()
    db.refresh(model)
    write_audit(
        db,
        audit,
        "ai_model.set_default",
        "ai_model",
        str(model.id),
        {"id": model.id, "name": model.name},
    )
    db.commit()
    return _to_read(model)


def get_policy(db: Session) -> schemas.AiPolicy:
    defaults = schemas.AiPolicy()
    values: dict[str, bool] = {}
    for field, key in POLICY_CONFIG_KEYS.items():
        row = system_crud.get_config(db, key)
        if row is None:
            values[field] = getattr(defaults, field)
        else:
            values[field] = str(row.config_value).strip().lower() in ("1", "true", "yes", "on")
    return schemas.AiPolicy(**values)


def update_policy(
    db: Session, payload: schemas.AiPolicy, audit: AuditInfo
) -> schemas.AiPolicy:
    for field, key in POLICY_CONFIG_KEYS.items():
        system_crud.upsert_config(
            db,
            {
                "config_key": key,
                "config_value": "true" if getattr(payload, field) else "false",
                "value_type": "bool",
                "description": POLICY_DESCRIPTIONS[field],
                "updated_by": audit.user_id,
            },
        )
    db.commit()
    write_audit(
        db,
        audit,
        "ai_policy.update",
        "ai_policy",
        "security",
        payload.model_dump(),
    )
    db.commit()
    return get_policy(db)


SENSITIVE_PATTERNS = [
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|access[_-]?key)\b(\s*[:=]\s*)([^\s,;\"']+)"
        ),
        r"\1\2***",
    ),
    (
        re.compile(r"(?i)\b(authorization\s*[:=]\s*bearer)\s+([A-Za-z0-9._\-]+)"),
        r"\1 ***",
    ),
    (
        re.compile(r"(?i)(https?://[^/\s:@]+:)([^/\s@]+)(@)"),
        r"\1***\3",
    ),
]


def mask_sensitive(text: str) -> str:
    value = text
    for pattern, replacement in SENSITIVE_PATTERNS:
        value = pattern.sub(replacement, value)
    return value


def _model_headers(model: AiModel, api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


async def test_model(
    db: Session, model_id: int, audit: AuditInfo
) -> schemas.AiModelTestResult:
    model = get_model(db, model_id)
    api_key = _decrypt_key(model)
    headers = _model_headers(model, api_key)
    url = _models_url(model.base_url, bool(model.full_url))
    started = time.monotonic()
    ok = False
    detail = ""
    discovered: list[str] = []
    try:
        timeout = httpx.Timeout(min(model.timeout_sec, 15), connect=5)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, headers=headers)
            latency_ms = int((time.monotonic() - started) * 1000)
            if response.status_code >= 400:
                ok = False
                body = mask_sensitive(response.text[:200])
                detail = f"模型服务返回 HTTP {response.status_code}：{body}"
            else:
                ok = True
                detail = "连接成功"
                try:
                    data = response.json()
                    items = data.get("data") if isinstance(data, dict) else data
                    if isinstance(items, list):
                        discovered = [
                            str(item.get("id"))
                            for item in items
                            if isinstance(item, dict) and item.get("id")
                        ][:30]
                except ValueError:
                    pass
    except httpx.TimeoutException:
        latency_ms = int((time.monotonic() - started) * 1000)
        detail = "连接超时，请检查模型服务是否已启动以及服务地址、网络是否可达"
    except httpx.HTTPError as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        detail = f"无法连接模型服务：{mask_sensitive(str(exc)[:180])}"
    log = AiCallLog(
        user_id=audit.user_id,
        model_id=model.id,
        model_name=model.name,
        mode=model.mode,
        provider=model.provider,
        purpose="test",
        success=ok,
        latency_ms=latency_ms,
        error_message=None if ok else detail[:255],
        request_id=audit.request_id,
        masked=True,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    write_audit(
        db,
        audit,
        "ai_model.test",
        "ai_model",
        str(model.id),
        {"ok": ok, "latency_ms": latency_ms, "detail": detail[:200]},
        result="success" if ok else "failed",
    )
    db.commit()
    return schemas.AiModelTestResult(
        ok=ok, latency_ms=latency_ms, detail=detail, models=discovered
    )


def _content_chars(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    total = 0
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    total += len(str(part.get("text") or ""))
                else:
                    total += 1200
    return total


def _clip_content(content: Any, max_single: int) -> Any:
    if isinstance(content, str):
        return content[:max_single]
    if not isinstance(content, list):
        return content
    remaining = max_single
    result: list[dict[str, Any]] = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            text = str(part.get("text") or "")[: max(0, remaining)]
            remaining -= len(text)
            if text:
                result.append({**part, "text": text})
        else:
            result.append(part)
    if not result:
        result.append({"type": "text", "text": ""})
    return result


def _clip_messages(
    messages: list[dict[str, Any]], max_total: int = 60000, max_single: int = 12000
) -> list[dict[str, Any]]:
    clipped = [
        {"role": item["role"], "content": _clip_content(item["content"], max_single)}
        for item in messages
    ]
    while (
        len(clipped) > 2
        and sum(_content_chars(item["content"]) for item in clipped) > max_total
    ):
        clipped.pop(0)
    return clipped


def _append_attachments(
    messages: list[dict[str, Any]],
    attachments: list[schemas.AiAttachmentContext],
    *,
    supports_vision: bool = False,
    masked: bool = False,
) -> list[dict[str, Any]]:
    if not attachments:
        return messages
    parts: list[str] = []
    image_parts: list[dict[str, Any]] = []
    for attachment in attachments:
        if attachment.text and attachment.text.strip():
            text = attachment.text.strip()[:12000]
            parts.append(
                f"[附件 {attachment.name}]\n{mask_sensitive(text) if masked else text}"
            )
        elif attachment.kind == "image":
            image_url = (attachment.image_data_url or "").strip()
            if supports_vision and image_url.startswith("data:image/"):
                image_parts.append(
                    {"type": "image_url", "image_url": {"url": image_url}}
                )
            elif supports_vision:
                parts.append(f"[图片附件 {attachment.name}]（图片数据缺失，未发送给模型）")
            else:
                parts.append(
                    f"[图片附件 {attachment.name}]（当前模型未开启图片输入，仅记录文件名）"
                )
        else:
            parts.append(f"[附件 {attachment.name}]（未解析到文本内容）")
    result = [dict(item) for item in messages]
    target_index = -1
    for index in range(len(result) - 1, -1, -1):
        if result[index]["role"] == "user":
            target_index = index
            break
    if target_index < 0:
        result.append({"role": "user", "content": ""})
        target_index = len(result) - 1
    content = result[target_index]["content"]
    if isinstance(content, list):
        text_parts = [
            part
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        if parts:
            addition = "\n\n".join(parts)
            if text_parts:
                text_parts[0]["text"] = f'{text_parts[0].get("text", "")}\n\n{addition}'
            else:
                content.insert(0, {"type": "text", "text": addition})
        if image_parts:
            content.extend(image_parts)
        result[target_index]["content"] = content
    else:
        text = str(content or "")
        if parts:
            addition = "\n\n".join(parts)
            text = f"{text}\n\n{addition}" if text else addition
        if image_parts:
            new_content: list[dict[str, Any]] = []
            if text:
                new_content.append({"type": "text", "text": text})
            new_content.extend(image_parts)
            result[target_index]["content"] = new_content
        else:
            result[target_index]["content"] = text
    return result


def prepare_chat(
    db: Session,
    payload: schemas.AiChatRequest,
    audit: AuditInfo,
) -> PreparedChat:
    model = get_model(db, payload.model_id)
    api_key = _decrypt_key(model)
    policy = get_policy(db)
    masked = bool(policy.mask_sensitive)
    messages: list[dict[str, Any]] = []
    for item in payload.messages:
        content = mask_sensitive(item.content) if masked else item.content
        messages.append({"role": item.role, "content": content})
    messages = _append_attachments(
        messages,
        payload.attachments,
        supports_vision=bool(model.supports_vision),
        masked=masked,
    )
    max_total = 60000
    max_single = 12000
    if model.input_tokens:
        budget = min(400000, max(4000, int(model.input_tokens) * 2))
        max_total = budget
        max_single = max(12000, min(budget, budget // 4))
    messages = _clip_messages(messages, max_total=max_total, max_single=max_single)
    provider_payload: dict[str, Any] = {
        "model": model.model_name,
        "messages": messages,
        "temperature": model.temperature,
        "top_p": model.top_p,
        "max_tokens": model.max_tokens,
        "stream": True,
    }
    if model.presence_penalty:
        provider_payload["presence_penalty"] = model.presence_penalty
    if model.frequency_penalty:
        provider_payload["frequency_penalty"] = model.frequency_penalty
    effort = (payload.reasoning_effort or model.default_reasoning_effort or "").strip()
    if model.reasoning_param and effort and effort.lower() not in {"auto", "none", "off"}:
        allowed = _split_efforts(model.reasoning_efforts)
        if allowed and effort not in allowed:
            raise AiError(422, "所选推理强度不在模型允许的档位中")
        _set_nested(provider_payload, model.reasoning_param, effort)
    headers = _model_headers(model, api_key)
    headers["Accept"] = "text/event-stream"
    prompt_chars = sum(_content_chars(item["content"]) for item in messages)
    log = AiCallLog(
        user_id=audit.user_id,
        model_id=model.id,
        model_name=model.name,
        mode=model.mode,
        provider=model.provider,
        purpose="chat",
        success=False,
        request_id=audit.request_id,
        attachment_count=len(payload.attachments),
        masked=masked,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return PreparedChat(
        model_id=model.id,
        model_name=model.name,
        mode=model.mode,
        provider=model.provider,
        chat_url=_chat_url(model.base_url, bool(model.full_url)),
        headers=headers,
        provider_payload=provider_payload,
        timeout_sec=model.timeout_sec,
        call_log_id=log.id,
        masked=masked,
        audit=audit,
        prompt_chars=prompt_chars,
    )


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _estimate_tokens(prepared: PreparedChat) -> int:
    return max(1, prepared.prompt_chars // 2)


def _friendly_connect_error(prepared: PreparedChat) -> str:
    if prepared.mode == "local":
        return "无法连接本地离线模型服务，请确认本地模型已随服务启动且服务地址正确"
    return "无法连接供应商模型服务，请检查服务地址、网络连通性与 API Key 配置"


def _finalize_call(
    prepared: PreparedChat,
    *,
    success: bool,
    latency_ms: int,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    total_tokens: int | None,
    error_code: str | None,
    error_message: str | None,
) -> None:
    try:
        with SessionLocal() as session:
            log = session.get(AiCallLog, prepared.call_log_id)
            if log is not None:
                log.success = success
                log.latency_ms = latency_ms
                log.prompt_tokens = prompt_tokens
                log.completion_tokens = completion_tokens
                log.total_tokens = total_tokens
                log.error_code = error_code
                log.error_message = (error_message or "")[:255] or None
            write_audit(
                session,
                prepared.audit,
                "ai.chat",
                "ai_model",
                str(prepared.model_id),
                {
                    "call_id": prepared.call_log_id,
                    "model": prepared.model_name,
                    "mode": prepared.mode,
                    "success": success,
                    "latency_ms": latency_ms,
                    "total_tokens": total_tokens,
                    "error_code": error_code,
                    "masked": prepared.masked,
                },
                result="success" if success else "failed",
            )
            session.commit()
    except Exception:
        # 日志记录失败不影响已经返回给用户的流内容
        pass


async def stream_chat(prepared: PreparedChat):
    started = time.monotonic()
    pieces: list[str] = []
    reasoning_pieces: list[str] = []
    finish_reason: str | None = None
    usage: dict[str, Any] = {}
    emitted = False
    success = False
    error_code: str | None = None
    error_message: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    acquired = False
    try:
        try:
            await asyncio.wait_for(_CHAT_SEMAPHORE.acquire(), timeout=5)
            acquired = True
        except TimeoutError as exc:
            raise AiError(429, "当前智能分析并发请求较多，请稍后重试") from exc
        yield sse(
            "meta",
            {
                "call_id": prepared.call_log_id,
                "model_id": prepared.model_id,
                "model_name": prepared.model_name,
                "masked": prepared.masked,
            },
        )
        for attempt in range(2):
            try:
                timeout = httpx.Timeout(
                    prepared.timeout_sec, connect=min(10, prepared.timeout_sec)
                )
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream(
                        "POST",
                        prepared.chat_url,
                        headers=prepared.headers,
                        json=prepared.provider_payload,
                    ) as response:
                        if response.status_code >= 400:
                            raw = (await response.aread()).decode("utf-8", errors="ignore")
                            message = mask_sensitive(raw[:200])
                            raise AiError(
                                502,
                                f"模型服务返回 HTTP {response.status_code}：{message}",
                            )
                        async for line in response.aiter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                            except ValueError:
                                continue
                            if isinstance(chunk.get("usage"), dict):
                                usage = chunk["usage"]
                            for choice in chunk.get("choices") or []:
                                delta = choice.get("delta") or {}
                                reason_piece = delta.get("reasoning_content") or delta.get("reasoning")
                                if isinstance(reason_piece, str) and reason_piece:
                                    emitted = True
                                    reasoning_pieces.append(reason_piece)
                                    yield sse("reasoning", {"content": reason_piece})
                                piece = delta.get("content")
                                if isinstance(piece, str) and piece:
                                    emitted = True
                                    pieces.append(piece)
                                    yield sse("delta", {"content": piece})
                                if choice.get("finish_reason"):
                                    finish_reason = str(choice["finish_reason"])
                        break
            except AiError:
                raise
            except (
                httpx.ConnectError,
                httpx.ConnectTimeout,
                httpx.ReadTimeout,
                httpx.ReadError,
                httpx.RemoteProtocolError,
                httpx.WriteError,
            ) as exc:
                if emitted or attempt == 1:
                    raise AiError(502, _friendly_connect_error(prepared)) from exc
                await asyncio.sleep(0.4)
        content = "".join(pieces)
        reasoning_content = "".join(reasoning_pieces)
        if not content:
            if finish_reason == "length":
                raise AiError(
                    502,
                    "模型达到最大输出 Token 上限，思考过程已耗尽配额，未生成最终回答；请在模型配置中调大最大输出 Token，或精简上下文、降低推理强度后重试",
                )
            if reasoning_content:
                raise AiError(502, "模型只返回了思考过程，未生成最终回答；请重试或更换模型")
            raise AiError(502, "模型未返回有效回答内容；请检查模型配置、推理参数或稍后重试")
        success = True
        latency_ms = int((time.monotonic() - started) * 1000)
        prompt_tokens = int(usage.get("prompt_tokens") or _estimate_tokens(prepared))
        completion_tokens = int(
            usage.get("completion_tokens") or max(1, len(content) // 2)
        )
        total_tokens = int(
            usage.get("total_tokens") or (prompt_tokens + completion_tokens)
        )
        yield sse(
            "done",
            {
                "content": content,
                "call_id": prepared.call_log_id,
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                },
                "latency_ms": latency_ms,
            },
        )
    except AiError as exc:
        error_code = str(exc.status_code)
        error_message = exc.detail
        yield sse(
            "error",
            {"detail": exc.detail, "call_id": prepared.call_log_id},
        )
    except asyncio.CancelledError:
        error_code = "cancelled"
        error_message = "客户端已断开或用户停止生成"
        raise
    except Exception:
        error_code = "internal"
        error_message = "模型调用异常，请稍后重试"
        yield sse(
            "error",
            {"detail": error_message, "call_id": prepared.call_log_id},
        )
    finally:
        if acquired:
            _CHAT_SEMAPHORE.release()
        latency_ms = int((time.monotonic() - started) * 1000)
        _finalize_call(
            prepared,
            success=success,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            error_code=error_code,
            error_message=error_message,
        )


def create_feedback(
    db: Session,
    payload: schemas.AiFeedbackCreate,
    audit: AuditInfo,
) -> schemas.AiFeedbackRead:
    if payload.call_id is not None:
        log = db.get(AiCallLog, payload.call_id)
        if log is None:
            raise AiError(404, "关联的模型调用记录不存在")
    feedback = AiFeedback(
        call_id=payload.call_id,
        user_id=audit.user_id,
        model_id=payload.model_id,
        session_id=payload.session_id,
        message_id=payload.message_id,
        rating=payload.rating,
        note=payload.note,
        detail_json={"path": audit.path},
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return schemas.AiFeedbackRead(
        id=feedback.id,
        call_id=feedback.call_id,
        model_id=feedback.model_id,
        rating=feedback.rating,
        created_at=feedback.created_at,
    )


def _fmt(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return str(value)


def _fmt_pct(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return f"{value}%"


def build_node_context(
    db: Session,
    node_id: int,
    payload: schemas.AiContextRequest,
) -> schemas.AiContextResponse:
    try:
        overview = query_service.node_overview(db, node_id)
    except QueryError as exc:
        raise AiError(exc.status_code, exc.detail) from exc
    now = datetime.now(UTC)
    start = now - timedelta(minutes=payload.window_minutes)
    kernels = None
    risks = None
    if payload.include_kernel_events:
        try:
            kernels = query_service.node_kernel_events(
                db, node_id, 1, 5, start, now, None, None
            )
        except QueryError:
            kernels = None
    if payload.include_risk_events:
        try:
            risks = query_service.node_risk_events(
                db, node_id, 1, 5, None, None, None, start, now
            )
        except QueryError:
            risks = None

    metrics = overview.latest_metrics
    cpu = getattr(metrics, "cpu", None) if metrics else None
    memory = getattr(metrics, "memory", None) if metrics else None
    filesystems = list(getattr(metrics, "filesystems", None) or []) if metrics else []
    real_filesystems = [
        item
        for item in filesystems
        if str(getattr(item, "device", "") or "").lower() != "overlay"
        and "/overlay2/" not in str(getattr(item, "mount_point", "") or "")
    ]
    if real_filesystems:
        filesystems = real_filesystems
    disk_io = list(getattr(metrics, "disk_io", None) or []) if metrics else []
    network = list(getattr(metrics, "network", None) or []) if metrics else []
    filesystems.sort(key=lambda item: float(getattr(item, "used_pct", 0) or 0), reverse=True)
    disk_io.sort(key=lambda item: float(getattr(item, "util_pct", 0) or 0), reverse=True)
    abnormal_nets = [
        item for item in network if getattr(item, "link_state", None) not in (None, "up")
    ][:5]
    services = overview.services
    raid = overview.raid
    kernel_summary = overview.kernel_events
    risk_summary = overview.risks
    latest_run = overview.latest_run
    cpu_text = (
        f"用户 {_fmt_pct(cpu.user_pct)} / IO等待 {_fmt_pct(cpu.iowait_pct)} · 负载 {_fmt(cpu.load1)}"
        if cpu
        else "暂无数据"
    )
    memory_text = _fmt_pct(getattr(memory, "used_pct", None)) if memory else "暂无数据"
    fs_text = (
        f"{filesystems[0].mount_point} {_fmt_pct(filesystems[0].used_pct)}"
        if filesystems
        else "暂无数据"
    )
    service_text = f"共 {services.total}，失败 {services.failed}"
    kernel_text = f"{kernel_summary.total} 条（P1 {kernel_summary.by_severity.get('P1', 0)}）"
    risk_text = f"{risk_summary.active_risk_events} 个"

    lines = [
        "【平台节点实时上下文】",
        f"节点：{overview.hostname}（{overview.ip}），状态：{overview.status}",
        f"集群：{overview.cluster_name}；机柜：{_fmt(overview.rack)}；位置：{_fmt(overview.room)}；标签：{_fmt(overview.tags)}",
        f"最近采集：{_fmt(overview.last_collect_status)}（{_fmt(overview.last_collect_at)}）"
        + (
            f"，最近批次 #{latest_run.id} {latest_run.status}，成功 {latest_run.items_success}/{latest_run.items_total}"
            if latest_run
            else ""
        ),
        f"上下文时间范围：最近 {payload.window_minutes} 分钟（日志/事件按该范围筛选）",
        "资源概览：",
        (
            f"- CPU：用户 {_fmt_pct(cpu.user_pct)}，系统 {_fmt_pct(cpu.sys_pct)}，IO等待 {_fmt_pct(cpu.iowait_pct)}，"
            f"空闲 {_fmt_pct(cpu.idle_pct)}，负载 {_fmt(cpu.load1)}/{_fmt(cpu.load5)}/{_fmt(cpu.load15)}，核数 {_fmt(cpu.cpu_cores)}"
            if cpu
            else "- CPU：暂无数据"
        ),
        (
            f"- 内存：已用 {_fmt_pct(memory.used_pct)}，总量 {_fmt(memory.mem_total_kb)} KB，可用 {_fmt(memory.mem_available_kb)} KB"
            if memory
            else "- 内存：暂无数据"
        ),
    ]
    if filesystems:
        lines.append(
            "- 文件系统："
            + "；".join(
                f"{item.mount_point}({_fmt(item.device)}) {_fmt_pct(item.used_pct)}"
                for item in filesystems[:4]
            )
        )
    if disk_io:
        lines.append(
            "- 磁盘IO："
            + "；".join(
                f"{item.device} IO 繁忙度 {_fmt_pct(item.util_pct)} / await {_fmt(item.await_ms)}ms"
                for item in disk_io[:3]
            )
        )
    if abnormal_nets:
        lines.append(
            "- 网卡状态："
            + "；".join(f"{item.iface} {item.link_state}" for item in abnormal_nets)
        )
    lines.append(
        f"- 服务：共 {services.total}，运行 {services.running}，失败 {services.failed}，采集时间 {_fmt(services.collected_at)}"
    )
    lines.append(
        f"- RAID：健康状态 {raid.health}，控制器 {len(raid.controllers)}，物理盘 {raid.pd_total}，"
        f"失败 {raid.pd_failed}，预测性故障 {raid.pd_predictive_failure}，虚拟盘降级 {raid.vd_degraded}，离线 {raid.vd_offline}"
    )
    lines.append(
        f"- 内核事件：累计 {kernel_summary.total} 条（P1 {kernel_summary.by_severity.get('P1', 0)}，最近 {_fmt(kernel_summary.last_event_at)}）"
    )
    lines.append(
        f"- 活跃风险事件：{risk_summary.active_risk_events} 个（P0 {risk_summary.risks_by_severity.get('P0', 0)} / "
        f"P1 {risk_summary.risks_by_severity.get('P1', 0)} / P2 {risk_summary.risks_by_severity.get('P2', 0)} / "
        f"P3 {risk_summary.risks_by_severity.get('P3', 0)}）"
    )
    if risks and risks.items:
        lines.append(f"最近 {payload.window_minutes} 分钟风险事件：")
        for item in risks.items[:5]:
            lines.append(
                f"- [{item.severity}] {item.metric_code} {item.dimension or ''} 当前值 {_fmt(item.current_value)}，状态 {item.status}"
            )
    if kernels and kernels.items:
        lines.append(f"最近 {payload.window_minutes} 分钟内核错误日志（最多 5 条）：")
        for item in kernels.items[:5]:
            lines.append(f"- {mask_sensitive(str(item.raw_line or '')[:260])}")

    text = "\n".join(lines)
    truncated = False
    if len(text) > payload.max_chars:
        text = text[: payload.max_chars - 20] + "\n…（上下文已按上限裁剪）"
        truncated = True
    evidence = [
        f"node:{node_id}",
        "metrics:latest",
        f"window:{payload.window_minutes}m",
    ]
    if latest_run:
        evidence.append(f"collect_run:{latest_run.id}")
    if kernels is not None:
        evidence.append(f"kernel_events:{(kernels.total)}")
    if risks is not None:
        evidence.append(f"risk_events:{risks.total}")
    return schemas.AiContextResponse(
        node_id=node_id,
        window_minutes=payload.window_minutes,
        text=text,
        char_count=len(text),
        truncated=truncated,
        estimated_tokens=max(1, len(text) // 2),
        evidence=evidence,
        summary=schemas.AiContextSummary(
            hostname=overview.hostname,
            ip=overview.ip,
            cluster_name=overview.cluster_name,
            status=overview.status,
            last_collect_status=overview.last_collect_status,
            last_collect_at=overview.last_collect_at,
            cpu_text=cpu_text,
            memory_text=memory_text,
            fs_text=fs_text,
            service_text=service_text,
            kernel_text=kernel_text,
            risk_text=risk_text,
        ),
    )


KNOWLEDGE_CATEGORIES = {"runbook", "case", "vendor", "other"}


def _to_knowledge_read(item: AiKnowledge) -> schemas.AiKnowledgeRead:
    return schemas.AiKnowledgeRead(
        id=item.id,
        title=item.title,
        category=item.category,
        tags=item.tags,
        content=item.content,
        enabled=bool(item.enabled),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def list_knowledge(
    db: Session, keyword: str | None = None, category: str | None = None
) -> list[AiKnowledge]:
    stmt = select(AiKnowledge)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            AiKnowledge.title.like(like)
            | AiKnowledge.tags.like(like)
            | AiKnowledge.content.like(like)
        )
    if category:
        stmt = stmt.where(AiKnowledge.category == category)
    stmt = stmt.order_by(AiKnowledge.updated_at.desc(), AiKnowledge.id.desc())
    return list(db.scalars(stmt).all())


def upsert_knowledge(
    db: Session,
    payload: schemas.AiKnowledgeUpsert,
    knowledge_id: int | None,
    audit: AuditInfo,
) -> schemas.AiKnowledgeRead:
    if payload.category not in KNOWLEDGE_CATEGORIES:
        raise AiError(422, "知识分类不合法")
    if knowledge_id is None:
        item = AiKnowledge(created_by=audit.user_id)
        db.add(item)
    else:
        item = db.get(AiKnowledge, knowledge_id)
        if item is None:
            raise AiError(404, "知识条目不存在")
    item.title = payload.title
    item.category = payload.category
    item.tags = (payload.tags or "").strip() or None
    item.content = payload.content
    item.enabled = payload.enabled
    item.updated_by = audit.user_id
    db.commit()
    db.refresh(item)
    write_audit(
        db,
        audit,
        "ai_knowledge.create" if knowledge_id is None else "ai_knowledge.update",
        "ai_knowledge",
        str(item.id),
        {
            "title": item.title,
            "category": item.category,
            "tags": item.tags,
            "enabled": bool(item.enabled),
            "content_chars": len(item.content),
        },
    )
    db.commit()
    return _to_knowledge_read(item)


def delete_knowledge(db: Session, knowledge_id: int, audit: AuditInfo) -> None:
    item = db.get(AiKnowledge, knowledge_id)
    if item is None:
        raise AiError(404, "知识条目不存在")
    title = item.title
    db.delete(item)
    db.commit()
    write_audit(
        db,
        audit,
        "ai_knowledge.delete",
        "ai_knowledge",
        str(knowledge_id),
        {"title": title},
    )
    db.commit()


def _extract_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise AiError(422, "Word 文档解析失败，请确认文件为有效的 .docx 格式") from exc
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise AiError(422, "Word 文档内容解析失败") from exc
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{namespace}p"):
        texts = [
            node.text or ""
            for node in paragraph.iter(f"{namespace}t")
            if node.text
        ]
        if texts:
            paragraphs.append("".join(texts))
    return "\n".join(paragraphs)


def _pdf_unescape(raw: bytes) -> bytes:
    def replace(match: re.Match[bytes]) -> bytes:
        token = match.group(1)
        mapping = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
        return mapping.get(token, token)

    return re.sub(rb"\\([nrtbf()\\])", replace, raw)


def _extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages[:50]]
        return "\n".join(pages)
    except ImportError:
        pass
    except Exception as exc:  # pragma: no cover - 依赖第三方PDF库时的解析异常
        raise AiError(422, "PDF 文档解析失败，可能文件损坏或已加密") from exc
    parts: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = match.group(1)
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            content = raw
        for text_op in re.finditer(
            rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(?:.*?)\]\s*TJ", content, re.S
        ):
            strings = re.findall(rb"\((?:\\.|[^\\()])*\)", text_op.group(0), re.S)
            decoded = "".join(
                _pdf_unescape(item[1:-1]).decode("latin-1", errors="ignore")
                for item in strings
            )
            if decoded.strip():
                parts.append(decoded)
    return "\n".join(parts)


def _split_chunks(text: str, size: int = 6000, limit: int = 30) -> list[str]:
    chunks: list[str] = []
    cursor = 0
    while cursor < len(text) and len(chunks) < limit:
        end = min(len(text), cursor + size)
        if end < len(text):
            newline = text.rfind("\n", cursor, end)
            if newline > cursor + size // 2:
                end = newline + 1
        chunks.append(text[cursor:end])
        cursor = end
    return chunks


def parse_attachment(
    payload: schemas.AiAttachmentParseRequest,
) -> schemas.AiAttachmentParseResponse:
    try:
        raw = base64.b64decode(payload.content_base64, validate=False)
    except Exception as exc:
        raise AiError(400, "附件内容解码失败") from exc
    if len(raw) > 5 * 1024 * 1024:
        raise AiError(413, "附件超过 5MB 解析上限")
    extension = payload.name.rsplit(".", 1)[-1].lower() if "." in payload.name else ""
    note = ""
    if extension in ("txt", "log", "json", "md", "csv", "conf", "yaml", "yml", "ini", "xml", "sh"):
        text = raw.decode("utf-8", errors="replace")
        file_type = "text"
    elif extension == "docx":
        text = _extract_docx(raw)
        file_type = "docx"
    elif extension == "pdf":
        text = _extract_pdf(raw)
        file_type = "pdf"
        if not text.strip():
            note = "未解析到可读文本，可能是扫描件或加密PDF；当前环境未安装OCR组件"
    elif extension in ("png", "jpg", "jpeg", "webp", "gif", "bmp"):
        raise AiError(415, "图片文件请直接作为图片附件上传；当前文本模型不执行OCR识别")
    else:
        try:
            text = raw.decode("utf-8")
            file_type = "text"
        except UnicodeDecodeError as exc:
            raise AiError(415, f"暂不支持解析 .{extension or '未知'} 文件，请上传日志、TXT、JSON、Markdown、PDF 或 DOCX") from exc
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    total_chars = len(text)
    if not text and not note:
        note = "未解析到可读文本内容"
    raw_chunks = _split_chunks(text) if text else []
    if len(text) > 6000 * 30:
        note = (note + "；" if note else "") + "文本较长，仅保留前 30 个分片用于分析"
    chunks: list[schemas.AiAttachmentChunk] = []
    best_index = 0
    best_score = -1
    for index, chunk_text in enumerate(raw_chunks):
        score = len(re.findall(r"(error|fail|crit|fatal|warn|异常|错误|超时|拒绝|panic|oom)", chunk_text, re.I))
        if score > best_score:
            best_score = score
            best_index = index
        preview = " ".join(chunk_text.strip().split())[:160]
        chunks.append(
            schemas.AiAttachmentChunk(
                index=index,
                chars=len(chunk_text),
                preview=preview,
                text=chunk_text,
            )
        )
    if not note and raw_chunks:
        note = f"已提取 {total_chars} 字符，切分为 {len(raw_chunks)} 个分片，已推荐异常关键词最多的分片"
    return schemas.AiAttachmentParseResponse(
        name=payload.name,
        file_type=file_type,
        total_chars=total_chars,
        extracted_chars=total_chars,
        chunks=chunks,
        recommended_chunk=best_index,
        note=note,
    )


def usage_summary(db: Session) -> schemas.AiUsageSummary:
    logs = db.scalars(select(AiCallLog).where(AiCallLog.purpose == "chat")).all()
    total = len(logs)
    success = sum(1 for item in logs if item.success)
    failed = total - success
    latencies = [item.latency_ms for item in logs if item.latency_ms is not None]
    feedback_rows = db.scalars(select(AiFeedback)).all()
    up = sum(1 for item in feedback_rows if item.rating == "up")
    down = sum(1 for item in feedback_rows if item.rating == "down")
    grouped: dict[str, dict[str, Any]] = {}
    for item in logs:
        key = item.model_name or f"model-{item.model_id}"
        bucket = grouped.setdefault(
            key,
            {
                "model_name": key,
                "calls": 0,
                "failed": 0,
                "total_tokens": 0,
                "latency_ms_sum": 0,
                "latency_count": 0,
            },
        )
        bucket["calls"] += 1
        if not item.success:
            bucket["failed"] += 1
        bucket["total_tokens"] += item.total_tokens or 0
        if item.latency_ms is not None:
            bucket["latency_ms_sum"] += item.latency_ms
            bucket["latency_count"] += 1
    by_model = [
        {
            "model_name": bucket["model_name"],
            "calls": bucket["calls"],
            "failed": bucket["failed"],
            "total_tokens": bucket["total_tokens"],
            "avg_latency_ms": round(bucket["latency_ms_sum"] / bucket["latency_count"], 1)
            if bucket["latency_count"]
            else None,
        }
        for bucket in grouped.values()
    ]
    return schemas.AiUsageSummary(
        calls_total=total,
        calls_success=success,
        calls_failed=failed,
        failure_rate=round(failed / total, 4) if total else 0,
        avg_latency_ms=round(sum(latencies) / len(latencies), 1) if latencies else None,
        prompt_tokens=sum(item.prompt_tokens or 0 for item in logs),
        completion_tokens=sum(item.completion_tokens or 0 for item in logs),
        total_tokens=sum(item.total_tokens or 0 for item in logs),
        feedback_up=up,
        feedback_down=down,
        by_model=by_model,
    )
