from datetime import datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator


class CollectItemFilter(BaseModel):
    exclude_keywords: list[str] = Field(default_factory=list)
    _exclude_keywords_provided: bool = PrivateAttr(default=False)

    @model_validator(mode="after")
    def clean_exclude_keywords(self) -> "CollectItemFilter":
        self._exclude_keywords_provided = "exclude_keywords" in self.model_fields_set
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in self.exclude_keywords:
            for part in re.split(r"[,，\n\r]", str(raw)):
                item = part.strip()
                if not item:
                    continue
                if any(ord(char) < 32 or ord(char) == 127 for char in item):
                    raise ValueError("排除关键字不能包含控制字符")
                if len(item) > 40:
                    raise ValueError("单个排除关键字不超过 40 个字符")
                folded = item.casefold()
                if folded not in seen:
                    seen.add(folded)
                    cleaned.append(item)
        if len(cleaned) > 12:
            raise ValueError("排除关键字最多 12 个")
        if sum(len(item) for item in cleaned) > 240:
            raise ValueError("排除关键字总长度不超过 240 个字符")
        self.exclude_keywords = cleaned
        return self


class CollectCatalogItem(BaseModel):
    key: str
    label: str
    description: str
    category: str
    command_text: str
    default_enabled: bool = True
    source: Literal["builtin", "custom"] = "builtin"
    custom_id: int | None = None
    parser: str = ""
    event_capable: bool = False
    has_override: bool = False
    item_type: Literal["resource", "event"] = "resource"
    hidden: bool = False
    exclude_keywords: list[str] = Field(default_factory=list)


class TemplateAlertRule(BaseModel):
    id: str = ""
    name: str = Field(min_length=1, max_length=64)
    item_key: str = Field(min_length=1, max_length=64)
    min_severity: Literal["P0", "P1", "P2", "P3"] = "P1"
    keywords: str = Field(default="", max_length=255)
    only_new: bool = True
    enabled: bool = True


class CollectPolicyWrite(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    scope_type: Literal["global", "region", "cluster", "node"] = "global"
    scope_id: int | None = Field(default=None, gt=0)
    scope_region: str | None = Field(default=None, max_length=64)
    interval_sec: int = Field(default=300, ge=60, le=3600)
    raid_interval_sec: int = Field(default=900, ge=60, le=86400)
    kernel_interval_sec: int = Field(default=600, ge=60, le=86400)
    ipmi_retention_value: int = Field(default=1, ge=1, le=999)
    ipmi_retention_unit: Literal["minute", "hour", "day", "week", "month"] = "day"
    kernel_retention_value: int = Field(default=7, ge=1, le=999)
    kernel_retention_unit: Literal["minute", "hour", "day", "week", "month"] = "day"
    timeout_sec: int = Field(default=20, ge=1, le=300)
    retry_times: int = Field(default=1, ge=0, le=4)
    items_json: dict[str, bool] = Field(default_factory=dict)
    command_overrides: dict[str, str] = Field(default_factory=dict)
    alert_rules: list[TemplateAlertRule] = Field(default_factory=list)
    enabled: bool = True

    @model_validator(mode="after")
    def validate_scope(self) -> "CollectPolicyWrite":
        self.scope_region = (self.scope_region or "").strip() or None
        if self.scope_type == "global":
            if self.scope_id is not None or self.scope_region is not None:
                raise ValueError("全局采集模板不需要指定作用域对象")
        elif self.scope_type == "region":
            if self.scope_id is not None:
                raise ValueError("区域采集模板不能同时指定集群或节点对象")
            if not self.scope_region:
                raise ValueError("请填写区域作用域名称")
        else:
            if self.scope_id is None:
                raise ValueError("请选择采集模板的作用域对象")
            self.scope_region = None
        return self


class CollectPolicyRead(CollectPolicyWrite):
    model_config = ConfigDict(from_attributes=True)
    id: int
    scope_label: str
    version: int
    bound_node_count: int
    created_at: datetime
    updated_at: datetime


class CollectPreviewItem(BaseModel):
    key: str
    label: str
    description: str
    category: str
    command_text: str
    enabled: bool
    parser: str = ""
    source: str = "builtin"
    exclude_keywords: list[str] = Field(default_factory=list)


class CollectPreview(BaseModel):
    node_id: int
    policy_id: int | None
    policy_name: str
    policy_scope_label: str = ""
    policy_version: int | None
    policy_enabled: bool
    using_default: bool
    monitor_enabled: bool
    cluster_enabled: bool
    manual_allowed: bool = True
    timeout_sec: int
    retry_times: int
    enabled_count: int
    total_count: int
    items: list[CollectPreviewItem]


class BuiltinCollectItemWrite(CollectItemFilter):
    name: str = Field(min_length=1, max_length=64)
    category: str = Field(default="other", min_length=1, max_length=32)
    description: str = Field(default="", max_length=255)
    command_text: str = Field(min_length=1, max_length=512)
    default_enabled: bool = True


class CustomCollectItemWrite(CollectItemFilter):
    name: str = Field(min_length=1, max_length=64)
    category: str = Field(default="hardware", min_length=1, max_length=32)
    description: str = Field(default="", max_length=255)
    command_text: str = Field(min_length=1, max_length=512)
    parser_key: Literal["raw", "dmesg", "log_events", "ipmi_sel"] = "raw"
    default_enabled: bool = False


class CustomCollectItemRead(CustomCollectItemWrite):
    id: int
    key: str
    created_at: datetime
    updated_at: datetime


class CollectRunItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int
    command_key: str
    command_text: str
    category: str
    label: str = ""
    parse_status: str
    parse_error: str | None
    exit_code: int | None
    duration_ms: int | None
    stdout_size: int | None
    output_truncated: bool | None
    created_at: datetime


class CollectRunItemsRead(BaseModel):
    run_id: int
    node_id: int
    status: str
    policy_id: int | None
    policy_version: int | None
    policy_snapshot: dict[str, Any] | None
    items: list[CollectRunItemRead]
