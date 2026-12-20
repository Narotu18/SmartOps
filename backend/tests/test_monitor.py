import base64
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.assets import CollectRun, Node
from app.models.risk import RiskEvent, RiskRule


class MonitorHealthTests(unittest.TestCase):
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
        self.client = TestClient(application)
        self.client.__enter__()
        self.env = patch.dict(
            os.environ,
            {
                "SMARTOPS_CREDENTIAL_KEY_ID": "unit-test",
                "SMARTOPS_CREDENTIAL_KEY": base64.b64encode(b"k" * 32).decode(),
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.client.__exit__(None, None, None)
        self.engine.dispose()
        self.directory.cleanup()

    def cluster(self, code="cluster-1", env="prod"):
        response = self.client.post(
            "/clusters", json={"cluster_code": code, "name": code, "env": env}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def node(self, cluster_id, ip="192.0.2.1", hostname="server-1", **extra):
        payload = {
            "cluster_id": cluster_id,
            "hostname": hostname,
            "ip": ip,
            "ssh_user": "root",
            **extra,
        }
        response = self.client.post("/nodes", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def set_node(self, node_id, **values):
        with self.sessions() as db:
            node = db.get(Node, node_id)
            for key, value in values.items():
                setattr(node, key, value)
            db.commit()

    def health(self, **params):
        response = self.client.get("/monitor/health", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def add_p0_risk(self, cluster_id, node_id):
        with self.sessions() as db:
            rule = RiskRule(
                rule_code="raid-degraded",
                name="RAID降级",
                metric_code="RaidVd.state",
                operator="eq",
                severity="P0",
            )
            db.add(rule)
            db.flush()
            now = utc_now()
            event = RiskEvent(
                event_no="RE-1",
                dedup_key="dedup-1",
                cluster_id=cluster_id,
                node_id=node_id,
                rule_id=rule.id,
                rule_version=1,
                rule_snapshot={},
                metric_code="RaidVd.state",
                severity="P0",
                status="open",
                first_triggered_at=now,
                last_triggered_at=now,
                evidence_json={},
            )
            db.add(event)
            db.commit()

    def test_fresh_and_never_collected_nodes(self):
        cluster_id = self.cluster()
        fresh = self.node(cluster_id, ip="192.0.2.1", hostname="h1")
        self.node(cluster_id, ip="192.0.2.2", hostname="h2")
        self.set_node(fresh, last_collect_at=utc_now(), last_collect_status="success")

        environment = self.health()["environments"][0]

        self.assertEqual(environment["env"], "prod")
        self.assertEqual(environment["node_total"], 2)
        self.assertEqual(environment["monitored_nodes"], 2)
        self.assertEqual(environment["fresh_nodes"], 1)
        self.assertEqual(environment["never_collected_nodes"], 1)
        self.assertEqual(environment["health"], "critical")
        self.assertEqual(
            environment["attention_nodes"][0]["reason"], "never_collected"
        )

    def test_stale_when_exceeding_three_intervals(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id, collect_interval_sec=300)
        self.set_node(
            node_id,
            last_collect_at=utc_now() - timedelta(seconds=1000),
            last_collect_status="success",
        )

        environment = self.health()["environments"][0]

        self.assertEqual(environment["stale_nodes"], 1)
        self.assertEqual(environment["fresh_nodes"], 0)
        self.assertEqual(environment["attention_nodes"][0]["reason"], "stale")

    def test_collect_failed_takes_precedence_over_stale(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        self.set_node(
            node_id,
            last_collect_at=utc_now(),
            last_collect_status="failed",
        )

        environment = self.health()["environments"][0]

        self.assertEqual(environment["collect_failed_nodes"], 1)
        self.assertEqual(environment["attention_nodes"][0]["reason"], "collect_failed")

    def test_env_filter_returns_only_requested_environment(self):
        prod_cluster = self.cluster("c-prod", "prod")
        staging_cluster = self.cluster("c-staging", "staging")
        self.node(prod_cluster, ip="192.0.2.1")
        self.node(staging_cluster, ip="192.0.2.2")

        data = self.health(env="staging")

        self.assertEqual(len(data["environments"]), 1)
        self.assertEqual(data["environments"][0]["env"], "staging")
        self.assertEqual(data["environments"][0]["node_total"], 1)

    def test_unmonitored_nodes_are_counted_separately(self):
        cluster_id = self.cluster()
        self.node(cluster_id, ip="192.0.2.1")
        self.node(cluster_id, ip="192.0.2.2", monitor_enabled=False)

        environment = self.health()["environments"][0]

        self.assertEqual(environment["node_total"], 2)
        self.assertEqual(environment["monitored_nodes"], 1)
        self.assertEqual(environment["health"], "critical")

    def test_p0_risk_marks_environment_critical(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        self.set_node(node_id, last_collect_at=utc_now(), last_collect_status="success")
        self.add_p0_risk(cluster_id, node_id)

        environment = self.health()["environments"][0]

        self.assertEqual(environment["health"], "critical")
        self.assertEqual(environment["risks_by_severity"]["P0"], 1)
        self.assertEqual(environment["risk_nodes"], 1)
        self.assertEqual(environment["attention_nodes"][0]["reason"], "risk")

    def test_failed_runs_last_24h_are_summed_per_environment(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        self.set_node(node_id, last_collect_at=utc_now(), last_collect_status="success")
        with self.sessions() as db:
            db.add(
                CollectRun(
                    run_uuid="run-1",
                    node_id=node_id,
                    trigger_type="schedule",
                    started_at=utc_now() - timedelta(hours=1),
                    status="failed",
                    ssh_user="root",
                    collector_version="1.1.0",
                    command_registry_version="1.1.0",
                )
            )
            db.commit()

        environment = self.health()["environments"][0]

        self.assertEqual(environment["collect_failed_24h"], 1)
        self.assertEqual(environment["fresh_nodes"], 1)
        self.assertEqual(environment["health"], "healthy")


if __name__ == "__main__":
    unittest.main()
