import re
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

PositiveId = Annotated[int, Field(gt=0)]
ModelMode = Literal["local", "provider"]
AiRole = Literal["system", "user", "assistant"]
FeedbackRating = Literal["up", "down"]
REASONING_PARAM_PATTERN = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$"
)


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AiModelUpsert(InputModel):
    id: PositiveId | None = None
    name: str = Field(min_length=1, max_length=80)
    mode: ModelMode = "provider"
    provider: str = Field(default="custom", min_length=1, max_length=32)
    base_url: str = Field(min_length=1, max_length=255)
    model: str = Field(min_length=1, max_length=128)
    api_key: SecretStr | None = None
    clear_api_key: bool = False
    timeout_sec: int = Field(default=60, ge=10, le=300)
    temperature: float = Field(default=0.2, ge=0, le=1)
    top_p: float = Field(default=1.0, ge=0, le=1)
    presence_penalty: float = Field(default=0.0, ge=-2, le=2)
    frequency_penalty: float = Field(default=0.0, ge=-2, le=2)
    max_tokens: int = Field(default=8192, ge=256, le=131072)
    input_tokens: int | None = Field(default=None, ge=1024, le=2_000_000)
    full_url: bool = False
    supports_vision: bool = False
    model_series: str = Field(default="default", min_length=1, max_length=32)
    reasoning_param: str | None = Field(default=None, max_length=64)
    reasoning_efforts: str | None = Field(default=None, max_length=128)
    default_reasoning_effort: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_key(self) -> "AiModelUpsert":
        if self.mode == "local":
            self.provider = "local"
            self.clear_api_key = True
            self.api_key = None
        if self.api_key is not None and len(self.api_key.get_secret_value()) > 512:
            raise ValueError("API Key 长度超出限制")
        param = (self.reasoning_param or "").strip()
        if param and not REASONING_PARAM_PATTERN.match(param):
            raise ValueError("思考参数路径不合法，示例：reasoning_effort 或 reasoning.effort")
        efforts: list[str] = []
        for raw in re.split(r"[,，]", self.reasoning_efforts or ""):
            value = raw.strip()
            if value and value not in efforts:
                efforts.append(value)
        if len(efforts) > 8 or any(len(item) > 24 for item in efforts):
            raise ValueError("推理强度档位最多 8 个且每项不超过 24 个字符")
        cleaned_efforts = ",".join(efforts)
        if len(cleaned_efforts) > 128:
            raise ValueError("推理强度档位总长度超出限制")
        default_effort = (self.default_reasoning_effort or "").strip()
        if not param:
            efforts = []
            cleaned_efforts = ""
            default_effort = ""
        if default_effort and efforts and default_effort not in efforts:
            raise ValueError("默认推理强度需在已配置的强度档位中")
        if default_effort and not efforts:
            efforts = [default_effort]
            cleaned_efforts = default_effort
        self.reasoning_param = param or None
        self.reasoning_efforts = cleaned_efforts or None
        self.default_reasoning_effort = default_effort or None
        return self


class AiModelRead(BaseModel):
    id: int
    name: str
    mode: str
    provider: str
    base_url: str
    model: str
    has_api_key: bool
    is_default: bool
    timeout_sec: int
    temperature: float
    top_p: float
    presence_penalty: float
    frequency_penalty: float
    max_tokens: int
    input_tokens: int | None
    full_url: bool
    supports_vision: bool
    model_series: str
    reasoning_param: str | None
    reasoning_efforts: str | None
    default_reasoning_effort: str | None
    note: str | None
    created_at: datetime
    updated_at: datetime


class AiModelTestResult(BaseModel):
    ok: bool
    latency_ms: int
    detail: str
    models: list[str] = Field(default_factory=list)


