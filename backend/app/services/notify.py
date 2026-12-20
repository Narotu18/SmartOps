import base64
import hashlib
import hmac
import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlparse
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.core.asset_security import CredentialCipher
from app.core.config_store import load_config_values
from app.crud import risk as crud
from app.db.base import utc_now
from app.models.assets import Node
from app.models.risk import AlertRecord, DingtalkRobot, RiskEvent, RiskRule

logger = logging.getLogger(__name__)


class NotifySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    timeout_sec: float = Field(default=5.0, ge=0.5, le=60)
    max_retries: int = Field(default=3, ge=0, le=10)
    retry_base_sec: int = Field(default=30, ge=5, le=600)


def _file_notify_settings() -> NotifySettings:
    path = os.getenv("SMARTOPS_NOTIFY_CONFIG")
    if not path:
        return NotifySettings()
    return NotifySettings.model_validate(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


def load_notify_settings(db: Session | None = None) -> NotifySettings:
    settings = _file_notify_settings()
    if db is None:
        return settings
    overrides = {
        key: value
        for key, value in load_config_values(db, "notify").items()
        if key in NotifySettings.model_fields
    }
    if not overrides:
        return settings
    try:
        return NotifySettings.model_validate({**settings.model_dump(), **overrides})
    except ValidationError:
        logger.warning("Invalid notify.* sys_config values ignored")
        return settings


def _robot_context(robot: DingtalkRobot, field: str) -> str:
    return f"robot:{robot.id}:{field}"


def decrypt_robot(robot: DingtalkRobot) -> tuple[str, str | None]:
    cipher = CredentialCipher.from_environment()
    if robot.encryption_key_id != cipher.key_id:
        raise ValueError("机器人加密密钥版本不匹配")
    webhook = cipher.decrypt(
        robot.webhook_cipher, robot.webhook_iv, _robot_context(robot, "webhook")
    )
    secret = None
    if robot.secret_cipher and robot.secret_iv:
        secret = cipher.decrypt(
            robot.secret_cipher, robot.secret_iv, _robot_context(robot, "secret")
        )
    return webhook, secret


def channel_for_webhook(webhook: str) -> str:
    host = (urlparse(webhook).hostname or "").lower()
    return "wecom" if host.endswith("wecom.qq.com") else "dingtalk"


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _signed_url(webhook: str, secret: str | None) -> str:
    if not secret:
        return webhook
    timestamp = str(int(time.time() * 1000))
    message = f"{timestamp}\n{secret}".encode()
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()
    sign = quote_plus(base64.b64encode(digest).decode("ascii"))
    separator = "&" if "?" in webhook else "?"
    return f"{webhook}{separator}timestamp={timestamp}&sign={sign}"


def _payload(channel: str, robot: DingtalkRobot, title: str, content: str) -> dict:
    if channel == "wecom":
        return {
            "msgtype": "markdown",
            "markdown": {"content": f"**{title}**\n{content}"},
        }
    mobiles = [
        item.strip() for item in (robot.at_mobiles or "").split(",") if item.strip()
    ]
    return {
        "msgtype": "markdown",
        "markdown": {"title": title, "text": f"### {title}\n\n{content}"},
        "at": {"atMobiles": mobiles, "isAtAll": bool(robot.at_all)},
    }


def _sanitize_body(body: str, webhook: str) -> str:
    query = parse_qs(urlparse(webhook).query)
    for key in ("access_token", "key"):
        for value in query.get(key, []):
            if value:
                body = body.replace(value, "***")
    return body


def _send(
    url: str, payload: dict[str, Any], settings: NotifySettings
) -> tuple[int | None, str, bool]:
    try:
        with httpx.Client(timeout=settings.timeout_sec) as client:
            response = client.post(url, json=payload)
    except httpx.HTTPError:
        return None, "网络请求失败", False
    body = _truncate(response.text, 1024)
    try:
        parsed = response.json()
    except ValueError:
        return response.status_code, body, False
    if not isinstance(parsed, dict):
        return response.status_code, body, False
    success = response.status_code == 200 and parsed.get("errcode") == 0
    return response.status_code, body, success


def _next_retry(now: datetime, retry_count: int, settings: NotifySettings) -> datetime:
    delay = min(settings.retry_base_sec * (2 ** max(retry_count - 1, 0)), 3600)
    return now + timedelta(seconds=delay)


STATE_LABELS = {
    "failed": "运行失败",
    "activating": "启动中或自动重启",
    "active": "运行中",
    "inactive": "未运行",
    "deactivating": "停止中",
}

ALERT_TITLES = {
    "cpu_user_pct": "CPU 使用率",
    "cpu_sys_pct": "CPU 使用率",
    "cpu_iowait_pct": "CPU IO 等待",
    "cpu_steal_pct": "CPU 被抢占",
    "cpu_idle_pct": "CPU 空闲率",
    "load1": "系统负载",
    "load5": "系统负载",
    "load15": "系统负载",
    "cpu_procs_blocked": "阻塞进程",
    "mem_used_pct": "内存使用率",
    "mem_swap_used_pct": "Swap 使用率",
    "mem_oom_kill_count": "OOM 杀进程次数",
    "fs_used_pct": "文件系统使用率",
    "fs_inode_used_pct": "文件系统 inode 使用率",
    "fs_readonly": "文件系统只读",
    "disk_await_ms": "磁盘 IO 等待",
    "disk_util_pct": "磁盘 IO 繁忙度",
    "disk_read_kbps": "磁盘读速率",
    "disk_write_kbps": "磁盘写速率",
    "nic_link_state": "网卡链路状态",
    "nic_rx_errors": "网卡接收错误",
    "nic_tx_errors": "网卡发送错误",
    "nic_rx_dropped": "网卡接收丢包",
    "nic_tx_dropped": "网卡发送丢包",
    "nic_rx_kbps": "网卡接收速率",
    "nic_tx_kbps": "网卡发送速率",
    "raid_ctrl_status": "RAID 控制器状态",
    "raid_ctrl_temperature_c": "RAID 控制器温度",
    "raid_vd_state": "RAID 虚拟盘状态",
    "raid_vd_bg_progress_pct": "RAID 后台任务进度",
    "raid_pd_state": "RAID 物理盘状态",
    "raid_pd_smart_status": "RAID 物理盘 SMART 状态",
    "raid_pd_predictive_failure": "RAID 物理盘预测故障",
    "raid_pd_media_error_count": "RAID 物理盘介质错误",
    "raid_pd_temperature_c": "RAID 物理盘温度",
    "raid_pd_rebuild_pct": "RAID 物理盘重建进度",
    "service_active_state": "服务状态",
    "service_restart_count": "服务重启",
    "kernel_event_count": "内核错误日志",
    "new_error_event_count": "内核错误日志",
    "ipmi_event_count": "硬件告警日志",
    "smart_health_issue_count": "磁盘健康检查",
    "memory_edac_ce_count": "内存可纠正错误",
    "memory_edac_ue_count": "内存不可纠正错误",
}


def alert_title_for(metric_code: str, fallback: str) -> str:
    return ALERT_TITLES.get(metric_code, fallback)


def _alert_content(
    node: Node, rule: RiskRule, event: RiskEvent, cluster_id: int
) -> tuple[str, str]:
    title = alert_title_for(event.metric_code, rule.name)
    evidence = event.evidence_json if isinstance(event.evidence_json, dict) else {}
    if event.current_value is not None:
        current_text = str(event.current_value)
    elif evidence.get("current_state") is not None:
        state = str(evidence["current_state"])
        current_text = f"{STATE_LABELS.get(state, state)}（{state}）"
    else:
        current_text = "—"
    lines = [
        f"- 节点：{node.hostname} ({node.ip})",
        f"- 集群ID：{cluster_id}",
        f"- 规则：{rule.name} ({rule.rule_code})",
        f"- 检测指标：{title} ({event.metric_code})",
        f"- 监测对象：{event.dimension or '全局'}",
        f"- 当前值：{current_text}",
    ]
    if event.baseline_value is not None:
        lines.append(f"- 基线值：{event.baseline_value}")
    if event.deviation_ratio is not None:
        lines.append(f"- 偏离比例：{event.deviation_ratio}%")
    if event.risk_score is not None:
        lines.append(f"- 风险评分：{event.risk_score}")
    if evidence.get("run_id") is not None:
        lines.append(f"- 采集批次：{evidence['run_id']}")
    if evidence.get("sample_count") is not None:
        lines.append(f"- 命中样本数：{evidence['sample_count']}")
    lines.extend(
        [
            f"- 事件编号：{event.event_no}",
            f"- 首次触发：{event.first_triggered_at.isoformat()}",
            f"- 最近触发：{event.last_triggered_at.isoformat()}",
        ]
    )
    return title, "\n".join(lines)


def create_alert_for_event(
    db: Session,
    event: RiskEvent,
    node: Node,
    rule: RiskRule,
    cluster_id: int,
) -> AlertRecord | None:
    robots = crud.robots_for_node(db, cluster_id, node.id)
    now = utc_now()
    title, content = _alert_content(node, rule, event, cluster_id)
    silence = crud.active_silence(
        db, cluster_id, node.id, rule.metric_code, event.severity, now
    )
    suppressed_reason = "静默规则生效" if silence is not None else None
    if suppressed_reason is None and rule.silence_window_sec > 0:
        last = crud.last_alert_for_event(db, event.id)
        if (
            last is not None
            and (now - last.created_at).total_seconds() < rule.silence_window_sec
        ):
            suppressed_reason = "重复通知抑制窗口内"
    robot = robots[0] if robots else None
    if robot is None:
        # 未配置通知机器人时仍落站内告警，保证告警中心可见可追溯，不进行外部推送
        alert = crud.insert_alert(
            db,
            {
                "alert_no": f"AL{now:%Y%m%d%H%M%S}{uuid4().hex[:6]}",
                "risk_event_id": event.id,
                "cluster_id": cluster_id,
                "node_id": node.id,
                "channel": "internal",
                "robot_id": None,
                "severity": event.severity,
                "title": title,
                "content": content,
                "push_status": "suppressed" if suppressed_reason else "recorded",
                "retry_count": 0,
                "created_at": now,
                "next_retry_at": None,
                "response_body": suppressed_reason or "未配置通知机器人，已记录站内告警",
                "sent_at": None if suppressed_reason else now,
            },
        )
        db.commit()
        return alert
    webhook = None
    channel = "dingtalk"
    try:
        webhook, _ = decrypt_robot(robot)
        channel = channel_for_webhook(webhook)
    except ValueError:
        webhook = None
    alert = crud.insert_alert(
        db,
        {
            "alert_no": f"AL{now:%Y%m%d%H%M%S}{uuid4().hex[:6]}",
            "risk_event_id": event.id,
            "cluster_id": cluster_id,
            "node_id": node.id,
            "channel": channel,
            "robot_id": robot.id,
            "severity": event.severity,
            "title": title,
            "content": content,
            "push_status": "suppressed" if suppressed_reason else "pending",
            "retry_count": 0,
            "created_at": now,
            "next_retry_at": None if suppressed_reason else now,
        },
    )
    db.commit()
    if suppressed_reason:
        return alert
    push_alert(db, alert, robot=robot, webhook=webhook)
    return alert


def push_alert(
    db: Session,
    alert: AlertRecord,
    robot: DingtalkRobot | None = None,
    webhook: str | None = None,
) -> AlertRecord:
    settings = load_notify_settings(db)
    now = utc_now()
    if alert.robot_id is None:
        alert.push_status = "recorded"
        alert.next_retry_at = None
        alert.response_body = alert.response_body or "站内告警无需外部推送"
        db.commit()
        return alert
    robot = robot or crud.get_robot(db, alert.robot_id)
    if robot is None or not robot.enabled:
        alert.push_status = "failed"
        alert.next_retry_at = None
        alert.response_body = "机器人不存在或已禁用"
        db.commit()
        return alert
    if webhook is None:
        try:
            webhook, secret = decrypt_robot(robot)
        except ValueError:
            alert.push_status = "failed"
            alert.next_retry_at = None
            alert.response_body = "机器人Webhook解密失败"
            db.commit()
            return alert
    else:
        try:
            _, secret = decrypt_robot(robot)
        except ValueError:
            secret = None
    channel = channel_for_webhook(webhook)
    alert.channel = channel
    recent = crud.count_recent_sent(db, robot.id, now - timedelta(seconds=60))
    if recent >= robot.rate_limit_per_min:
        alert.push_status = "suppressed"
        alert.next_retry_at = now + timedelta(seconds=60)
        alert.response_body = "机器人每分钟限流，延后重试"
        db.commit()
        return alert
    url = _signed_url(webhook, secret)
    status_code, body, success = _send(
        url, _payload(channel, robot, alert.title, alert.content), settings
    )
    alert.http_status = status_code
    alert.response_body = _sanitize_body(body, webhook)
    if success:
        alert.push_status = "success"
        alert.sent_at = now
        alert.next_retry_at = None
    else:
        alert.retry_count += 1
        if alert.retry_count >= settings.max_retries:
            alert.push_status = "failed"
            alert.next_retry_at = None
        else:
            alert.push_status = "retry"
            alert.next_retry_at = _next_retry(now, alert.retry_count, settings)
    db.commit()
    return alert


def dispatch_pending_alerts(db: Session) -> int:
    settings = load_notify_settings(db)
    sent = 0
    for alert in crud.pending_alerts(db, utc_now()):
        if alert.retry_count >= settings.max_retries:
            alert.push_status = "failed"
            alert.next_retry_at = None
            db.commit()
            continue
        push_alert(db, alert)
        sent += 1
    return sent
