import hashlib
import threading
import time
from datetime import datetime
from uuid import uuid4

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.collector.adapter import parse_command
from app.collector.parsers import ParseError
from app.collector.config import load_settings
from app.collector.registry import VERSION, Command, commands
from app.collector.ssh import (
    SSHError,
    SSHResult,
    SSHSession,
    SSHTimeoutError,
    SSHUnreachableError,
)
from app.crud import collection as crud
from app.core.timeutil import (
    DEFAULT_IPMI_RETENTION_UNIT,
    DEFAULT_IPMI_RETENTION_VALUE,
    DEFAULT_KERNEL_RETENTION_UNIT,
    DEFAULT_KERNEL_RETENTION_VALUE,
    retention_cutoff,
)
from app.db.base import utc_now
from app.models.assets import CollectPolicy, CollectRun, Node, NodeCredential
from app.services.assets import AssetError, get_cluster, get_node
from app.services.collection_policy import (
    catalog_default_map,
    effective_commands,
    item_enabled,
    item_meta,
    resolve_effective_policy,
)

_locks_guard = threading.Lock()
_active_nodes: set[int] = set()


def _retention_settings(policy: CollectPolicy | None) -> dict[str, object]:
    return {
        "ipmi_value": policy.ipmi_retention_value
        if policy is not None
        else DEFAULT_IPMI_RETENTION_VALUE,
        "ipmi_unit": policy.ipmi_retention_unit
        if policy is not None
        else DEFAULT_IPMI_RETENTION_UNIT,
        "kernel_value": policy.kernel_retention_value
        if policy is not None
        else DEFAULT_KERNEL_RETENTION_VALUE,
        "kernel_unit": policy.kernel_retention_unit
        if policy is not None
        else DEFAULT_KERNEL_RETENTION_UNIT,
    }


def _filter_records_by_retention(
    records: list[tuple[str, dict]], now, retention: dict[str, object]
) -> list[tuple[str, dict]]:
    """超出保留窗口的历史事件不再入库；无事件时间的日志按本次采集时间判断。"""
    ipmi_cutoff = retention_cutoff(
        int(retention["ipmi_value"]), str(retention["ipmi_unit"]), now
    )
    kernel_cutoff = retention_cutoff(
        int(retention["kernel_value"]), str(retention["kernel_unit"]), now
    )
    filtered: list[tuple[str, dict]] = []
    for model_name, values in records:
        if model_name == "IpmiEvent":
            anchor = values.get("event_time")
            if anchor is not None and anchor < ipmi_cutoff:
                continue
        elif model_name == "KernelEvent":
            anchor = values.get("event_time") or now
            if anchor < kernel_cutoff:
                continue
        filtered.append((model_name, values))
    return filtered


def collect_node(
    db: Session,
    node_id: int,
    trigger_type: str = "manual",
    scheduled_slot: datetime | None = None,
) -> CollectRun:
    with _locks_guard:
        if node_id in _active_nodes:
            raise AssetError(409, "节点正在采集中")
        _active_nodes.add(node_id)
    try:
        return _collect(db, node_id, trigger_type, scheduled_slot)
    finally:
        with _locks_guard:
            _active_nodes.discard(node_id)


def _execute_readonly(
    node: Node,
    credential: NodeCredential,
    command: Command,
    timeout: int,
    max_output_bytes: int,
    retry_times: int,
    allowed_commands: list[Command] | None = None,
) -> SSHResult:
    if not command.text.strip():
        raise ValueError("采集命令不能为空")
    for attempt in range(retry_times + 1):
        try:
            with SSHSession(
                node,
                credential,
                timeout,
                max_output_bytes,
                allowed_commands=allowed_commands,
            ) as ssh:
                return ssh.execute(command)
        except SSHError:
            if attempt == retry_times:
                raise
    raise SSHError("SSH重试次数已耗尽")