class AiModelsBatchCreate(InputModel):
    models: list[str] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def clean_models(self) -> "AiModelsBatchCreate":
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in self.models:
            value = raw.strip()[:128]
            if not value or value in seen:
                continue
            seen.add(value)
            cleaned.append(value)
        if not cleaned:
            raise ValueError("请选择至少一个模型")
        if len(cleaned) > 50:
            raise ValueError("一次最多添加 50 个模型")
        self.models = cleaned
        return self


class AiModelsBatchResult(BaseModel):
    created: list[AiModelRead]
    skipped: list[str] = Field(default_factory=list)


class AiPolicy(BaseModel):
    mask_sensitive: bool = True
    only_necessary_context: bool = True
    allow_upload: bool = True
    retain_history: bool = True


class AiChatMessage(InputModel):
    role: AiRole
    content: str = Field(min_length=1, max_length=30000)


class AiAttachmentContext(InputModel):
    name: str = Field(min_length=1, max_length=180)
    kind: Literal["image", "text", "file"] = "file"
    text: str | None = Field(default=None, max_length=50000)
    image_data_url: str | None = Field(default=None, max_length=15_000_000)


class AiChatRequest(InputModel):
    model_id: PositiveId
    messages: list[AiChatMessage] = Field(min_length=1, max_length=24)
    attachments: list[AiAttachmentContext] = Field(default_factory=list, max_length=5)
    session_id: str | None = Field(default=None, max_length=64)
    stream: bool = True
    reasoning_effort: str | None = Field(default=None, max_length=32)


class AiFeedbackCreate(InputModel):
    call_id: PositiveId | None = None
    model_id: PositiveId | None = None
    session_id: str | None = Field(default=None, max_length=64)
    message_id: str | None = Field(default=None, max_length=64)
    rating: FeedbackRating
    note: str | None = Field(default=None, max_length=512)


class AiFeedbackRead(BaseModel):
    id: int
    call_id: int | None
    model_id: int | None
    rating: str
    created_at: datetime


class AiContextRequest(InputModel):
    window_minutes: int = Field(default=60, ge=5, le=1440)
    include_kernel_events: bool = True
    include_risk_events: bool = True
    max_chars: int = Field(default=8000, ge=1000, le=30000)


class AiContextSummary(BaseModel):
    hostname: str
    ip: str
    cluster_name: str | None
    status: str
    last_collect_status: str | None
    last_collect_at: datetime | None
    cpu_text: str
    memory_text: str
    fs_text: str
    service_text: str
    kernel_text: str
    risk_text: str


class AiContextResponse(BaseModel):
    node_id: int
    window_minutes: int
    text: str
    char_count: int
    truncated: bool
    estimated_tokens: int
    evidence: list[str]
    summary: AiContextSummary


class AiKnowledgeUpsert(InputModel):
    title: str = Field(min_length=1, max_length=120)
    category: Literal["runbook", "case", "vendor", "other"] = "runbook"
    tags: str | None = Field(default=None, max_length=255)
    content: str = Field(min_length=1, max_length=300000)
    enabled: bool = True


class AiKnowledgeRead(BaseModel):
    id: int
    title: str
    category: str
    tags: str | None
    content: str
    enabled: bool
    created_at: datetime
    updated_at: datetime


class AiAttachmentParseRequest(InputModel):
    name: str = Field(min_length=1, max_length=180)
    content_base64: str = Field(min_length=1, max_length=8_000_000)


class AiAttachmentChunk(BaseModel):
    index: int
    chars: int
    preview: str
    text: str


class AiAttachmentParseResponse(BaseModel):
    name: str
    file_type: str
    total_chars: int
    extracted_chars: int
    chunks: list[AiAttachmentChunk]
    recommended_chunk: int = 0
    note: str


class AiUsageSummary(BaseModel):
    calls_total: int
    calls_success: int
    calls_failed: int
    failure_rate: float
    avg_latency_ms: float | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    feedback_up: int
    feedback_down: int
    by_model: list[dict[str, Any]] = Field(default_factory=list)
