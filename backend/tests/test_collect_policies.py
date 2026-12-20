import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.assets import Cluster, CollectRun, CollectRunItem, Node
from app.models.metrics import IpmiEvent


class CollectPolicyAPITests(unittest.TestCase):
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
        self.client = TestClient(application)
        self.client.__enter__()
        with self.sessions() as db:
            cluster = Cluster(
                cluster_code="c1", name="集群一", env="prod", status=True
            )
            db.add(cluster)
            db.flush()
            self.cluster_id = cluster.id
            node = Node(
                cluster_id=cluster.id,
                hostname="node-1",
                ip="192.0.2.10",
                ssh_user="cloud",
                ssh_port=22,
                monitor_enabled=True,
            )
            db.add(node)
            db.commit()
            self.node_id = node.id

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.engine.dispose()
        self.directory.cleanup()

    def test_catalog_default_template_update_and_preview(self):
        catalog = self.client.get("/collect/catalog")
        self.assertEqual(catalog.status_code, 200, catalog.text)
        items = catalog.json()
        keys = {item["key"] for item in items}
        self.assertIn("lscpu", keys)
        self.assertIn("free -m", keys)
        by_key = {item["key"]: item for item in items}
        self.assertTrue(by_key["lscpu"]["label"])
        self.assertTrue(by_key["lscpu"]["command_text"])

        self.assertEqual(self.client.get("/collect/policies").json(), [])
        created = self.client.post("/collect/policies/default")
        self.assertEqual(created.status_code, 200, created.text)
        policy = created.json()
        self.assertEqual(policy["scope_type"], "global")
        self.assertEqual(policy["name"], "默认采集模板")
        self.assertTrue(policy["items_json"]["lscpu"])
        self.assertEqual(policy["bound_node_count"], 0)
        again = self.client.post("/collect/policies/default")
        self.assertEqual(again.json()["id"], policy["id"])

        preview = self.client.get(f"/nodes/{self.node_id}/collect-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertFalse(body["using_default"])
        self.assertEqual(body["policy_name"], "默认采集模板")
        self.assertTrue(body["items"])
        by_preview_key = {item["key"]: item for item in body["items"]}
        self.assertTrue(by_preview_key["proc_stat"]["enabled"])
        self.assertTrue(by_preview_key["nic_auto"]["enabled"])
        self.assertFalse(by_preview_key["ipmi_sel"]["enabled"])
        self.assertEqual(
            body["enabled_count"],
            sum(1 for item in items if item["default_enabled"]),
        )
        self.assertTrue(
            all(
                item["enabled"]
                == next(i for i in items if i["key"] == item["key"])["default_enabled"]
                for item in body["items"]
            )
        )

        updated_items = {item["key"]: item["key"] != "lscpu" for item in items}
        update = self.client.put(
            f"/collect/policies/{policy['id']}",
            json={
                "name": "默认采集模板",
                "scope_type": "global",
                "scope_id": None,
                "interval_sec": 120,
                "raid_interval_sec": 900,
                "kernel_interval_sec": 600,
                "timeout_sec": 15,
                "retry_times": 2,
                "items_json": updated_items,
                "enabled": True,
            },
        )
        self.assertEqual(update.status_code, 200, update.text)
        updated = update.json()
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["interval_sec"], 120)
        self.assertFalse(updated["items_json"]["lscpu"])

        preview = self.client.get(f"/nodes/{self.node_id}/collect-preview").json()
        self.assertEqual(preview["policy_version"], 2)
        self.assertEqual(preview["timeout_sec"], 15)
        self.assertEqual(preview["retry_times"], 2)
        lscpu_item = next(item for item in preview["items"] if item["key"] == "lscpu")
        self.assertFalse(lscpu_item["enabled"])
        self.assertEqual(preview["enabled_count"], len(items) - 1)

        duplicate = self.client.post(
            "/collect/policies",
            json={
                "name": "另一个全局模板",
                "scope_type": "global",
                "scope_id": None,
                "items_json": {},
            },
        )
        self.assertEqual(duplicate.status_code, 409)

        cluster_policy = self.client.post(
            "/collect/policies",
            json={
                "name": "生产集群模板",
                "scope_type": "cluster",
                "scope_id": self.cluster_id,
                "interval_sec": 60,
                "items_json": {"free -m": True, "df -h": True},
            },
        )
        self.assertEqual(cluster_policy.status_code, 201, cluster_policy.text)
        self.assertEqual(cluster_policy.json()["scope_label"], "集群：集群一")
        preview = self.client.get(f"/nodes/{self.node_id}/collect-preview").json()
        self.assertEqual(preview["policy_name"], "生产集群模板")
        self.assertEqual(preview["enabled_count"], 2)

        invalid = self.client.post(
            "/collect/policies",
            json={
                "name": "非法模板",
                "scope_type": "node",
                "scope_id": self.node_id,
                "items_json": {"rm -rf": True},
            },
        )
        self.assertEqual(invalid.status_code, 422)
        self.application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "viewer",
        }
        denied = self.client.post(
            "/collect/policies",
            json={
                "name": "无权限",
                "scope_type": "node",
                "scope_id": self.node_id,
                "items_json": {},
            },
        )
        self.assertEqual(denied.status_code, 403)

    def test_run_items_exposes_executed_commands(self):
        with self.sessions() as db:
            run = CollectRun(
                run_uuid="run-policy-test",
                node_id=self.node_id,
                trigger_type="manual",
                started_at=utc_now(),
                ssh_user="cloud",
                collector_version="1.1.0",
                command_registry_version="1.1.0",
                status="success",
                items_total=1,
                items_success=1,
                policy_snapshot={"items": ["lscpu"]},
            )
            db.add(run)
            db.flush()
            db.add(
                CollectRunItem(
                    run_id=run.id,
                    command_key="lscpu",
                    command_text="lscpu",
                    category="cpu",
                    parse_status="success",
                    exit_code=0,
                    duration_ms=18,
                )
            )
            db.commit()
            run_id = run.id
        result = self.client.get(
            f"/nodes/{self.node_id}/collect-runs/{run_id}/items"
        )
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["policy_snapshot"], {"items": ["lscpu"]})
        self.assertEqual(len(body["items"]), 1)
        item = body["items"][0]
        self.assertEqual(item["command_text"], "lscpu")
        self.assertEqual(item["label"], "CPU 基础信息")
        self.assertEqual(item["parse_status"], "success")
        missing = self.client.get(
            f"/nodes/{self.node_id + 99}/collect-runs/{run_id}/items"
        )
        self.assertEqual(missing.status_code, 404)


    def test_ipmi_events_endpoint_returns_latest_snapshot_summary(self):
        with self.sessions() as db:
            run = CollectRun(
                run_uuid="run-ipmi-test",
                node_id=self.node_id,
                trigger_type="manual",
                started_at=utc_now(),
                ssh_user="cloud",
                collector_version="1.2.0",
                command_registry_version="1.2.0",
                status="success",
                items_total=1,
                items_success=1,
            )
            db.add(run)
            db.flush()
            sample = utc_now()
            for record_id, category, severity, sensor in (
                ("2", "memory", "P2", "Memory #0x12"),
                ("1", "power", "P0", "Power Supply #0x65"),
            ):
                db.add(
                    IpmiEvent(
                        node_id=self.node_id,
                        run_id=run.id,
                        collected_at=sample,
                        record_id=record_id,
                        event_time_text="12/18/2026 10:20:30",
                        event_time=sample - timedelta(days=2),
                        sensor=sensor,
                        event_type="Asserted",
                        direction="Asserted",
                        category=category,
                        severity=severity,
                        raw_line=f"{record_id} | raw",
                        fingerprint=record_id * 10,
                    )
                )
            db.commit()
        result = self.client.get(
            f"/nodes/{self.node_id}/ipmi-events", params={"window": "1mo"}
        )
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["summary"]["total"], 2)
        self.assertEqual(body["summary"]["by_severity"], {"P0": 1, "P2": 1})
        self.assertEqual(body["summary"]["by_category"], {"memory": 1, "power": 1})
        self.assertEqual([item["record_id"] for item in body["items"]], ["1", "2"])
        self.assertEqual(body["items"][0]["severity"], "P0")
        self.assertEqual(body["window_minutes"], 43200)
        self.assertEqual(body["retention_minutes"], 1440)
        recent = self.client.get(
            f"/nodes/{self.node_id}/ipmi-events", params={"window": "5m"}
        ).json()
        self.assertEqual(recent["summary"]["total"], 0)
        empty = self.client.get("/nodes/999/ipmi-events")
        self.assertEqual(empty.status_code, 404)


if __name__ == "__main__":
    unittest.main()
