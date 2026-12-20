import time
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.asset_security import CredentialCipher
from app.crud import assets as crud
from app.crud import system as system_crud
from app.db.base import utc_now
from app.models.assets import Cluster, Node
from app.schemas.assets import (
    ClusterCreate,
    ClusterRead,
    ClusterSummary,
    ClusterUpdate,
    ConnectionTestResult,
    NodeConnectionTestRequest,
    NodeCreate,
    NodeRead,
    NodeUpdate,
    Page,
    SSHCredentialCreate,
)


class AssetError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class AuditContext:
    method: str
    path: str
    client_ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def _truncate(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value if len(value) <= limit else value[:limit]


def _write_audit(
    db: Session,
    context: AuditContext,
    action: str,
    node_id: int | None,
    operator_id: int,
    operator_name: str,
    detail: dict[str, Any],
    result: str = "success",
) -> None:
    system_crud.insert_audit_log(
        db,
        {
            "user_id": operator_id,
            "username": _truncate(operator_name, 64),
            "action": action,
            "resource_type": "node",
            "resource_id": str(node_id) if node_id is not None else None,
            "method": context.method,
            "path": _truncate(context.path, 255),
            "request_id": _truncate(context.request_id, 64),
            "detail_json": detail,
            "client_ip": _truncate(context.client_ip, 45),
            "user_agent": _truncate(context.user_agent, 255),
            "result": result,
        },
    )


def get_cluster(db: Session, cluster_id: int) -> Cluster:
    cluster = crud.get_cluster(db, cluster_id)
    if cluster is None:
        raise AssetError(404, "集群不存在")
    return cluster


def list_clusters(
    db: Session, page: int, page_size: int, env: str | None, status: bool | None
) -> Page[ClusterRead]:
    rows, total = crud.list_clusters(db, page, page_size, env, status)
    return Page(
        items=[ClusterRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def create_cluster(db: Session, data: ClusterCreate) -> Cluster:
    try:
        cluster = crud.insert_cluster(db, data.model_dump())
        db.commit()
        db.refresh(cluster)
        return cluster
    except IntegrityError as exc:
        db.rollback()
        raise AssetError(409, "集群编码或名称已存在") from exc


def _write_cluster_audit(
    db: Session,
    context: AuditContext,
    action: str,
    cluster_id: int,
    operator_id: int,
    operator_name: str,
    detail: dict[str, Any],
) -> None:
    system_crud.insert_audit_log(
        db,
        {
            "user_id": operator_id,
            "username": _truncate(operator_name, 64),
            "action": action,
            "resource_type": "cluster",
            "resource_id": str(cluster_id),
            "method": context.method,
            "path": _truncate(context.path, 255),
            "request_id": _truncate(context.request_id, 64),
            "detail_json": detail,
            "client_ip": _truncate(context.client_ip, 45),
            "user_agent": _truncate(context.user_agent, 255),
            "result": "success",
        },
    )


def update_cluster(
    db: Session,
    cluster_id: int,
    data: ClusterUpdate,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> Cluster:
    cluster = get_cluster(db, cluster_id)
    values = data.model_dump(exclude_unset=True)
    if not values:
        return cluster
    try:
        crud.update_cluster(cluster, values, db)
        _write_cluster_audit(
            db,
            context,
            "cluster.update",
            cluster.id,
            operator_id,
            operator_name,
            {"changed_fields": sorted(values)},
        )
        db.commit()
        db.refresh(cluster)
        return cluster
    except IntegrityError as exc:
        db.rollback()
        raise AssetError(409, "集群编码或名称已存在") from exc


def delete_cluster(
    db: Session,
    cluster_id: int,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> None:
    cluster = get_cluster(db, cluster_id)
    node_count = crud.count_active_cluster_nodes(db, cluster.id)
    if node_count:
        raise AssetError(409, f"集群下仍有 {node_count} 台有效节点，不能删除")
    try:
        crud.soft_delete_cluster(db, cluster)
        _write_cluster_audit(
            db,
            context,
            "cluster.delete",
            cluster.id,
            operator_id,
            operator_name,
            {"cluster_code": cluster.cluster_code, "name": cluster.name},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_node(db: Session, node_id: int) -> Node:
    node = crud.get_node(db, node_id)
    if node is None:
        raise AssetError(404, "节点不存在")
    return node


def list_nodes(
    db: Session,
    page: int,
    page_size: int,
    cluster_id: int | None,
    status: str | None,
    monitor_enabled: bool | None,
) -> Page[NodeRead]:
    rows, total = crud.list_nodes(
        db, page, page_size, cluster_id, status, monitor_enabled
    )
    return Page(
        items=[NodeRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def _validate_policy(
    db: Session,
    policy_id: int | None,
    cluster_id: int,
    node_id: int | None = None,
    require_enabled: bool = False,
) -> None:
    if policy_id is None:
        return
    policy = crud.get_policy(db, policy_id)
    if policy is None:
        raise AssetError(422, "采集策略不存在")
    if require_enabled and not policy.enabled:
        raise AssetError(422, "采集模板已停用，不能绑定到节点，请先启用模板")
    if policy.scope_type == "node":
        if node_id is None:
            raise AssetError(422, "新建节点不能绑定其他节点的专属策略")
        if policy.scope_id != node_id:
            raise AssetError(422, "采集策略不属于当前节点")
        return
    if policy.scope_type == "cluster" and policy.scope_id != cluster_id:
        raise AssetError(422, "采集策略不属于目标集群")
    if policy.scope_type == "region":
        cluster = get_cluster(db, cluster_id)
        if not cluster.region or policy.scope_region != cluster.region:
            raise AssetError(422, "采集策略不属于目标区域")


def create_node(db: Session, data: NodeCreate) -> Node:
    get_cluster(db, data.cluster_id)
    _validate_policy(
        db, data.collect_policy_id, data.cluster_id, require_enabled=True
    )
    credential = data.credential
    cipher = None
    if credential is not None:
        try:
            cipher = CredentialCipher.from_environment()
        except ValueError as exc:
            raise AssetError(503, "凭据加密配置不可用，请联系管理员") from exc
    try:
        values = data.model_dump(exclude={"credential", "ip"})
        values["ip"] = str(data.ip)
        node = crud.insert_node(db, values)
        if credential is not None and cipher is not None:
            context = f"node:{node.id}:username:{node.ssh_user}"
            secret, nonce = cipher.encrypt(
                credential.secret.get_secret_value(), f"{context}:secret"
            )
            passphrase, passphrase_nonce = None, None
            if credential.passphrase is not None:
                passphrase, passphrase_nonce = cipher.encrypt(
                    credential.passphrase.get_secret_value(), f"{context}:passphrase"
                )
            crud.insert_credential(
                db,
                {
                    "node_id": node.id,
                    "username": node.ssh_user,
                    "auth_type": credential.auth_type,
                    "secret_cipher": secret,
                    "secret_iv": nonce,
                    "encryption_key_id": cipher.key_id,
                    "passphrase_cipher": passphrase,
                    "passphrase_iv": passphrase_nonce,
                },
            )
        db.commit()
        db.refresh(node)
        return node
    except IntegrityError as exc:
        db.rollback()
        raise AssetError(409, "节点地址已存在或关联资产发生变化，请刷新后重试") from exc
    except Exception:
        db.rollback()
        raise


def update_node(
    db: Session,
    node_id: int,
    data: NodeUpdate,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> Node:
    node = get_node(db, node_id)
    values = data.model_dump(exclude_unset=True)
    if not values:
        return node
    cluster_id = values.get("cluster_id", node.cluster_id)
    if "cluster_id" in values:
        get_cluster(db, cluster_id)
    if "cluster_id" in values or "collect_policy_id" in values:
        policy_id = values.get("collect_policy_id", node.collect_policy_id)
        _validate_policy(
            db,
            policy_id,
            cluster_id,
            node.id,
            require_enabled="collect_policy_id" in values,
        )
    if "ip" in values:
        values["ip"] = str(values["ip"])
    try:
        crud.update_node(db, node, values)
        _write_audit(
            db,
            context,
            "node.update",
            node.id,
            operator_id,
            operator_name,
            {"fields": sorted(values)},
        )
        db.commit()
        db.refresh(node)
        return node
    except IntegrityError as exc:
        db.rollback()
        raise AssetError(409, "节点地址已存在或关联资产发生变化，请刷新后重试") from exc
    except Exception:
        db.rollback()
        raise


def batch_update_nodes(
    db: Session,
    data: Any,
    operator_id: int,
    operator_name: str,
    context: "AuditContext",
) -> list[int]:
    node_ids = list(dict.fromkeys(data.node_ids))
    nodes = [get_node(db, node_id) for node_id in node_ids]
    values: dict[str, Any] = {}
    for field in ("monitor_enabled", "collect_interval_sec"):
        if field in data.model_fields_set:
            values[field] = getattr(data, field)
    if "collect_policy_id" in data.model_fields_set:
        policy_id = data.collect_policy_id
        for node in nodes:
            _validate_policy(
                db, policy_id, node.cluster_id, node.id, require_enabled=True
            )
        values["collect_policy_id"] = policy_id
    try:
        for node in nodes:
            crud.update_node(db, node, values)
            _write_audit(
                db,
                context,
                "node.batch_update",
                node.id,
                operator_id,
                operator_name,
                {"fields": sorted(values)},
            )
        db.commit()
        return node_ids
    except Exception:
        db.rollback()
        raise


def delete_node(
    db: Session,
    node_id: int,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> None:
    node = get_node(db, node_id)
    detail = {
        "cluster_id": node.cluster_id,
        "hostname": node.hostname,
        "ip": node.ip,
    }
    try:
        crud.deactivate_credential(db, node_id)
        crud.soft_delete_node(db, node)
        _write_audit(
            db, context, "node.delete", node.id, operator_id, operator_name, detail
        )
        db.commit()
    except Exception:
        db.rollback()
        raise


def rotate_credential(
    db: Session,
    node_id: int,
    data: SSHCredentialCreate,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> Node:
    node = get_node(db, node_id)
    try:
        cipher = CredentialCipher.from_environment()
    except ValueError as exc:
        raise AssetError(503, "凭据加密配置不可用，请联系管理员") from exc
    aad = f"node:{node.id}:username:{node.ssh_user}"
    secret, nonce = cipher.encrypt(data.secret.get_secret_value(), f"{aad}:secret")
    passphrase, passphrase_nonce = None, None
    if data.passphrase is not None:
        passphrase, passphrase_nonce = cipher.encrypt(
            data.passphrase.get_secret_value(), f"{aad}:passphrase"
        )
    values = {
        "username": node.ssh_user,
        "auth_type": data.auth_type,
        "secret_cipher": secret,
        "secret_iv": nonce,
        "encryption_key_id": cipher.key_id,
        "key_fingerprint": None,
        "passphrase_cipher": passphrase,
        "passphrase_iv": passphrase_nonce,
        "is_active": True,
        "rotated_at": utc_now(),
    }
    existing = crud.get_credential(db, node_id)
    try:
        if existing is None:
            crud.insert_credential(db, {"node_id": node.id, **values})
        else:
            crud.update_credential(db, existing, values)
        _write_audit(
            db,
            context,
            "node.credential.rotate",
            node.id,
            operator_id,
            operator_name,
            {
                "auth_type": data.auth_type,
                "has_passphrase": data.passphrase is not None,
            },
        )
        db.commit()
        db.refresh(node)
        return node
    except IntegrityError as exc:
        db.rollback()
        raise AssetError(409, "节点凭据关联冲突，请刷新后重试") from exc
    except Exception:
        db.rollback()
        raise


def _duration_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


def test_connection(
    db: Session,
    node_id: int,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> ConnectionTestResult:
    node = get_node(db, node_id)
    credential = crud.get_credential(db, node_id)
    if credential is None or not credential.is_active:
        raise AssetError(409, "节点未录入可用的SSH凭据")
    from app.collector.config import load_settings
    from app.collector.ssh import SSHError, SSHSession

    settings = load_settings(db)
    started = time.monotonic()
    try:
        with SSHSession(
            node, credential, settings.timeout_sec, settings.max_output_bytes
        ):
            pass
    except SSHError as exc:
        result = ConnectionTestResult(
            success=False, duration_ms=_duration_ms(started), message=str(exc)
        )
    else:
        result = ConnectionTestResult(
            success=True,
            duration_ms=_duration_ms(started),
            message="SSH连接成功，主机公钥校验通过",
        )
    try:
        _write_audit(
            db,
            context,
            "node.connection.test",
            node.id,
            operator_id,
            operator_name,
            {"success": result.success, "duration_ms": result.duration_ms},
            result="success" if result.success else "failed",
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


def test_connection_preflight(
    db: Session,
    data: NodeConnectionTestRequest,
    operator_id: int,
    operator_name: str,
    context: AuditContext,
) -> ConnectionTestResult:
    try:
        cipher = CredentialCipher.from_environment()
    except ValueError as exc:
        raise AssetError(503, "凭据加密配置不可用，请联系管理员") from exc
    credential_data = data.credential
    aad = f"node:0:username:{data.ssh_user}"
    secret, nonce = cipher.encrypt(credential_data.secret.get_secret_value(), f"{aad}:secret")
    passphrase = None
    passphrase_nonce = None
    if credential_data.passphrase is not None:
        passphrase, passphrase_nonce = cipher.encrypt(
            credential_data.passphrase.get_secret_value(), f"{aad}:passphrase"
        )
    node = SimpleNamespace(
        id=0,
        ip=str(data.ip),
        ssh_port=data.ssh_port,
        ssh_user=data.ssh_user,
        host_key_algorithm=data.host_key_algorithm,
        host_key_public=data.host_key_public,
    )
    credential = SimpleNamespace(
        is_active=True,
        node_id=0,
        username=data.ssh_user,
        auth_type=credential_data.auth_type,
        encryption_key_id=cipher.key_id,
        secret_cipher=secret,
        secret_iv=nonce,
        passphrase_cipher=passphrase,
        passphrase_iv=passphrase_nonce,
    )
    from app.collector.config import load_settings
    from app.collector.ssh import SSHError, SSHSession

    settings = load_settings(db)
    started = time.monotonic()
    discovered: dict[str, str] | None = None
    try:
        with SSHSession(
            node,
            credential,
            settings.timeout_sec,
            settings.max_output_bytes,
            allow_unpinned=True,
        ) as session:
            discovered = getattr(session, "discovered_host_key", None)
    except SSHError as exc:
        result = ConnectionTestResult(
            success=False, duration_ms=_duration_ms(started), message=str(exc)
        )
    else:
        result = ConnectionTestResult(
            success=True,
            duration_ms=_duration_ms(started),
            message="SSH连接成功，主机公钥校验通过",
            host_key_algorithm=(discovered or {}).get("algorithm"),
            host_key_public=(discovered or {}).get("public"),
            host_key_fingerprint=(discovered or {}).get("fingerprint"),
        )
    try:
        _write_audit(
            db,
            context,
            "node.connection.test.preflight",
            None,
            operator_id,
            operator_name,
            {
                "success": result.success,
                "duration_ms": result.duration_ms,
                "ip": str(data.ip),
                "ssh_port": data.ssh_port,
            },
            result="success" if result.success else "failed",
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


def cluster_summary(db: Session, cluster_id: int) -> ClusterSummary:
    get_cluster(db, cluster_id)
    nodes = crud.node_statistics(db, cluster_id)
    risks, risk_nodes = crud.active_risk_statistics(db, cluster_id)
    return ClusterSummary(
        cluster_id=cluster_id,
        **nodes,
        active_risk_events=sum(risks.values()),
        risk_nodes=risk_nodes,
        risks_by_severity={
            severity: risks.get(severity, 0) for severity in ("P0", "P1", "P2", "P3")
        },
    )
