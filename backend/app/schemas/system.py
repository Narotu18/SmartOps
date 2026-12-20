from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

PositiveId = Annotated[int, Field(gt=0)]
ScopeType = Literal["global", "cluster", "node"]
Severity = Literal["P0", "P1", "P2", "P3"]
ConfigValueType = Literal["string", "int", "json", "bool"]
AuditResult = Literal["success", "failed"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DingtalkRobotCreate(InputModel):
    name: str = Field(min_length=1, max_length=64)
    webhook: SecretStr
    secret: SecretStr | None = None
    at_mobiles: str | None = Field(default=None, max_length=512)
    at_all: bool = False
    scope_type: ScopeType = "global"
    scope_id: PositiveId | None = None
    enabled: bool = True
    rate_limit_per_min: int = Field(default=15, ge=1, le=600)
    operator_id: PositiveId | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> "DingtalkRobotCreate":
        if self.scope_type == "global" and self.scope_id is not None:
            raise ValueError("全局机器人的scope_id必须为空")
        if self.scope_type != "global" and self.scope_id is None:
            raise ValueError("集群或节点机器人必须提供scope_id")
        return self


class DingtalkRobotRead(BaseModel):
    id: int
    name: str
    webhook_masked: str | None
    secret_configured: bool
    encryption_key_id: str
    at_mobiles: str | None
    at_all: bool
    scope_type: str
    scope_id: int | None
    enabled: bool
    rate_limit_per_min: int
    last_test_at: datetime | None
    last_test_result: str | None
    created_at: datetime
    updated_at: datetime


class AlertSilenceCreate(InputModel):
    name: str = Field(min_length=1, max_length=64)
    scope_type: ScopeType
    scope_id: PositiveId | None = None
    metric_code: str | None = Field(default=None, max_length=64)
    severity: Severity | None = None
    start_at: datetime
    end_at: datetime
    reason: str = Field(min_length=1, max_length=255)
    enabled: bool = True
    created_by: PositiveId | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> "AlertSilenceCreate":
        if self.scope_type == "global" and self.scope_id is not None:
            raise ValueError("全局静默的scope_id必须为空")
        if self.scope_type != "global" and self.scope_id is None:
            raise ValueError("集群或节点静默必须提供scope_id")
        return self


class AlertSilenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    scope_type: str
    scope_id: int | None
    metric_code: str | None
    severity: str | None
    start_at: datetime
    end_at: datetime
    reason: str
    created_by: int
    enabled: bool
    created_at: datetime
    updated_at: datetime
    active: bool = False


class SysConfigUpsert(InputModel):
    config_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")
    config_value: str = Field(max_length=4096)
    value_type: ConfigValueType
    description: str | None = Field(default=None, max_length=255)
    operator_id: PositiveId | None = None


class SysConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    config_key: str
    config_value: str
    value_type: str
    description: str | None
    updated_by: int | None
    updated_at: datetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int | None
    username: str | None
    action: str
    resource_type: str | None
    resource_id: str | None
    method: str | None
    path: str | None
    request_id: str | None
    detail_json: dict[str, Any] | None
    client_ip: str | None
    user_agent: str | None
    result: str
    created_at: datetime


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
