from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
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


class MetricBaseline(IdMixin, Base):
    __tablename__ = "metric_baseline"
    __table_args__ = (
        UniqueConstraint(
            "node_id", "metric_code", "dimension", "window_days", "version"
        ),
        {"comment": "历史指标基线；按版本保留用于风险证据追溯"},
    )
    node_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("node.id"), comment="节点")
    metric_code: Mapped[str] = mapped_column(String(64), comment="指标编码")
    dimension: Mapped[str] = mapped_column(
        String(128),
        default="",
        server_default=text("''"),
        comment="指标维度，无维度为空字符串",
    )
    window_days: Mapped[int] = mapped_column(Integer, comment="基线窗口天数")
    p50: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="50分位值")
    p95: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="95分位值")
    p99: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="99分位值")
    mean: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="均值")
    stddev: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="标准差；为0时不可直接做zscore除法"
    )
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="最小值")
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), comment="最大值")
    sample_count: Mapped[int] = mapped_column(Integer, comment="有效样本数")
    peer_group: Mapped[str | None] = mapped_column(String(64), comment="同角色横向分组")
    calculated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), comment="计算时间UTC"
    )
    window_start: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="样本窗口起点UTC"
    )
    window_end: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="样本窗口终点UTC"
    )
    version: Mapped[int] = mapped_column(Integer, default=1, comment="基线版本")


class RiskRule(IdMixin, TimestampMixin, Base):
    __tablename__ = "risk_rule"
    __table_args__ = (
        UniqueConstraint("rule_code"),
        Index("ix_risk_rule_scope", "scope_type", "scope_id"),
        CheckConstraint("severity IN ('P0','P1','P2','P3')", name="severity"),
        {"comment": "可解释风险规则；变更版本及历史快照写入事件和审计"},
    )
    rule_code: Mapped[str] = mapped_column(String(32), comment="唯一规则编码")
    name: Mapped[str] = mapped_column(String(128), comment="规则名称")
    metric_code: Mapped[str] = mapped_column(String(64), comment="目标指标编码")
    dimension_pattern: Mapped[str | None] = mapped_column(
        String(128), comment="维度匹配表达式，不得作为shell输入"
    )
    operator: Mapped[str] = mapped_column(
        String(32), comment="gt/lt/rate_gt/zscore_gt/predict_full等"
    )
    threshold_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="数值阈值，状态规则可为空"
    )
    threshold_unit: Mapped[str | None] = mapped_column(
        String(16), comment="阈值单位%/KiB/ms/count/day等"
    )
    duration_sec: Mapped[int] = mapped_column(
        Integer, default=0, comment="连续持续时间秒"
    )
    compare_window_sec: Mapped[int] = mapped_column(
        Integer, default=300, comment="历史对比窗口秒"
    )
    baseline_window_days: Mapped[int | None] = mapped_column(
        Integer, comment="基线窗口天数"
    )
    severity: Mapped[str] = mapped_column(String(8), comment="严重等级P0至P3")
    scope_type: Mapped[str] = mapped_column(
        String(16), default="global", comment="global/cluster/node"
    )
    scope_id: Mapped[int | None] = mapped_column(
        ID_TYPE, comment="多态作用范围ID，全局为空，应用校验"
    )
    dedup_window_sec: Mapped[int] = mapped_column(
        Integer, default=300, comment="事件去重窗口秒"
    )
    silence_window_sec: Mapped[int] = mapped_column(
        Integer, default=1800, comment="重复通知抑制窗口秒"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    deleted_flag: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("0"), comment="软删除标记；保留历史事件追溯"
    )
    description: Mapped[str | None] = mapped_column(
        String(512), comment="规则说明及判断依据"
    )
    created_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="创建用户"
    )
    version: Mapped[int] = mapped_column(Integer, default=1, comment="每次修改递增版本")
    parameters_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="最小样本数、状态集合、趋势拟合门槛等参数"
    )


