from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    ID_TYPE,
    Base,
    CreatedMixin,
    IdMixin,
    TimestampMixin,
    UTCDateTime,
)


class AiModel(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_model"
    __table_args__ = (
        CheckConstraint("mode IN ('local','provider')", name="mode"),
        {"comment": "智能分析模型记录；供应商API Key仅存AES-GCM密文"},
    )
    name: Mapped[str] = mapped_column(String(80), comment="展示名称")
    mode: Mapped[str] = mapped_column(
        String(16), default="provider", comment="local/provider"
    )
    provider: Mapped[str] = mapped_column(
        String(32), default="custom", comment="本地或供应商编码"
    )
    base_url: Mapped[str] = mapped_column(String(255), comment="OpenAI兼容服务地址")
    model_name: Mapped[str] = mapped_column(String(128), comment="模型标识")
    api_key_cipher: Mapped[str | None] = mapped_column(Text, comment="API Key密文")
    api_key_nonce: Mapped[str | None] = mapped_column(
        String(64), comment="AES-GCM nonce"
    )
    api_key_key_id: Mapped[str | None] = mapped_column(
        String(64), comment="加密密钥版本"
    )
    secret_context: Mapped[str | None] = mapped_column(
        String(64), comment="AES-GCM附加认证上下文"
    )
    timeout_sec: Mapped[int] = mapped_column(
        Integer, default=60, comment="单次请求超时秒数"
    )
    temperature: Mapped[float] = mapped_column(
        Float, default=0.2, comment="采样温度"
    )
    top_p: Mapped[float] = mapped_column(
        Float, default=1.0, server_default="1.0", comment="核采样Top P"
    )
    presence_penalty: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0", comment="存在惩罚"
    )
    frequency_penalty: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0", comment="频率惩罚"
    )
    max_tokens: Mapped[int] = mapped_column(
        Integer, default=8192, comment="最大输出Token"
    )
    input_tokens: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="上下文输入窗口Token；为空使用默认裁剪"
    )
    full_url: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", comment="服务地址是否为完整请求URL"
    )
    supports_vision: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", comment="是否支持图片输入"
    )
    model_series: Mapped[str] = mapped_column(
        String(32), default="default", server_default="default", comment="模型系列"
    )
    reasoning_param: Mapped[str | None] = mapped_column(
        String(64), comment="思考/推理参数路径，如 reasoning_effort"
    )
    reasoning_efforts: Mapped[str | None] = mapped_column(
        String(128), comment="逗号分隔的推理强度档位"
    )
    default_reasoning_effort: Mapped[str | None] = mapped_column(
        String(32), comment="默认推理强度"
    )
    note: Mapped[str | None] = mapped_column(String(255), comment="备注")
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否默认模型"
    )


class AiCallLog(IdMixin, CreatedMixin, Base):
    __tablename__ = "ai_call_log"
    __table_args__ = (
        Index("ix_ai_call_log_time", "created_at"),
        Index("ix_ai_call_log_model", "model_id"),
        Index("ix_ai_call_log_user", "user_id"),
        {"comment": "智能分析模型调用记录，仅记录元数据与脱敏摘要，不存完整Prompt"},
    )
    user_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="调用用户"
    )
    model_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("ai_model.id"), comment="模型ID"
    )
    model_name: Mapped[str | None] = mapped_column(String(80), comment="模型名称快照")
    mode: Mapped[str | None] = mapped_column(String(16), comment="本地/供应商快照")
    provider: Mapped[str | None] = mapped_column(String(32), comment="供应商快照")
    purpose: Mapped[str] = mapped_column(
        String(16), default="chat", comment="chat/test"
    )
    success: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否成功")
    latency_ms: Mapped[int | None] = mapped_column(Integer, comment="耗时毫秒")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, comment="输入Token")
    completion_tokens: Mapped[int | None] = mapped_column(
        Integer, comment="输出Token"
    )
    total_tokens: Mapped[int | None] = mapped_column(Integer, comment="总Token")
    error_code: Mapped[str | None] = mapped_column(String(64), comment="错误编码")
    error_message: Mapped[str | None] = mapped_column(
        String(255), comment="脱敏错误摘要"
    )
    request_id: Mapped[str | None] = mapped_column(String(64), comment="请求链路ID")
    attachment_count: Mapped[int] = mapped_column(
        Integer, default=0, comment="附件数量"
    )
    masked: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否经过敏感信息脱敏"
    )


class AiKnowledge(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_knowledge"
    __table_args__ = (
        Index("ix_ai_knowledge_category", "category"),
        {"comment": "智能分析知识库：运维手册、历史故障案例与厂商文档"},
    )
    title: Mapped[str] = mapped_column(String(120), comment="标题")
    category: Mapped[str] = mapped_column(
        String(32), default="runbook", comment="runbook/case/vendor/other"
    )
    tags: Mapped[str | None] = mapped_column(String(255), comment="逗号分隔标签")
    content: Mapped[str] = mapped_column(Text, comment="知识正文")
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用"
    )
    created_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="创建人"
    )
    updated_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="更新人"
    )


class AiFeedback(IdMixin, CreatedMixin, Base):
    __tablename__ = "ai_feedback"
    __table_args__ = (
        Index("ix_ai_feedback_call", "call_id"),
        CheckConstraint("rating IN ('up','down')", name="rating"),
        {"comment": "智能分析回答反馈，用于后续效果评估"},
    )
    call_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("ai_call_log.id"), comment="关联调用记录"
    )
    user_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="反馈用户"
    )
    model_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("ai_model.id"), comment="模型ID"
    )
    session_id: Mapped[str | None] = mapped_column(String(64), comment="会话标识")
    message_id: Mapped[str | None] = mapped_column(String(64), comment="消息标识")
    rating: Mapped[str] = mapped_column(String(8), comment="up/down")
    note: Mapped[str | None] = mapped_column(String(512), comment="反馈说明")
    detail_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="扩展信息")
