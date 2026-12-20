import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.collector.ssh import SSHError
from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.assets import Cluster, CollectPolicy, Node, NodeCredential
from app.models.risk import RiskEvent, RiskRule
from app.models.system import AuditLog, SysUser


class AssetAPITests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = build_engine(
            f"sqlite:///{Path(self.directory.name).as_posix()}/test.db"
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        application = create_app()

        def override_db():
            with self.sessions() as session:
                yield session

        application.dependency_overrides[get_db] = override_db
        application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "admin",
        }
        self.application = application
        with self.sessions() as db:
            db.add(
                SysUser(
                    id=1,
                    username="test",
                    password_hash="unit-test",
                    role="admin",
                    status=True,
                )
            )
            db.commit()
        self.client = TestClient(application)
        self.client.__enter__()
        self.key = os.urandom(32)
        self.env = patch.dict(
            os.environ,
            {
                "SMARTOPS_CREDENTIAL_KEY_ID": "unit-test",
                "SMARTOPS_CREDENTIAL_KEY": base64.b64encode(self.key).decode(),
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.client.__exit__(None, None, None)
        self.engine.dispose()
        self.directory.cleanup()

    def cluster(self, code="cluster-1"):
        response = self.client.post(
            "/clusters", json={"cluster_code": code, "name": code}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def node(self, cluster_id, ip="192.0.2.1", **extra):
        return self.client.post(
            "/nodes",
            json={
                "cluster_id": cluster_id,
                "hostname": "server-1",
                "ip": ip,
                "ssh_user": "root",
                **extra,
            },
        )

    def test_cluster_create_detail_list_conflicts_and_version(self):
        cluster_id = self.cluster()
        self.assertEqual(
            self.client.get(f"/clusters/{cluster_id}").json()["env"], "prod"
        )
        self.assertEqual(self.client.get("/clusters").json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/clusters").json()["total"], 1)
        self.assertEqual(self.client.get("/clusters?env=test").json()["total"], 0)
        for payload in (
            {"cluster_code": "cluster-1", "name": "another"},
            {"cluster_code": "another", "name": "cluster-1"},
        ):
            self.assertEqual(
                self.client.post("/clusters", json=payload).status_code, 409
            )
        self.assertEqual(self.client.get("/clusters/999").status_code, 404)
        self.assertEqual(self.client.get("/clusters/0").status_code, 422)
        self.assertEqual(self.client.get("/clusters?page_size=101").status_code, 422)

    def test_cluster_update_status_conflict_and_audit(self):
        cluster_id = self.cluster()
        response = self.client.patch(
            f"/clusters/{cluster_id}",
            json={"name": "生产集群", "region": "上海", "status": False},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["name"], "生产集群")
        self.assertFalse(response.json()["status"])
        response = self.client.patch(
            f"/api/v1/clusters/{cluster_id}", json={"owner": "运维组"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["owner"], "运维组")
        for key in ("cluster_code", "name", "env", "status"):
            self.assertEqual(
                self.client.patch(f"/clusters/{cluster_id}", json={key: None}).status_code,
                422,
            )
        self.cluster("cluster-2")
        self.assertEqual(
            self.client.patch(
                f"/clusters/{cluster_id}", json={"name": "cluster-2"}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.patch("/clusters/999", json={"name": "missing"}).status_code,
            404,
        )
        with self.sessions() as db:
            audits = db.scalars(
                select(AuditLog).where(AuditLog.action == "cluster.update")
            ).all()
            self.assertEqual(len(audits), 2)
            self.assertTrue(all(item.resource_type == "cluster" for item in audits))

    def test_cluster_delete_requires_no_active_nodes_and_preserves_history(self):
        empty_id = self.cluster("empty-cluster")
        response = self.client.delete(f"/clusters/{empty_id}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(self.client.get(f"/clusters/{empty_id}").status_code, 404)
        self.assertEqual(
            self.client.post(
                "/clusters", json={"cluster_code": "empty-cluster", "name": "重新创建"}
            ).status_code,
            201,
        )

        blocked_id = self.cluster("blocked-cluster")
        node_id = self.node(blocked_id).json()["id"]
        response = self.client.delete(f"/clusters/{blocked_id}")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("1 台有效节点", response.json()["detail"])
        self.assertEqual(self.client.get(f"/clusters/{blocked_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/nodes/{node_id}").status_code, 204)
        self.assertEqual(self.client.delete(f"/clusters/{blocked_id}").status_code, 204)
        self.assertEqual(self.client.delete(f"/clusters/{blocked_id}").status_code, 404)
        with self.sessions() as db:
            deleted = db.get(Cluster, blocked_id)
            self.assertEqual(deleted.deleted_flag, blocked_id)
            self.assertIsNotNone(deleted.deleted_at)
            self.assertFalse(deleted.status)
            audits = db.scalars(
                select(AuditLog).where(AuditLog.action == "cluster.delete")
            ).all()
            self.assertEqual(len(audits), 2)

    def test_node_accounts_ipv6_filters_and_duplicate(self):
        cid = self.cluster()
        root = self.node(cid)
        self.assertEqual(root.status_code, 201, root.text)
        cloud = self.node(
            cid, "2001:0db8::1", ssh_user="cloud", ssh_port=2222, monitor_enabled=False
        )
        self.assertEqual(cloud.status_code, 201, cloud.text)
        self.assertEqual(cloud.json()["ip"], "2001:db8::1")
        self.assertEqual(
            self.client.get(f"/nodes/{cloud.json()['id']}").json()["ssh_port"], 2222
        )
        result = self.client.get(f"/nodes?cluster_id={cid}&page_size=1").json()
        self.assertEqual((result["total"], len(result["items"])), (2, 1))
        self.assertEqual(
            self.client.get("/nodes?monitor_enabled=false").json()["total"], 1
        )
        self.assertEqual(self.client.get("/nodes?status=online").json()["total"], 0)
        self.assertEqual(self.node(cid).status_code, 409)
        self.assertEqual(self.node(self.cluster("cluster-2")).status_code, 201)
        self.assertEqual(self.client.get("/nodes/999").status_code, 404)

    def test_validation_and_missing_references(self):
        cid = self.cluster()
        for extra in (
            {"ssh_user": "admin"},
            {"ssh_port": 0},
            {"collect_interval_sec": 1},
            {"command": "reboot"},
        ):
            self.assertEqual(self.node(cid, **extra).status_code, 422)
        self.assertEqual(self.node(cid, "invalid-ip").status_code, 422)
        self.assertEqual(self.node(999).status_code, 404)
        self.assertEqual(self.node(cid, collect_policy_id=999).status_code, 422)
        self.assertEqual(self.client.get("/nodes?cluster_id=-1").status_code, 422)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(Node.id))), 0)

    def test_encrypted_credential_never_returned(self):
        cid = self.cluster()
        response = self.node(
            cid,
            credential={
                "auth_type": "key",
                "secret": "test-private-key",
                "passphrase": "test-passphrase",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        node_id = response.json()["id"]
        for body in (
            response.text,
            self.client.get(f"/nodes/{node_id}").text,
            self.client.get("/nodes").text,
        ):
            self.assertNotIn("test-private-key", body)
            self.assertNotIn("test-passphrase", body)
            self.assertNotIn("secret_cipher", body)
        with self.sessions() as db:
            credential = db.scalar(select(NodeCredential))
            self.assertIsNotNone(credential)
            self.assertEqual(credential.username, "root")
            self.assertNotEqual(credential.secret_iv, credential.passphrase_iv)
            context = f"node:{node_id}:username:root"
            plain = AESGCM(self.key).decrypt(
                base64.b64decode(credential.secret_iv),
                base64.b64decode(credential.secret_cipher),
                f"{context}:secret".encode(),
            )
            self.assertEqual(plain, b"test-private-key")

    def test_credentials_fail_closed_and_validation_redacted(self):
        cid = self.cluster()
        with patch.dict(os.environ, {"SMARTOPS_CREDENTIAL_KEY": ""}):
            response = self.node(
                cid, credential={"auth_type": "password", "secret": "sensitive-value"}
            )
            self.assertEqual(response.status_code, 503)
        response = self.node(
            cid,
            credential={
                "auth_type": "password",
                "secret": "sensitive-value",
                "passphrase": "sensitive-passphrase",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("sensitive-value", response.text)
        self.assertNotIn("sensitive-passphrase", response.text)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(Node.id))), 0)

    def test_soft_deleted_assets_excluded(self):
        cid = self.cluster()
        node_id = self.node(cid).json()["id"]
        with self.sessions() as db:
            node = db.get(Node, node_id)
            node.deleted_flag = node.id
            node.deleted_at = utc_now()
            db.commit()
        self.assertEqual(self.client.get("/nodes").json()["total"], 0)
        self.assertEqual(self.client.get(f"/nodes/{node_id}").status_code, 404)
        self.assertEqual(self.node(cid).status_code, 201)
        with self.sessions() as db:
            cluster = db.get(Cluster, cid)
            cluster.deleted_flag = cid
            cluster.deleted_at = utc_now()
            db.commit()
        self.assertEqual(self.client.get("/clusters").json()["total"], 0)
        self.assertEqual(self.client.get("/nodes").json()["total"], 0)
        self.assertEqual(self.client.get(f"/clusters/{cid}/summary").status_code, 404)
        self.assertEqual(self.node(cid, "192.0.2.9").status_code, 404)

    def test_summary_counts_resources_and_active_risks(self):
        cid = self.cluster()
        empty = self.client.get(f"/clusters/{cid}/summary").json()
        self.assertEqual(empty["total_nodes"], 0)
        self.assertIsNone(empty["last_collect_at"])
        node_id = self.node(cid, cpu_cores=8, mem_total_kb=16384).json()["id"]
        self.node(cid, "192.0.2.2", monitor_enabled=False)
        with self.sessions() as db:
            node = db.get(Node, node_id)
            node.status = "online"
            node.last_collect_at = utc_now()
            rule = RiskRule(
                rule_code="test",
                name="test",
                metric_code="cpu",
                operator="gt",
                severity="P1",
            )
            db.add(rule)
            db.flush()
            for index, status in enumerate(("open", "acked", "closed", "ignored")):
                db.add(
                    RiskEvent(
                        event_no=f"event-{index}",
                        dedup_key=f"key-{index}",
                        cluster_id=cid,
                        node_id=node_id,
                        rule_id=rule.id,
                        rule_version=1,
                        rule_snapshot={},
                        metric_code="cpu",
                        severity="P1",
                        status=status,
                        first_triggered_at=utc_now(),
                        last_triggered_at=utc_now(),
                        evidence_json={},
                    )
                )
            db.commit()
        summary = self.client.get(f"/clusters/{cid}/summary").json()
        self.assertEqual(summary["total_nodes"], 2)
        self.assertEqual(summary["online_nodes"], 1)
        self.assertEqual(summary["unknown_nodes"], 1)
        self.assertEqual(summary["monitored_nodes"], 1)
        self.assertEqual(summary["cpu_cores_total"], 8)
        self.assertEqual(summary["mem_total_kb"], 16384)
        self.assertEqual(summary["active_risk_events"], 2)
        self.assertEqual(summary["risk_nodes"], 1)
        self.assertEqual(
            summary["risks_by_severity"], {"P0": 0, "P1": 2, "P2": 0, "P3": 0}
        )

    def test_policy_scope_and_transaction_rollback(self):
        cid = self.cluster()
        with self.sessions() as db:
            policy = CollectPolicy(
                name="wrong-cluster", scope_type="cluster", scope_id=999
            )
            db.add(policy)
            db.commit()
            policy_id = policy.id
        self.assertEqual(self.node(cid, collect_policy_id=policy_id).status_code, 422)
        with (
            patch(
                "app.services.assets.crud.insert_credential",
                side_effect=RuntimeError("test failure"),
            ),
            self.assertRaises(RuntimeError),
        ):
            self.node(cid, credential={"auth_type": "password", "secret": "test-only"})
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(Node.id))), 0)
            self.assertEqual(db.scalar(select(func.count(NodeCredential.id))), 0)

    def test_node_update_validation_null_and_audit(self):
        cid = self.cluster()
        node_id = self.node(cid).json()["id"]
        response = self.client.patch(
            f"/nodes/{node_id}",
            json={"hostname": "server-2", "ssh_port": 2200, "tags": "a,b"},
            headers={"x-request-id": "update-1", "user-agent": "unit-test"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["hostname"], "server-2")
        self.assertEqual(body["ssh_port"], 2200)
        self.assertEqual(body["tags"], "a,b")
        self.assertEqual(body["ip"], "192.0.2.1")
        self.assertEqual(
            self.client.patch(
                f"/nodes/{node_id}", json={"ssh_user": "cloud"}
            ).status_code,
            422,
        )
        for payload in (
            {"hostname": None},
            {"ip": None},
            {"ssh_port": None},
            {"monitor_enabled": None},
            {"collect_interval_sec": None},
            {"cluster_id": None},
        ):
            self.assertEqual(
                self.client.patch(f"/nodes/{node_id}", json=payload).status_code,
                422,
            )
        self.assertEqual(
            self.client.patch(f"/nodes/{node_id}", json={"ip": "bad"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.patch(f"/nodes/{node_id}", json={"hostname": "  "}).status_code,
            422,
        )
        self.assertEqual(
            self.client.patch(
                f"/nodes/{node_id}", json={"cluster_id": 999}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch("/nodes/999", json={"hostname": "x"}).status_code, 404
        )
        cleared = self.client.patch(
            f"/nodes/{node_id}", json={"tags": None, "node_role": None}
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["tags"])
        self.assertIsNone(cleared.json()["node_role"])
        with self.sessions() as db:
            logs = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
            self.assertEqual(len(logs), 2)
            first = logs[0]
            self.assertEqual(first.user_id, 1)
            self.assertEqual(first.username, "test")
            self.assertEqual(first.action, "node.update")
            self.assertEqual(first.resource_type, "node")
            self.assertEqual(first.resource_id, str(node_id))
            self.assertEqual(first.method, "PATCH")
            self.assertEqual(first.path, f"/nodes/{node_id}")
            self.assertEqual(first.request_id, "update-1")
            self.assertEqual(first.user_agent, "unit-test")
            self.assertEqual(first.result, "success")
            self.assertEqual(
                first.detail_json, {"fields": ["hostname", "ssh_port", "tags"]}
            )
            self.assertEqual(logs[1].detail_json, {"fields": ["node_role", "tags"]})

    def test_node_update_policy_scope_cross_cluster(self):
        cid_a = self.cluster("cluster-a")
        cid_b = self.cluster("cluster-b")
        node_a = self.node(cid_a).json()["id"]
        node_b = self.node(cid_b, "192.0.2.2").json()["id"]
        with self.sessions() as db:
            policy_a = CollectPolicy(name="a", scope_type="cluster", scope_id=cid_a)
            policy_b = CollectPolicy(name="b", scope_type="cluster", scope_id=cid_b)
            own = CollectPolicy(name="own", scope_type="node", scope_id=node_a)
            other = CollectPolicy(name="other", scope_type="node", scope_id=node_b)
            global_policy = CollectPolicy(name="global", scope_type="global")
            db.add_all([policy_a, policy_b, own, other, global_policy])
            db.commit()
            ids = {
                "a": policy_a.id,
                "b": policy_b.id,
                "own": own.id,
                "other": other.id,
                "global": global_policy.id,
            }
        response = self.client.patch(
            f"/nodes/{node_a}", json={"collect_policy_id": ids["a"]}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            self.client.patch(
                f"/nodes/{node_a}", json={"cluster_id": cid_b}
            ).status_code,
            422,
        )
        response = self.client.patch(
            f"/nodes/{node_a}",
            json={"cluster_id": cid_b, "collect_policy_id": ids["b"]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.patch(
            f"/nodes/{node_a}", json={"collect_policy_id": ids["own"]}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            self.client.patch(
                f"/nodes/{node_a}", json={"collect_policy_id": ids["other"]}
            ).status_code,
            422,
        )
        response = self.client.patch(
            f"/nodes/{node_a}", json={"collect_policy_id": ids["global"]}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            self.client.patch(
                f"/nodes/{node_a}", json={"collect_policy_id": 999}
            ).status_code,
            422,
        )
        response = self.client.patch(
            f"/nodes/{node_a}", json={"collect_policy_id": None}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["collect_policy_id"])
        self.assertEqual(
            self.node(cid_a, "192.0.2.3", collect_policy_id=ids["own"]).status_code,
            422,
        )

    def test_node_soft_delete_deactivates_credential_and_allows_ip_reuse(self):
        cid = self.cluster()
        response = self.node(
            cid, credential={"auth_type": "password", "secret": "delete-secret"}
        )
        node_id = response.json()["id"]
        deleted = self.client.delete(
            f"/nodes/{node_id}", headers={"x-request-id": "delete-1"}
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/nodes/{node_id}").status_code, 404)
        self.assertEqual(self.client.get("/nodes").json()["total"], 0)
        with self.sessions() as db:
            node = db.get(Node, node_id)
            self.assertEqual(node.deleted_flag, node_id)
            self.assertIsNotNone(node.deleted_at)
            credential = db.scalar(
                select(NodeCredential).where(NodeCredential.node_id == node_id)
            )
            self.assertIsNotNone(credential)
            self.assertFalse(credential.is_active)
            log = db.scalar(select(AuditLog).where(AuditLog.action == "node.delete"))
            self.assertIsNotNone(log)
            self.assertEqual(log.resource_id, str(node_id))
            self.assertEqual(log.request_id, "delete-1")
            self.assertEqual(log.result, "success")
            self.assertEqual(
                log.detail_json,
                {
                    "cluster_id": cid,
                    "hostname": "server-1",
                    "ip": "192.0.2.1",
                },
            )
            self.assertNotIn("delete-secret", str(log.detail_json))
        again = self.node(cid)
        self.assertEqual(again.status_code, 201, again.text)
        self.assertNotEqual(again.json()["id"], node_id)
        self.assertEqual(self.client.delete("/nodes/999").status_code, 404)

    def test_credential_rotation_encrypts_and_audits_without_secret(self):
        cid = self.cluster()
        node_id = self.node(cid, ssh_user="cloud").json()["id"]
        first = self.client.put(
            f"/nodes/{node_id}/credential",
            json={"auth_type": "password", "secret": "first-secret"},
            headers={"x-request-id": "rotate-1"},
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertNotIn("first-secret", first.text)
        self.assertNotIn("secret_cipher", first.text)
        with self.sessions() as db:
            credential = db.scalar(
                select(NodeCredential).where(NodeCredential.node_id == node_id)
            )
            self.assertEqual(credential.username, "cloud")
            self.assertEqual(credential.auth_type, "password")
            self.assertTrue(credential.is_active)
            self.assertIsNotNone(credential.rotated_at)
            first_cipher = credential.secret_cipher
            first_iv = credential.secret_iv
            plain = AESGCM(self.key).decrypt(
                base64.b64decode(first_iv),
                base64.b64decode(first_cipher),
                f"node:{node_id}:username:cloud:secret".encode(),
            )
            self.assertEqual(plain, b"first-secret")
        second = self.client.put(
            f"/nodes/{node_id}/credential",
            json={
                "auth_type": "key",
                "secret": "second-key",
                "passphrase": "second-passphrase",
            },
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertNotIn("second-key", second.text)
        self.assertNotIn("second-passphrase", second.text)
        with self.sessions() as db:
            credentials = db.scalars(select(NodeCredential)).all()
            self.assertEqual(len(credentials), 1)
            credential = credentials[0]
            self.assertEqual(credential.auth_type, "key")
            self.assertEqual(credential.username, "cloud")
            self.assertNotEqual(credential.secret_cipher, first_cipher)
            self.assertNotEqual(credential.secret_iv, first_iv)
            self.assertIsNone(credential.key_fingerprint)
            self.assertNotEqual(credential.secret_iv, credential.passphrase_iv)
            self.assertIsNotNone(credential.passphrase_iv)
            self.assertIsNotNone(credential.passphrase_cipher)
            secret_plain = AESGCM(self.key).decrypt(
                base64.b64decode(credential.secret_iv),
                base64.b64decode(credential.secret_cipher),
                f"node:{node_id}:username:cloud:secret".encode(),
            )
            passphrase_plain = AESGCM(self.key).decrypt(
                base64.b64decode(credential.passphrase_iv),
                base64.b64decode(credential.passphrase_cipher),
                f"node:{node_id}:username:cloud:passphrase".encode(),
            )
            self.assertEqual(secret_plain, b"second-key")
            self.assertEqual(passphrase_plain, b"second-passphrase")
            logs = db.scalars(
                select(AuditLog)
                .where(AuditLog.action == "node.credential.rotate")
                .order_by(AuditLog.id)
            ).all()
            self.assertEqual(len(logs), 2)
            self.assertEqual(
                logs[0].detail_json,
                {"auth_type": "password", "has_passphrase": False},
            )
            self.assertEqual(
                logs[1].detail_json,
                {"auth_type": "key", "has_passphrase": True},
            )
            self.assertNotIn("second-key", str(logs[1].detail_json))
            self.assertNotIn("second-passphrase", str(logs[1].detail_json))
        self.assertEqual(
            self.client.put(
                f"/nodes/{node_id}/credential",
                json={"auth_type": "password", "secret": "x", "passphrase": "y"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.put(
                "/nodes/999/credential",
                json={"auth_type": "password", "secret": "x"},
            ).status_code,
            404,
        )
        with patch.dict(os.environ, {"SMARTOPS_CREDENTIAL_KEY": ""}):
            self.assertEqual(
                self.client.put(
                    f"/nodes/{node_id}/credential",
                    json={"auth_type": "password", "secret": "x"},
                ).status_code,
                503,
            )

    def test_connection_test_uses_pinned_session_and_audits(self):
        cid = self.cluster()
        no_credential = self.node(cid).json()["id"]
        self.assertEqual(
            self.client.post(f"/nodes/{no_credential}/test-connection").status_code,
            409,
        )
        node_id = self.node(
            cid,
            "192.0.2.2",
            credential={"auth_type": "password", "secret": "conn-secret"},
        ).json()["id"]
        calls = []

        class FakeSession:
            def __init__(self, node, credential, timeout, max_bytes):
                calls.append((node.id, credential.node_id, timeout, max_bytes))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class FailingSession(FakeSession):
            def __enter__(self):
                raise SSHError("连接超时")

        with patch("app.collector.ssh.SSHSession", FakeSession):
            result = self.client.post(
                f"/nodes/{node_id}/test-connection",
                headers={"x-request-id": "test-1"},
            )
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertTrue(body["success"])
        self.assertGreaterEqual(body["duration_ms"], 0)
        self.assertEqual(calls[0][0], node_id)
        self.assertEqual(calls[0][1], node_id)
        with self.sessions() as db:
            log = db.scalar(
                select(AuditLog).where(AuditLog.action == "node.connection.test")
            )
            self.assertIsNotNone(log)
            self.assertEqual(log.result, "success")
            self.assertEqual(log.request_id, "test-1")
            self.assertTrue(log.detail_json["success"])
            self.assertNotIn("conn-secret", str(log.detail_json))
        with patch("app.collector.ssh.SSHSession", FailingSession):
            failed = self.client.post(f"/nodes/{node_id}/test-connection")
        self.assertEqual(failed.status_code, 200, failed.text)
        self.assertFalse(failed.json()["success"])
        self.assertEqual(failed.json()["message"], "连接超时")
        with self.sessions() as db:
            logs = db.scalars(
                select(AuditLog)
                .where(AuditLog.action == "node.connection.test")
                .order_by(AuditLog.id)
            ).all()
            self.assertEqual(len(logs), 2)
            self.assertEqual(logs[1].result, "failed")
            self.assertFalse(logs[1].detail_json["success"])
            credential = db.scalar(
                select(NodeCredential).where(NodeCredential.node_id == node_id)
            )
            credential.is_active = False
            db.commit()
        self.assertEqual(
            self.client.post(f"/nodes/{node_id}/test-connection").status_code, 409
        )
        self.assertEqual(
            self.client.post("/nodes/999/test-connection").status_code, 404
        )

    def test_connection_preflight_verifies_without_persisting_node(self):
        payload = {
            "ip": "192.0.2.8",
            "ssh_user": "cloud",
            "ssh_port": 22,
            "host_key_algorithm": "ssh-ed25519",
            "host_key_public": "dGVzdC1ob3N0LWtleQ==",
            "credential": {"auth_type": "password", "secret": "preflight-secret"},
        }
        calls = []

        class FakeSession:
            def __init__(self, node, credential, timeout, max_bytes, allow_unpinned=False):
                from app.collector.ssh import _decrypt

                secret, passphrase = _decrypt(credential, node)
                calls.append((node.id, node.ip, node.ssh_user, secret, passphrase, timeout, node.host_key_algorithm, allow_unpinned))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class FailingSession(FakeSession):
            def __enter__(self):
                raise SSHError("主机公钥不匹配")

        with patch("app.collector.ssh.SSHSession", FakeSession):
            result = self.client.post(
                "/nodes/test-connection",
                json=payload,
                headers={"x-request-id": "preflight-1"},
            )
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertTrue(body["success"])
        self.assertIsNone(body["host_key_algorithm"])
        self.assertEqual(calls[0][:3], (0, "192.0.2.8", "cloud"))
        self.assertEqual(calls[0][3], "preflight-secret")
        self.assertEqual(calls[0][6], "ssh-ed25519")
        self.assertTrue(calls[0][7])
        with patch("app.collector.ssh.SSHSession", FailingSession):
            failed = self.client.post("/nodes/test-connection", json=payload)
        self.assertEqual(failed.status_code, 200, failed.text)
        self.assertFalse(failed.json()["success"])
        self.assertEqual(failed.json()["message"], "主机公钥不匹配")
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(Node)), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(NodeCredential)), 0)
            logs = db.scalars(
                select(AuditLog)
                .where(AuditLog.action == "node.connection.test.preflight")
                .order_by(AuditLog.id)
            ).all()
            self.assertEqual(len(logs), 2)
            self.assertIsNone(logs[0].resource_id)
            self.assertEqual(logs[0].request_id, "preflight-1")
            self.assertEqual(logs[0].result, "success")
            self.assertEqual(logs[1].result, "failed")
            self.assertNotIn("preflight-secret", str([log.detail_json for log in logs]))
        invalid = dict(payload)
        invalid.pop("host_key_public")
        self.assertEqual(
            self.client.post("/nodes/test-connection", json=invalid).status_code, 422
        )
        with patch.dict(os.environ, {"SMARTOPS_CREDENTIAL_KEY": ""}):
            self.assertEqual(
                self.client.post("/nodes/test-connection", json=payload).status_code, 503
            )
        self.application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "viewer",
        }
        self.assertEqual(
            self.client.post("/nodes/test-connection", json=payload).status_code, 403
        )

    def test_connection_preflight_discovers_host_key_when_omitted(self):
        payload = {
            "ip": "192.0.2.9",
            "ssh_user": "root",
            "ssh_port": 22,
            "credential": {"auth_type": "password", "secret": "discover-secret"},
        }
        calls = []
        discovered = {
            "algorithm": "ssh-ed25519",
            "public": "ZGlzY292ZXJlZC1rZXk=",
            "fingerprint": "SHA256:discovered",
        }

        class FakeSession:
            def __init__(self, node, credential, timeout, max_bytes, allow_unpinned=False):
                calls.append((allow_unpinned, node.host_key_algorithm, node.host_key_public))
                self.discovered_host_key = discovered if allow_unpinned else None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch("app.collector.ssh.SSHSession", FakeSession):
            result = self.client.post("/nodes/test-connection", json=payload)
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertTrue(body["success"])
        self.assertEqual(calls, [(True, None, None)])
        self.assertEqual(body["host_key_algorithm"], discovered["algorithm"])
        self.assertEqual(body["host_key_public"], discovered["public"])
        self.assertEqual(body["host_key_fingerprint"], discovered["fingerprint"])
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(Node)), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(NodeCredential)), 0)
        partial = dict(payload)
        partial["host_key_algorithm"] = "ssh-ed25519"
        self.assertEqual(
            self.client.post("/nodes/test-connection", json=partial).status_code, 422
        )

    def test_node_actions_require_operator_and_version_prefix(self):
        cid = self.cluster()
        node_id = self.node(cid).json()["id"]
        self.application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "viewer",
        }
        self.assertEqual(
            self.client.patch(f"/nodes/{node_id}", json={"hostname": "x"}).status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/nodes/{node_id}").status_code, 403)
        self.assertEqual(
            self.client.put(
                f"/nodes/{node_id}/credential",
                json={"auth_type": "password", "secret": "x"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/nodes/{node_id}/test-connection").status_code, 403
        )
        self.assertEqual(self.client.get(f"/nodes/{node_id}").status_code, 200)
        self.application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "admin",
        }
        response = self.client.patch(
            f"/api/v1/nodes/{node_id}", json={"hostname": "versioned"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["hostname"], "versioned")
        response = self.client.put(
            f"/api/v1/nodes/{node_id}/credential",
            json={"auth_type": "password", "secret": "v1-secret"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        with patch("app.collector.ssh.SSHSession", FakeConnectionSession):
            response = self.client.post(f"/api/v1/nodes/{node_id}/test-connection")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["success"])
        self.assertEqual(
            self.client.delete(f"/api/v1/nodes/{node_id}").status_code, 204
        )
        del self.application.dependency_overrides[get_current_user]
        self.assertEqual(self.client.get("/nodes").status_code, 401)
        self.assertEqual(
            self.client.patch(f"/nodes/{node_id}", json={"hostname": "x"}).status_code,
            401,
        )

    def test_write_audit_failure_rolls_back_node_changes(self):
        cid = self.cluster()
        node_id = self.node(cid).json()["id"]
        with (
            patch(
                "app.services.assets.system_crud.insert_audit_log",
                side_effect=RuntimeError("audit failure"),
            ),
            self.assertRaises(RuntimeError),
        ):
            self.client.patch(f"/nodes/{node_id}", json={"hostname": "rolled-back"})
        with self.sessions() as db:
            node = db.get(Node, node_id)
            self.assertEqual(node.hostname, "server-1")
            self.assertEqual(db.scalar(select(func.count(AuditLog.id))), 0)
        with (
            patch(
                "app.services.assets.system_crud.insert_audit_log",
                side_effect=RuntimeError("audit failure"),
            ),
            self.assertRaises(RuntimeError),
        ):
            self.client.delete(f"/nodes/{node_id}")
        with self.sessions() as db:
            node = db.get(Node, node_id)
            self.assertEqual(node.deleted_flag, 0)
            self.assertIsNone(node.deleted_at)


class FakeConnectionSession:
    def __init__(self, node, credential, timeout, max_bytes):
        self.node = node

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


if __name__ == "__main__":
    unittest.main()