class RiskEvent(IdMixin, TimestampMixin, Base):
    __tablename__ = "risk_event"
    __table_args__ = (
        UniqueConstraint("event_no"),
        UniqueConstraint("dedup_key"),
        Index("ix_risk_event_node_status", "node_id", "status"),
        Index("ix_risk_event_cluster_severity", "cluster_id", "severity"),
        Index("ix_risk_event_last_triggered", "last_triggered_at"),
        CheckConstraint("status IN ('open','acked','closed','ignored')", name="status"),
        CheckConstraint("severity IN ('P0','P1','P2','P3')", name="severity"),
        {
            "comment": "风险事件；dedup_key为含事件周期标识的SHA256，恢复后复发生成新周期，避免终身去重"
        },
    )
    event_no: Mapped[str] = mapped_column(String(32), comment="唯一事件编号")
    dedup_key: Mapped[str] = mapped_column(
        String(128), comment="节点+规则+维度+事件周期的去重键"
    )
    cluster_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("cluster.id"), comment="触发时所属集群"
    )
    node_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("node.id"), comment="节点")
    rule_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("risk_rule.id"), comment="触发规则"
    )
    rule_version: Mapped[int] = mapped_column(Integer, comment="触发时规则版本")
    rule_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON, comment="触发时不可变规则快照"
    )
    metric_code: Mapped[str] = mapped_column(String(64), comment="指标编码")
    dimension: Mapped[str] = mapped_column(String(128), default="", comment="指标维度")
    current_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="当前数值；状态类风险为空"
    )
    baseline_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6), comment="使用的基线值"
    )
    deviation_ratio: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), comment="偏离比例；基线为0时为空"
    )
    risk_score: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), comment="可解释风险分0至100，非故障概率"
    )
    severity: Mapped[str] = mapped_column(String(8), comment="P0/P1/P2/P3")
    status: Mapped[str] = mapped_column(
        String(16), default="open", comment="open/acked/closed/ignored"
    )
    first_triggered_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), comment="首次触发UTC"
    )
    last_triggered_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), comment="最近触发UTC"
    )
    trigger_count: Mapped[int] = mapped_column(
        Integer, default=1, comment="本周期触发次数"
    )
    run_id: Mapped[int | None] = mapped_column(
        ID_TYPE,
        ForeignKey("collect_run.id", ondelete="SET NULL"),
        comment="采集证据；清理前必须固化evidence_json和归档哈希",
    )
    evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, comment="样本、时间、基线版本、拟合质量、命令哈希及批次UUID等证据快照"
    )
    ack_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="确认人"
    )
    ack_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="确认时间UTC"
    )
    closed_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="关闭人，自动恢复为空"
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="关闭时间UTC"
    )
    ignored_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="忽略人"
    )
    ignored_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="忽略时间UTC"
    )
    resolution_note: Mapped[str | None] = mapped_column(
        String(512), comment="关闭或忽略原因；完整变化历史写审计"
    )


class DingtalkRobot(IdMixin, TimestampMixin, Base):
    __tablename__ = "dingtalk_robot"
    __table_args__ = (
        Index("ix_dingtalk_robot_scope", "scope_type", "scope_id"),
        CheckConstraint("rate_limit_per_min > 0", name="rate_limit"),
        {"comment": "钉钉告警通道，全部密钥外置加密，不回传明文"},
    )
    name: Mapped[str] = mapped_column(String(64), comment="机器人名称")
    webhook_cipher: Mapped[str] = mapped_column(
        Text, comment="Webhook AES-GCM密文及标签，Base64"
    )
    webhook_iv: Mapped[str] = mapped_column(
        String(64), comment="Webhook独立12字节随机nonce，Base64"
    )
    secret_cipher: Mapped[str | None] = mapped_column(
        Text, comment="加签密钥AES-GCM密文及标签"
    )
    secret_iv: Mapped[str | None] = mapped_column(
        String(64), comment="加签密钥独立nonce，与Webhook不复用"
    )
    encryption_key_id: Mapped[str] = mapped_column(
        String(64), comment="外置加密密钥版本"
    )
    at_mobiles: Mapped[str | None] = mapped_column(
        String(512), comment="需@的手机号列表，逗号分隔，日志脱敏"
    )
    at_all: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否@全体")
    scope_type: Mapped[str] = mapped_column(
        String(16), default="global", comment="global/cluster/node"
    )
    scope_id: Mapped[int | None] = mapped_column(
        ID_TYPE, comment="多态范围对象ID，应用校验"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    rate_limit_per_min: Mapped[int] = mapped_column(
        Integer, default=15, comment="平台配置的每分钟限流值，非官方额度声明"
    )
    last_test_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="最近测试UTC"
    )
    last_test_result: Mapped[str | None] = mapped_column(
        String(255), comment="最近测试结果脱敏摘要"
    )


