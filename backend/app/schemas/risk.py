from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveId = Annotated[int, Field(gt=0)]
Severity = Literal["P0", "P1", "P2", "P3"]
ScopeType = Literal["global", "cluster", "node"]
RuleOperator = Literal[
    "gt",
    "gte",
    "lt",
    "lte",
    "eq",
    "ne",
    "in",
    "not_in",
    "contains",
    "rate_gt",
    "zscore_gt",
    "predict_full",
]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RiskRuleUpsert(InputModel):
    id: PositiveId | None = None
    rule_code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.\-]+$")
    name: str = Field(min_length=1, max_length=128)
    metric_code: str = Field(min_length=1, max_length=64)
    dimension_pattern: str | None = Field(default=None, max_length=128)
    operator: RuleOperator
    threshold_value: Decimal | None = None
    threshold_unit: str | None = Field(default=None, max_length=16)
    duration_sec: int = Field(default=0, ge=0, le=86400)
    compare_window_sec: int = Field(default=300, ge=0, le=604800)
    baseline_window_days: int | None = Field(default=None, ge=1, le=365)
    severity: Severity
    scope_type: ScopeType = "global"
    scope_id: PositiveId | None = None
    dedup_window_sec: int = Field(default=300, ge=0, le=86400)
    silence_window_sec: int = Field(default=1800, ge=0, le=604800)
    enabled: bool = True
    description: str | None = Field(default=None, max_length=512)
    parameters_json: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> "RiskRuleUpsert":
        if self.scope_type == "global" and self.scope_id is not None:
            raise ValueError("全局规则的scope_id必须为空")
        if self.scope_type != "global" and self.scope_id is None:
            raise ValueError("集群或节点规则必须提供scope_id")
        return self


class RiskRuleToggle(InputModel):
    enabled: bool


class RiskRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    rule_code: str
    name: str
    metric_code: str
    dimension_pattern: str | None
    operator: str
    threshold_value: Decimal | None
    threshold_unit: str | None
    duration_sec: int
    compare_window_sec: int
    baseline_window_days: int | None
    severity: str
    scope_type: str
    scope_id: int | None
    dedup_window_sec: int
    silence_window_sec: int
    enabled: bool
    description: str | None
    parameters_json: dict[str, Any] | None
    version: int
    created_by: int | None
    created_at: datetime
    updated_at: datetime


class RiskRuleValidateRequest(InputModel):
    metric_code: str = Field(min_length=1, max_length=64)
    dimension_pattern: str | None = Field(default=None, max_length=128)
    operator: RuleOperator
    threshold_value: Decimal | None = None
    threshold_unit: str | None = Field(default=None, max_length=16)
    duration_sec: int = Field(default=0, ge=0, le=86400)
    compare_window_sec: int = Field(default=300, ge=0, le=604800)
    baseline_window_days: int | None = Field(default=None, ge=1, le=365)
    severity: Severity = "P2"
    scope_type: ScopeType = "global"
    scope_id: PositiveId | None = None
    parameters_json: dict[str, Any] | None = None


class MetricInfo(BaseModel):
    code: str
    kind: str
    unit: str | None
    dimension_supported: bool
    model: str
    aggregation: str
    label: str = ""
    dimension_label: str | None = None
    item_key: str = ""
    item_label: str = ""
    item_keys: list[str] = []
    description: str = ""


class RiskRuleValidation(BaseModel):
    valid: bool
    errors: list[str]
    warnings: list[str]
    metric: MetricInfo | None
    normalized_operator: str
    severity: str


class RiskEventSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_no: str
    rule_id: int
    rule_code: str | None = None
    rule_name: str | None = None
    metric_code: str
    metric_label: str | None = None
    metric_unit: str | None = None
    dimension: str
    dimension_label: str | None = None
    current_value: Decimal | None
    baseline_value: Decimal | None
    deviation_ratio: Decimal | None
    risk_score: Decimal | None
    severity: str
    status: str
    first_triggered_at: datetime
    last_triggered_at: datetime
    trigger_count: int
    evidence_json: dict[str, Any]


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    alert_no: str
    risk_event_id: int
    cluster_id: int
    node_id: int
    channel: str
    robot_id: int | None
    severity: str
    title: str
    content: str
    push_status: str
    retry_count: int
    next_retry_at: datetime | None
    http_status: int | None
    response_body: str | None
    sent_at: datetime | None
    ack_status: str
    ack_by: int | None
    ack_at: datetime | None
    ack_note: str | None
    created_at: datetime


class AlertDetail(AlertRead):
    risk_event: RiskEventSummary


class AlertAckRequest(InputModel):
    ack_by: PositiveId | None = None
    ack_note: str | None = Field(default=None, max_length=512)


class AlertRetryRequest(InputModel):
    operator_id: PositiveId | None = None


class AlertAnalysisNoteRequest(InputModel):
    note: str = Field(min_length=1, max_length=480)
    call_id: PositiveId | None = None


class AlertRetryResult(BaseModel):
    alert: AlertDetail
    risk_exists: bool
    risk_event_status: str
    evaluated_rules: int
    triggered_rules: int


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