def _collect(
    db: Session, node_id: int, trigger_type: str, scheduled_slot: datetime | None
) -> CollectRun:
    node = get_node(db, node_id)
    cluster = get_cluster(db, node.cluster_id)
    if trigger_type not in {"manual", "schedule"}:
        raise AssetError(422, "采集触发类型无效")
    if not cluster.status:
        raise AssetError(409, "集群已停用，无法采集")
    if trigger_type == "schedule" and not node.monitor_enabled:
        raise AssetError(409, "节点定时采集已停用")
    if scheduled_slot is not None:
        previous = crud.existing_run(db, node_id, scheduled_slot)
        if previous is not None:
            return previous
    settings = load_settings(db)
    policy = resolve_effective_policy(db, node)
    if policy is not None:
        if not policy.enabled:
            raise AssetError(409, "采集策略已禁用")
        if (policy.scope_type == "cluster" and policy.scope_id != node.cluster_id) or (
            policy.scope_type == "node" and policy.scope_id != node.id
        ):
            raise AssetError(422, "采集策略作用域不匹配")
    available_commands = effective_commands(db, settings, policy)
    flags = policy.items_json if policy else {}
    if not isinstance(flags, dict) or any(
        key not in {c.key for c in available_commands} or type(value) is not bool
        for key, value in flags.items()
    ):
        raise AssetError(422, "采集项配置必须为白名单键及布尔开关")
    catalog_defaults = catalog_default_map(db)
    selected = [
        c
        for c in available_commands
        if item_enabled(flags, c.key, catalog_defaults.get(c.key))
    ]
    raid_interval = policy.raid_interval_sec if policy else settings.raid_interval_sec
    kernel_interval = (
        policy.kernel_interval_sec if policy else settings.kernel_interval_sec
    )
    if trigger_type == "schedule":
        filtered = []
        now = utc_now()
        for command in selected:
            if command.category in {"raid", "kernel"}:
                interval = (
                    raid_interval if command.category == "raid" else kernel_interval
                )
                last = crud.last_successful_collection(db, node_id, command.key)
                if last is not None and (now - last).total_seconds() < interval:
                    continue
            filtered.append(command)
        selected = filtered
    timeout = policy.timeout_sec if policy else settings.timeout_sec
    requested_retries = policy.retry_times if policy else 0
    retry_times = min(max(requested_retries, 0), 4)
    retention = _retention_settings(policy)
    started = time.monotonic()
    try:
        run = crud.add_run(
            db,
            {
                "run_uuid": str(uuid4()),
                "node_id": node_id,
                "trigger_type": trigger_type,
                "scheduled_slot": scheduled_slot,
                "started_at": utc_now(),
                "status": "running",
                "ssh_user": node.ssh_user,
                "collector_version": VERSION,
                "command_registry_version": VERSION,
                "policy_id": policy.id if policy else None,
                "policy_version": policy.version if policy else None,
                "policy_snapshot": {
                    "timeout_sec": timeout,
                    "items": [c.key for c in selected],
                    "retry_times": retry_times,
                    "requested_retry_times": requested_retries,
                    "max_attempts": retry_times + 1,
                    "max_output_bytes": settings.max_output_bytes,
                    "interval_sec": policy.interval_sec
                    if policy
                    else node.collect_interval_sec,
                    "raid_interval_sec": raid_interval,
                    "kernel_interval_sec": kernel_interval,
                    "ipmi_retention_value": retention["ipmi_value"],
                    "ipmi_retention_unit": retention["ipmi_unit"],
                    "kernel_retention_value": retention["kernel_value"],
                    "kernel_retention_unit": retention["kernel_unit"],
                    "items_json": dict(flags),
                    "commands": [
                        {"key": c.key, "text": c.text, "category": c.category}
                        for c in selected
                    ],
                },
                "items_total": len(selected),
            },
        )
        run_id = run.id
        db.commit()
    except IntegrityError:
        db.rollback()
        if scheduled_slot is not None:
            existing = crud.existing_run(db, node_id, scheduled_slot)
            if existing is not None:
                return existing
        raise AssetError(409, "采集任务冲突") from None
    except Exception:
        db.rollback()
        raise
    error_code = None
    error_msg = None
    failed_summaries: list[str] = []
    try:
        if not selected:
            error_code = "NO_COMMANDS"
            error_msg = "没有可执行的采集命令"
        else:
            credential = crud.credential_for_node(db, node_id)
            if credential is None:
                raise SSHError("节点未配置可用SSH凭据")
            for command in selected:
                item = crud.add_item(
                    db,
                    {
                        "run_id": run_id,
                        "command_key": command.key,
                        "command_text": command.text,
                        "category": command.category,
                        "parse_status": "failed",
                        "parser_version": VERSION,
                    },
                )
                item_id = item.id
                db.commit()
                result = None
                try:
                    result = _execute_readonly(
                        node,
                        credential,
                        command,
                        timeout,
                        settings.max_output_bytes,
                        retry_times,
                        selected,
                    )
                    item.exit_code = result.exit_code
                    item.duration_ms = result.duration_ms
                    item.output_truncated = result.truncated
                    item.stdout_sha256 = hashlib.sha256(result.stdout).hexdigest()
                    item.stdout_size = len(result.stdout)
                    if result.exit_code != 0:
                        raise ValueError("命令退出码非零")
                    if result.truncated:
                        raise ValueError("输出超限，拒绝解析截断数据")
                    records = parse_command(
                        command, result.stdout.decode("utf-8", errors="strict")
                    )
                    collected_at = utc_now()
                    records = _filter_records_by_retention(
                        records, collected_at, retention
                    )
                    crud.save_records(db, records, run, item, collected_at)
                    item.parse_status = "success"
                    db.commit()
                except (
                    SSHError,
                    ValueError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    SQLAlchemyError,
                ) as exc:
                    if isinstance(exc, SSHTimeoutError):
                        error_code = "SSH_TIMEOUT"
                        error_msg = "SSH连接或命令执行超时"
                    elif isinstance(exc, SSHUnreachableError):
                        error_code = "SSH_UNREACHABLE"
                        error_msg = "SSH连接不可达，节点可能离线，请检查网络与主机状态"
                    elif isinstance(exc, SSHError):
                        error_code = "SSH_FAILED"
                        error_msg = (
                            "SSH连接或认证失败，请检查凭据、主机公钥、网络与权限"
                        )
                    elif error_code is None:
                        error_code = "COLLECT_FAILED"
                        error_msg = "命令执行、解析或指标保存失败"
                    db.rollback()
                    item = crud.get_item(db, item_id)
                    if result is not None:
                        item.exit_code = result.exit_code
                        item.duration_ms = result.duration_ms
                        item.output_truncated = result.truncated
                        item.stdout_sha256 = hashlib.sha256(result.stdout).hexdigest()
                        item.stdout_size = len(result.stdout)
                    item.parse_status = "failed"
                    if isinstance(exc, SSHTimeoutError):
                        detail = f"命令执行超时，单次限时 {timeout} 秒"
                    elif isinstance(exc, SSHUnreachableError):
                        detail = "SSH连接不可达，节点可能离线"
                    elif isinstance(exc, SSHError):
                        detail = "SSH命令执行失败，请检查连接、凭据与权限"
                    elif isinstance(exc, ParseError):
                        detail = str(exc) or "输出解析失败"
                    elif (
                        isinstance(exc, ValueError)
                        and result is not None
                        and result.exit_code != 0
                    ):
                        detail = f"命令退出码 {result.exit_code}"
                    elif isinstance(exc, ValueError):
                        detail = str(exc) or "采集结果校验失败"
                    else:
                        detail = "执行或解析失败，请检查工具、权限、超时及输出格式"
                    item.parse_error = detail[:512]
                    failed_summaries.append(
                        f"{command.label or item_meta(command.key, command.category)[0]}：{detail}"
                    )
                    db.commit()
    except SSHTimeoutError:
        db.rollback()
        error_code = "SSH_TIMEOUT"
        error_msg = "SSH连接或命令执行超时"
    except SSHUnreachableError:
        db.rollback()
        error_code = "SSH_UNREACHABLE"
        error_msg = "SSH连接不可达，节点可能离线，请检查网络与主机状态"
    except SSHError:
        db.rollback()
        error_code = "SSH_FAILED"
        error_msg = "SSH连接或认证失败，请检查凭据、主机公钥、网络与权限"
    except (ValueError, OSError, RuntimeError, TypeError, SQLAlchemyError):
        db.rollback()
        error_code = "COLLECT_FAILED"
        error_msg = "采集任务失败，详细原因未对外披露"
    try:
        run = crud.get_run(db, run_id)
        run.items_success = crud.successful_item_count(db, run_id)
        run.items_failed = run.items_total - run.items_success
        run.status = (
            "partial"
            if run.items_failed and run.items_success
            else "failed"
            if run.items_failed or error_code
            else "success"
        )
        if failed_summaries:
            summary = "失败项：" + "；".join(failed_summaries[:5])
            if len(failed_summaries) > 5:
                summary += f"；等共 {len(failed_summaries)} 项"
            error_msg = summary[:1024]
        run.error_code = error_code
        run.error_msg = error_msg
        run.finished_at = utc_now()
        run.duration_ms = int((time.monotonic() - started) * 1000)
        node = get_node(db, node_id)
        node.last_collect_at = run.finished_at
        node.last_collect_status = run.status
        node.last_collect_error = run.error_msg
        if run.status in ("success", "partial"):
            node.status = "online"
        elif error_code in ("SSH_TIMEOUT", "SSH_UNREACHABLE"):
            node.status = "offline"
        else:
            node.status = "fault"
        db.commit()
        db.refresh(run)
    except Exception:
        db.rollback()
        raise
    if run.status in ("success", "partial"):
        try:
            cleanup_now = utc_now()
            crud.cleanup_expired_events(
                db,
                node_id,
                retention_cutoff(
                    int(retention["ipmi_value"]),
                    str(retention["ipmi_unit"]),
                    cleanup_now,
                ),
                retention_cutoff(
                    int(retention["kernel_value"]),
                    str(retention["kernel_unit"]),
                    cleanup_now,
                ),
            )
        except (SQLAlchemyError, ValueError):
            db.rollback()
        from app.services.risk import RiskError, evaluate_node_risks

        try:
            evaluate_node_risks(db, node_id, run.id)
        except (RiskError, SQLAlchemyError, ValueError, OSError, RuntimeError):
            db.rollback()
        try:
            from app.services.collection_alerts import evaluate_template_alerts

            fresh_node = get_node(db, node_id)
            fresh_policy = resolve_effective_policy(db, fresh_node)
            if fresh_policy is not None:
                fresh_settings = load_settings(db)
                command_map = {
                    command.key: command
                    for command in effective_commands(
                        db, fresh_settings, fresh_policy
                    )
                }
                evaluate_template_alerts(
                    db, fresh_node, run.id, fresh_policy, command_map
                )
        except (SQLAlchemyError, ValueError, RuntimeError, TypeError, OSError):
            db.rollback()
    return run


def batch_collect(db: Session, node_ids: list[int]) -> dict[str, object]:
    results: list[dict[str, object]] = []
    success = 0
    failed = 0
    for node_id in node_ids:
        try:
            run = _collect(db, node_id, "manual", None)
            ok = run.status in ("success", "partial")
            if ok:
                success += 1
            else:
                failed += 1
            results.append(
                {
                    "node_id": node_id,
                    "status": run.status,
                    "items_success": run.items_success,
                    "items_failed": run.items_failed,
                    "error": run.error_msg,
                }
            )
        except AssetError as exc:
            db.rollback()
            failed += 1
            results.append(
                {
                    "node_id": node_id,
                    "status": "failed",
                    "items_success": 0,
                    "items_failed": 0,
                    "error": str(exc),
                }
            )
        except (SQLAlchemyError, ValueError, RuntimeError, OSError) as exc:
            db.rollback()
            failed += 1
            results.append(
                {
                    "node_id": node_id,
                    "status": "failed",
                    "items_success": 0,
                    "items_failed": 0,
                    "error": type(exc).__name__,
                }
            )
    return {
        "total": len(node_ids),
        "success": success,
        "failed": failed,
        "results": results,
    }
