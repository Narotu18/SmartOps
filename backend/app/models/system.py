from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    ID_TYPE,
    Base,
    CreatedMixin,
    IdMixin,
    TimestampMixin,
    UTCDateTime,
    utc_now,
)


class SysUser(IdMixin, TimestampMixin, Base):
    __tablename__ = "sys_user"
    __table_args__ = (
        UniqueConstraint("username"),
        CheckConstraint("role IN ('admin','operator','viewer')", name="role"),
        {"comment": "平台用户；禁止内置默认密码和明文密码"},
    )
    username: Mapped[str] = mapped_column(String(64), comment="唯一用户名")
    password_hash: Mapped[str] = mapped_column(
        String(255), comment="Argon2或bcrypt密码哈希"
    )
    display_name: Mapped[str | None] = mapped_column(String(64), comment="显示名称")
    role: Mapped[str] = mapped_column(
        String(16), default="viewer", comment="admin/operator/viewer"
    )
    email: Mapped[str | None] = mapped_column(String(128), comment="邮箱")
    dingtalk_user_id: Mapped[str | None] = mapped_column(
        String(64), comment="钉钉用户标识"
    )
    status: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    last_login_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="最近登录UTC"
    )


class AuditLog(IdMixin, CreatedMixin, Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_time", "created_at"),
        Index("ix_audit_log_user", "user_id"),
        Index("ix_audit_log_action", "action"),
        Index("ix_audit_log_request", "request_id"),
        {"comment": "追加式审计；禁止记录密码、私钥、token及完整Webhook；不做物理分区"},
    )
    user_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="操作用户；系统任务为空"
    )
    username: Mapped[str | None] = mapped_column(String(64), comment="操作用户名快照")
    action: Mapped[str] = mapped_column(String(64), comment="操作编码")
    resource_type: Mapped[str | None] = mapped_column(String(32), comment="资源类型")
    resource_id: Mapped[str | None] = mapped_column(String(64), comment="资源ID")
    method: Mapped[str | None] = mapped_column(
        String(16), comment="HTTP方法，后台任务为空"
    )
    path: Mapped[str | None] = mapped_column(String(255), comment="接口路径")
    request_id: Mapped[str | None] = mapped_column(String(64), comment="链路追踪ID")
    detail_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="变更前后脱敏摘要及执行结果"
    )
    client_ip: Mapped[str | None] = mapped_column(String(45), comment="客户端IP")
    user_agent: Mapped[str | None] = mapped_column(String(255), comment="客户端标识")
    result: Mapped[str] = mapped_column(String(16), comment="success/failed")


class SysConfig(Base):
    __tablename__ = "sys_config"
    __table_args__ = ({"comment": "平台非敏感配置；不得存储加密主密钥及凭据"},)
    config_key: Mapped[str] = mapped_column(
        String(64), primary_key=True, comment="配置键"
    )
    config_value: Mapped[str] = mapped_column(Text, comment="配置值，不存敏感密钥")
    value_type: Mapped[str] = mapped_column(String(16), comment="string/int/json/bool")
    description: Mapped[str | None] = mapped_column(String(255), comment="配置说明")
    updated_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="最近修改用户"
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, comment="更新时间UTC"
    )