class AlertRecord(IdMixin, CreatedMixin, Base):
    __tablename__ = "alert_record"
    __table_args__ = (
        UniqueConstraint("alert_no"),
        Index("ix_alert_record_status_time", "push_status", "created_at"),
        Index("ix_alert_record_cluster_time", "cluster_id", "created_at"),
        Index("ix_alert_record_node_time", "node_id", "created_at"),
        Index("ix_alert_record_retry", "push_status", "next_retry_at"),
        {
            "comment": "告警通知记录；网络超时后重试不保证钉钉外部消息恰好一次，重试历史写审计"
        },
    )
    alert_no: Mapped[str] = mapped_column(String(32), comment="唯一告警编号")
    risk_event_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("risk_event.id"), index=True, comment="关联风险事件"
    )
    cluster_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("cluster.id"), comment="集群"
    )
    node_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("node.id"), comment="节点")
    channel: Mapped[str] = mapped_column(
        String(16), default="dingtalk", comment="通知通道 dingtalk/wecom/internal"
    )
    robot_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("dingtalk_robot.id"), comment="机器人；站内告警为空"
    )
    severity: Mapped[str] = mapped_column(String(8), comment="严重等级P0至P3")
    title: Mapped[str] = mapped_column(String(255), comment="告警标题")
    content: Mapped[str] = mapped_column(Text, comment="脱敏告警正文及证据摘要")
    push_status: Mapped[str] = mapped_column(
        String(16),
        default="pending",
        comment="pending/success/failed/retry/suppressed/recorded",
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0, comment="已重试次数")
    next_retry_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="下次重试时间UTC"
    )
    http_status: Mapped[int | None] = mapped_column(Integer, comment="最近推送HTTP状态")
    response_body: Mapped[str | None] = mapped_column(
        String(1024), comment="钉钉业务响应脱敏摘要；HTTP200不代表业务成功"
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="最近成功发送时间UTC"
    )
    ack_status: Mapped[str] = mapped_column(
        String(16), default="pending", comment="pending/acked"
    )
    ack_by: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="确认人"
    )
    ack_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), comment="确认时间UTC"
    )
    ack_note: Mapped[str | None] = mapped_column(String(512), comment="确认备注")


class AlertSilence(IdMixin, TimestampMixin, Base):
    __tablename__ = "alert_silence"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="time_range"),
        Index(
            "ix_alert_silence_scope_time",
            "scope_type",
            "scope_id",
            "start_at",
            "end_at",
        ),
        {"comment": "静默仅抑制通知，不停止采集及风险事件生成"},
    )
    name: Mapped[str] = mapped_column(String(64), comment="静默名称")
    scope_type: Mapped[str] = mapped_column(String(16), comment="global/cluster/node")
    scope_id: Mapped[int | None] = mapped_column(
        ID_TYPE, comment="多态范围ID，应用校验"
    )
    metric_code: Mapped[str | None] = mapped_column(
        String(64), comment="指标编码，空表示全部"
    )
    severity: Mapped[str | None] = mapped_column(String(8), comment="等级，空表示全部")
    start_at: Mapped[datetime] = mapped_column(UTCDateTime(), comment="静默开始UTC")
    end_at: Mapped[datetime] = mapped_column(UTCDateTime(), comment="静默结束UTC")
    reason: Mapped[str] = mapped_column(String(255), comment="静默原因")
    created_by: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("sys_user.id"), comment="创建用户"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
