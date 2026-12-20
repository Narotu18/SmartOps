from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

PositiveId = Annotated[int, Field(gt=0)]
SSHUser = Literal["root", "cloud"]
NodeStatus = Literal["online", "offline", "fault", "uncollected", "unknown"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ClusterCreate(InputModel):
    cluster_code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    env: Literal["prod", "staging", "test"] = "prod"
    region: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    status: bool = True


class ClusterUpdate(InputModel):
    cluster_code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=64)
    env: Literal["prod", "staging", "test"] | None = None
    region: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    status: bool | None = None

    @model_validator(mode="after")
    def non_nullable_fields(self):
        for key in ("cluster_code", "name", "env", "status"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key}不能为空")
        return self


class ClusterRead(ClusterCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


class SSHCredentialCreate(InputModel):
    auth_type: Literal["password", "key"]
    secret: SecretStr = Field(min_length=1, max_length=65536)
    passphrase: SecretStr | None = Field(default=None, min_length=1, max_length=4096)

    @model_validator(mode="after")
    def validate_passphrase(self) -> "SSHCredentialCreate":
        if self.auth_type == "password" and self.passphrase is not None:
            raise ValueError("密码认证不接受私钥口令")
        return self


class NodeCreate(InputModel):
    cluster_id: PositiveId
    hostname: str = Field(min_length=1, max_length=128)
    ip: IPv4Address | IPv6Address
    ssh_user: SSHUser
    ssh_port: int = Field(default=22, ge=1, le=65535)
    host_key_algorithm: str | None = Field(default=None, max_length=64)
    host_key_public: str | None = Field(default=None, max_length=16384)
    host_key_fingerprint: str | None = Field(default=None, max_length=128)
    os_type: str | None = Field(default=None, max_length=32)
    os_version: str | None = Field(default=None, max_length=64)
    kernel_version: str | None = Field(default=None, max_length=64)
    cpu_cores: int | None = Field(default=None, gt=0)
    mem_total_kb: int | None = Field(default=None, gt=0)
    node_role: str | None = Field(default=None, max_length=32)
    rack: str | None = Field(default=None, max_length=64)
    room: str | None = Field(default=None, max_length=64)
    tags: str | None = Field(default=None, max_length=255)
    collect_policy_id: PositiveId | None = None
    monitor_enabled: bool = True
    collect_interval_sec: int = Field(default=300, ge=60, le=3600)
    credential: SSHCredentialCreate | None = None


class NodeConnectionTestRequest(InputModel):
    ip: IPv4Address | IPv6Address
    ssh_user: SSHUser
    ssh_port: int = Field(default=22, ge=1, le=65535)
    host_key_algorithm: str | None = Field(default=None, max_length=64)
    host_key_public: str | None = Field(default=None, max_length=16384)
    credential: SSHCredentialCreate

    @model_validator(mode="after")
    def validate_host_key_pair(self) -> "NodeConnectionTestRequest":
        if bool(self.host_key_algorithm) != bool(self.host_key_public):
            raise ValueError("主机公钥算法与公钥必须同时提供")
        return self


class NodeUpdate(InputModel):
    cluster_id: PositiveId | None = None
    hostname: str | None = Field(default=None, min_length=1, max_length=128)
    ip: IPv4Address | IPv6Address | None = None
    ssh_port: int | None = Field(default=None, ge=1, le=65535)
    host_key_algorithm: str | None = Field(default=None, max_length=64)
    host_key_public: str | None = Field(default=None, max_length=16384)
    host_key_fingerprint: str | None = Field(default=None, max_length=128)
    os_type: str | None = Field(default=None, max_length=32)
    os_version: str | None = Field(default=None, max_length=64)
    kernel_version: str | None = Field(default=None, max_length=64)
    cpu_cores: int | None = Field(default=None, gt=0)
    mem_total_kb: int | None = Field(default=None, gt=0)
    node_role: str | None = Field(default=None, max_length=32)
    rack: str | None = Field(default=None, max_length=64)
    room: str | None = Field(default=None, max_length=64)
    tags: str | None = Field(default=None, max_length=255)
    collect_policy_id: PositiveId | None = None
    monitor_enabled: bool | None = None
    collect_interval_sec: int | None = Field(default=None, ge=60, le=3600)

    @model_validator(mode="after")
    def validate_non_nullable(self) -> "NodeUpdate":
        for name in (
            "cluster_id",
            "hostname",
            "ip",
            "ssh_port",
            "monitor_enabled",
            "collect_interval_sec",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} 不能为 null")
        return self


class BatchNodeUpdate(InputModel):
    node_ids: list[PositiveId] = Field(min_length=1, max_length=200)
    monitor_enabled: bool | None = None
    collect_interval_sec: int | None = Field(default=None, ge=60, le=3600)
    collect_policy_id: PositiveId | None = None

    @model_validator(mode="after")
    def validate_batch(self) -> "BatchNodeUpdate":
        if len(set(self.node_ids)) != len(self.node_ids):
            raise ValueError("节点列表不能包含重复项")
        if not {
            "monitor_enabled",
            "collect_interval_sec",
            "collect_policy_id",
        } & self.model_fields_set:
            raise ValueError("至少提供一个批量更新字段")
        return self


class BatchNodeUpdateResult(BaseModel):
    updated: int
    node_ids: list[int]


class NodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    cluster_id: int
    hostname: str
    ip: str
    ssh_user: str
    ssh_port: int
    host_key_algorithm: str | None
    host_key_public: str | None
    host_key_fingerprint: str | None
    os_type: str | None
    os_version: str | None
    kernel_version: str | None
    cpu_cores: int | None
    mem_total_kb: int | None
    node_role: str | None
    rack: str | None
    room: str | None
    tags: str | None
    collect_policy_id: int | None
    monitor_enabled: bool
    collect_interval_sec: int
    status: str
    last_collect_at: datetime | None
    last_collect_status: str | None
    created_at: datetime
    updated_at: datetime


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class ConnectionTestResult(BaseModel):
    success: bool
    duration_ms: int
    message: str
    host_key_algorithm: str | None = None
    host_key_public: str | None = None
    host_key_fingerprint: str | None = None


class ClusterSummary(BaseModel):
    cluster_id: int
    total_nodes: int
    online_nodes: int
    offline_nodes: int
    unknown_nodes: int
    monitored_nodes: int
    cpu_cores_total: int
    mem_total_kb: int
    last_collect_at: datetime | None
    active_risk_events: int
    risk_nodes: int
    risks_by_severity: dict[str, int]
