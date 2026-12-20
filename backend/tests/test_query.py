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
from app.models.metrics import (
    CpuMetric,
    DiskIoMetric,
    FsMetric,
    KernelEvent,
    MemMetric,
    NicMetric,
    RaidController,
    RaidPd,
    RaidVd,
    ServiceStatus,
)
from app.models.risk import AlertRecord, DingtalkRobot, RiskEvent, RiskRule


class QueryAPITests(unittest.TestCase):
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
        self.risk_seq = 0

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

    def node(self, cluster_id, ip="192.0.2.1", hostname="server-1"):
        response = self.client.post(
            "/nodes",
            json={
                "cluster_id": cluster_id,
                "hostname": hostname,
                "ip": ip,
                "ssh_user": "root",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def add(self, *objects):
        with self.sessions() as db:
            db.add_all(objects)
            db.commit()
            return [obj.id for obj in objects]

    def collect_run(
        self, node_id, started_at, status="success", trigger_type="schedule"
    ):
        run = CollectRun(
            run_uuid=f"run-{node_id}-{started_at.timestamp()}-{status}",
            node_id=node_id,
            trigger_type=trigger_type,
            started_at=started_at,
            finished_at=started_at + timedelta(seconds=5),
            duration_ms=5000,
            status=status,
            items_total=3,
            items_success=2 if status == "partial" else 3,
            items_failed=1 if status == "partial" else 0,
            ssh_user="root",
            collector_version="1.0.0",
            command_registry_version="1.0.0",
        )
        with self.sessions() as db:
            db.add(run)
            db.commit()
            return run.id

    def rule(self):
        rule = RiskRule(
            rule_code="cpu.high",
            name="CPU 使用率过高",
            metric_code="cpu_used_pct",
            operator="gt",
            threshold_value=90,
            severity="P1",
        )
        with self.sessions() as db:
            db.add(rule)
            db.commit()
            return rule.id

    def risk_event(self, cluster_id, node_id, rule_id, severity, status, moment):
        self.risk_seq += 1
        event = RiskEvent(
            event_no=f"RE-{self.risk_seq}",
            dedup_key=f"dedup-{self.risk_seq}",
            cluster_id=cluster_id,
            node_id=node_id,
            rule_id=rule_id,
            rule_version=1,
            rule_snapshot={},
            metric_code="cpu_used_pct",
            dimension="",
            severity=severity,
            status=status,
            first_triggered_at=moment,
            last_triggered_at=moment,
            evidence_json={"sample": "1"},
        )
        with self.sessions() as db:
            db.add(event)
            db.commit()
            return event.id

    def test_dashboard_summary_empty_and_unknown_node(self):
        response = self.client.get("/dashboard/summary")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["clusters_total"], 0)
        self.assertEqual(body["nodes_total"], 0)
        self.assertEqual(body["active_risk_events"], 0)
        self.assertEqual(body["alerts_pending"], 0)
        self.assertEqual(body["collect_runs_last_24h"], 0)
        self.assertIsNone(body["last_collect_at"])
        self.assertEqual(
            body["risks_by_severity"], {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
        )
        self.assertEqual(self.client.get("/api/v1/dashboard/summary").status_code, 200)
        missing = self.client.get("/nodes/9999/overview")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"], "节点不存在")

    def test_dashboard_summary_aggregates_assets_risks_and_runs(self):
        cluster_id = self.cluster()
        online_node = self.node(cluster_id, ip="192.0.2.10", hostname="node-online")
        offline_node = self.node(cluster_id, ip="192.0.2.11", hostname="node-offline")
        now = utc_now()
        with self.sessions() as db:
            online = db.get(Node, online_node)
            online.status = "online"
            online.cpu_cores = 16
            online.mem_total_kb = 33554432
            online.last_collect_at = now
            offline = db.get(Node, offline_node)
            offline.status = "offline"
            offline.cpu_cores = 8
            offline.mem_total_kb = 16777216
            db.commit()
        rule_id = self.rule()
        self.risk_event(cluster_id, online_node, rule_id, "P1", "open", now)
        self.risk_event(
            cluster_id, offline_node, rule_id, "P0", "acked", now - timedelta(hours=1)
        )
        self.risk_event(
            cluster_id, online_node, rule_id, "P2", "closed", now - timedelta(hours=2)
        )
        self.collect_run(online_node, now - timedelta(minutes=10))
        self.collect_run(offline_node, now - timedelta(minutes=20), status="failed")
        self.collect_run(online_node, now - timedelta(hours=25))
        robot = DingtalkRobot(
            name="ops",
            webhook_cipher="cipher",
            webhook_iv="iv",
            encryption_key_id="unit-test",
        )
        with self.sessions() as db:
            db.add(robot)
            db.commit()
        robot_id = robot.id
        event_id = self.risk_event(cluster_id, online_node, rule_id, "P1", "open", now)
        alerts = [
            AlertRecord(
                alert_no="AL-1",
                risk_event_id=event_id,
                cluster_id=cluster_id,
                node_id=online_node,
                robot_id=robot_id,
                severity="P1",
                title="alert-1",
                content="content",
                created_at=now - timedelta(hours=1),
            ),
            AlertRecord(
                alert_no="AL-2",
                risk_event_id=event_id,
                cluster_id=cluster_id,
                node_id=online_node,
                robot_id=robot_id,
                severity="P1",
                title="alert-2",
                content="content",
                ack_status="acked",
                created_at=now - timedelta(hours=2),
            ),
            AlertRecord(
                alert_no="AL-3",
                risk_event_id=event_id,
                cluster_id=cluster_id,
                node_id=online_node,
                robot_id=robot_id,
                severity="P1",
                title="alert-3",
                content="content",
                created_at=now - timedelta(hours=30),
            ),
        ]
        with self.sessions() as db:
            db.add_all(alerts)
            db.commit()
        body = self.client.get("/dashboard/summary").json()
        self.assertEqual(body["clusters_total"], 1)
        self.assertEqual(body["nodes_total"], 2)
        self.assertEqual(body["online_nodes"], 1)
        self.assertEqual(body["offline_nodes"], 1)
        self.assertEqual(body["monitored_nodes"], 2)
        self.assertEqual(body["cpu_cores_total"], 24)
        self.assertEqual(body["mem_total_kb"], 50331648)
        self.assertEqual(body["active_risk_events"], 3)
        self.assertEqual(body["risk_nodes"], 2)
        self.assertEqual(body["risks_by_severity"]["P0"], 1)
        self.assertEqual(body["risks_by_severity"]["P1"], 2)
        self.assertEqual(body["alerts_pending"], 2)
        self.assertEqual(body["alerts_last_24h"], 2)
        self.assertEqual(body["collect_runs_last_24h"], 2)
        self.assertEqual(body["collect_failed_last_24h"], 1)
        self.assertIsNotNone(body["last_collect_at"])

    def test_node_overview_assembles_latest_snapshot(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        run_id = self.collect_run(node_id, now)
        cpu = CpuMetric(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            cpu_cores=8,
            user_pct=12.5,
            load1=1.5,
        )
        memory = MemMetric(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            mem_total_kb=16777216,
            used_pct=45.0,
        )
        fs = FsMetric(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            mount_point="/",
            used_pct=60.0,
        )
        io = DiskIoMetric(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            device="sda",
            read_iops=100,
        )
        nic = NicMetric(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            iface="eth0",
            link_state="up",
        )
        controller = RaidController(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            tool="storcli",
            controller_index=0,
            status="Optimal",
        )
        self.add(cpu, memory, fs, io, nic, controller)
        vd = RaidVd(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            controller_id=controller.id,
            vd_id=0,
            raid_level="RAID1",
            state="Optimal",
        )
        pd = RaidPd(
            node_id=node_id,
            run_id=run_id,
            collected_at=now,
            controller_id=controller.id,
            slot_id=0,
            state="Online",
            predictive_failure=False,
        )
        self.add(vd, pd)
        services = [
            ServiceStatus(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                service_name="nginx.service",
                active_state="active",
                is_critical=True,
            ),
            ServiceStatus(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                service_name="mysql.service",
                active_state="failed",
                is_critical=True,
            ),
            ServiceStatus(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                service_name="cron.service",
                active_state="inactive",
                is_critical=False,
            ),
        ]
        events = [
            KernelEvent(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                raw_line="mce: corrected error",
                fingerprint="fp-1",
                category="MCE",
                severity="P1",
            )
        ]
        self.add(*services, *events)
        rule_id = self.rule()
        self.risk_event(cluster_id, node_id, rule_id, "P2", "open", now)
        body = self.client.get(f"/nodes/{node_id}/overview").json()
        self.assertEqual(body["cluster_code"], "cluster-1")
        self.assertEqual(body["latest_metrics"]["cpu"]["cpu_cores"], 8)
        self.assertEqual(body["latest_metrics"]["memory"]["used_pct"], "45.00")
        self.assertEqual(len(body["latest_metrics"]["filesystems"]), 1)
        self.assertEqual(len(body["latest_metrics"]["disk_io"]), 1)
        self.assertEqual(len(body["latest_metrics"]["network"]), 1)
        self.assertEqual(body["raid"]["health"], "healthy")
        self.assertEqual(body["raid"]["vd_total"], 1)
        self.assertEqual(body["raid"]["pd_total"], 1)
        self.assertEqual(body["services"]["total"], 3)
        self.assertEqual(body["services"]["running"], 1)
        self.assertEqual(body["services"]["failed"], 1)
        self.assertEqual(body["services"]["critical_not_running"], 1)
        self.assertEqual(body["kernel_events"]["total"], 1)
        self.assertEqual(body["kernel_events"]["by_severity"]["P1"], 1)
        self.assertEqual(body["risks"]["active_risk_events"], 1)
        self.assertEqual(body["latest_run"]["id"], run_id)

    def test_node_overview_without_metrics(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        body = self.client.get(f"/nodes/{node_id}/overview").json()
        self.assertIsNone(body["latest_metrics"])
        self.assertIsNone(body["latest_run"])
        self.assertEqual(body["raid"]["health"], "unknown")
        self.assertEqual(body["raid"]["controllers"], [])
        self.assertEqual(body["services"]["total"], 0)
        self.assertEqual(body["kernel_events"]["total"], 0)
        self.assertEqual(body["risks"]["active_risk_events"], 0)

    def test_raid_health_states(self):
        cluster_id = self.cluster()
        now = utc_now()
        cases = []
        for index, (pd_state, predictive, vd_state, expected) in enumerate(
            [
                ("Online", False, "Optimal", "healthy"),
                ("Online", True, "Optimal", "warning"),
                ("Failed", False, "Optimal", "critical"),
                ("Online", False, "Degraded", "critical"),
            ]
        ):
            node_id = self.node(
                cluster_id, ip=f"192.0.2.{20 + index}", hostname=f"raid-{index}"
            )
            run_id = self.collect_run(node_id, now)
            controller = RaidController(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                tool="mvcli",
                controller_index=0,
            )
            self.add(controller)
            vd = RaidVd(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                controller_id=controller.id,
                vd_id=0,
                state=vd_state,
            )
            pd = RaidPd(
                node_id=node_id,
                run_id=run_id,
                collected_at=now,
                controller_id=controller.id,
                slot_id=0,
                state=pd_state,
                predictive_failure=predictive,
            )
            self.add(vd, pd)
            cases.append((node_id, expected))
        for node_id, expected in cases:
            body = self.client.get(f"/nodes/{node_id}/raid").json()
            self.assertEqual(body["health"], expected)
            self.assertEqual(body["node_id"], node_id)
            self.assertEqual(len(body["controllers"]), 1)

    def test_node_metrics_series_filters_and_validation(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        run_id = self.collect_run(node_id, now)
        for offset in range(5):
            moment = now - timedelta(minutes=5 - offset)
            self.add(
                CpuMetric(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=moment,
                    user_pct=10 + offset,
                ),
                MemMetric(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=moment,
                    used_pct=40 + offset,
                ),
                DiskIoMetric(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=moment,
                    device="sda",
                    read_iops=offset,
                ),
                NicMetric(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=moment,
                    iface="eth0",
                    rx_kbps=offset,
                ),
            )
        response = self.client.get(
            f"/nodes/{node_id}/metrics",
            params={
                "start": (now - timedelta(minutes=10)).isoformat(),
                "end": now.isoformat(),
                "limit": 3,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["cpu"]), 3)
        self.assertEqual(len(body["memory"]), 3)
        self.assertEqual(len(body["filesystems"]), 0)
        self.assertEqual(len(body["disk_io"]), 3)
        self.assertEqual(len(body["network"]), 3)
        times = [point["collected_at"] for point in body["cpu"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(body["cpu"][-1]["user_pct"], "14.00")
        self.assertEqual(body["current"]["cpu"]["user_pct"], "14.00")
        self.assertEqual(body["current"]["memory"]["used_pct"], "44.00")
        self.assertEqual(len(body["current"]["disk_io"]), 1)
        self.assertEqual(len(body["current"]["network"]), 1)
        self.assertEqual(body["current"]["filesystems"], [])
        invalid = self.client.get(
            f"/nodes/{node_id}/metrics",
            params={
                "start": now.isoformat(),
                "end": (now - timedelta(minutes=10)).isoformat(),
            },
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["detail"], "起始时间必须早于结束时间")
        self.assertEqual(self.client.get("/nodes/9999/metrics").status_code, 404)

    def test_node_services_pagination(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        run_id = self.collect_run(node_id, now)
        for index in range(5):
            self.add(
                ServiceStatus(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=now,
                    service_name=f"svc-{index}.service",
                    active_state="active" if index % 2 == 0 else "failed",
                    is_critical=index < 2,
                )
            )
        body = self.client.get(
            f"/nodes/{node_id}/services", params={"page": 2, "page_size": 2}
        ).json()
        self.assertEqual(body["total"], 5)
        self.assertEqual(len(body["items"]), 2)
        self.assertEqual(body["page"], 2)
        self.assertEqual(body["summary"]["total"], 5)
        self.assertEqual(body["summary"]["running"], 3)
        self.assertEqual(body["summary"]["failed"], 2)
        self.assertEqual(body["summary"]["critical_not_running"], 1)
        self.assertEqual(body["summary"]["attention"], 2)
        attention = self.client.get(
            f"/nodes/{node_id}/services", params={"view": "attention"}
        ).json()
        self.assertEqual(attention["total"], 2)
        self.assertEqual(body["summary"]["total"], 5)
        critical = self.client.get(
            f"/nodes/{node_id}/services", params={"view": "critical"}
        ).json()
        self.assertEqual(critical["total"], 2)
        searched = self.client.get(
            f"/nodes/{node_id}/services", params={"keyword": "svc-3"}
        ).json()
        self.assertEqual(searched["total"], 1)
        self.assertEqual(searched["items"][0]["service_name"], "svc-3.service")

    def test_node_kernel_events_filters(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        run_id = self.collect_run(node_id, now)
        for index, (category, severity) in enumerate(
            [("MCE", "P1"), ("SCSI", "P2"), ("MCE", "P0")]
        ):
            self.add(
                KernelEvent(
                    node_id=node_id,
                    run_id=run_id,
                    collected_at=now - timedelta(minutes=index),
                    raw_line=f"kernel error {index}",
                    fingerprint=f"fp-{index}",
                    category=category,
                    severity=severity,
                )
            )
        body = self.client.get(
            f"/nodes/{node_id}/kernel-events", params={"severity": "P1"}
        ).json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["summary"]["total"], 1)
        self.assertEqual(body["summary"]["by_category"], {"MCE": 1})
        filtered = self.client.get(
            f"/nodes/{node_id}/kernel-events", params={"category": "MCE"}
        ).json()
        self.assertEqual(filtered["total"], 2)
        self.assertEqual(filtered["summary"]["by_severity"]["P0"], 1)
        paged = self.client.get(
            f"/nodes/{node_id}/kernel-events", params={"page": 1, "page_size": 1}
        ).json()
        self.assertEqual(paged["total"], 3)
        self.assertEqual(len(paged["items"]), 1)
        self.assertEqual(self.client.get("/nodes/9999/kernel-events").status_code, 404)
        windowed = self.client.get(
            f"/nodes/{node_id}/kernel-events", params={"window": "5m"}
        ).json()
        self.assertEqual(windowed["total"], 3)
        self.assertEqual(windowed["window_minutes"], 5)
        older = self.client.get(
            f"/nodes/{node_id}/kernel-events", params={"window": "1h"}
        ).json()
        self.assertEqual(older["retention_minutes"], 10080)

    def test_node_collect_runs_filters(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        self.collect_run(node_id, now - timedelta(minutes=30), status="success")
        self.collect_run(node_id, now - timedelta(minutes=20), status="failed")
        self.collect_run(
            node_id,
            now - timedelta(minutes=10),
            status="success",
            trigger_type="manual",
        )
        body = self.client.get(f"/nodes/{node_id}/collect-runs").json()
        self.assertEqual(body["total"], 3)
        self.assertEqual(body["items"][0]["trigger_type"], "manual")
        failed = self.client.get(
            f"/nodes/{node_id}/collect-runs", params={"status": "failed"}
        ).json()
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["status"], "failed")
        manual = self.client.get(
            f"/nodes/{node_id}/collect-runs", params={"trigger_type": "manual"}
        ).json()
        self.assertEqual(manual["total"], 1)
        paged = self.client.get(
            f"/nodes/{node_id}/collect-runs", params={"page": 2, "page_size": 2}
        ).json()
        self.assertEqual(paged["total"], 3)
        self.assertEqual(len(paged["items"]), 1)
        self.assertEqual(self.client.get("/nodes/9999/collect-runs").status_code, 404)

    def test_node_risk_events_filters_and_rule_code(self):
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()
        rule_id = self.rule()
        self.risk_event(cluster_id, node_id, rule_id, "P1", "open", now)
        self.risk_event(
            cluster_id, node_id, rule_id, "P0", "acked", now - timedelta(hours=1)
        )
        self.risk_event(
            cluster_id, node_id, rule_id, "P2", "closed", now - timedelta(hours=2)
        )
        body = self.client.get(f"/nodes/{node_id}/risk-events").json()
        self.assertEqual(body["total"], 3)
        self.assertEqual(body["items"][0]["rule_code"], "cpu.high")
        self.assertEqual(body["items"][0]["rule_name"], "CPU 使用率过高")
        self.assertEqual(body["items"][0]["metric_label"], "cpu_used_pct")
        opened = self.client.get(
            f"/nodes/{node_id}/risk-events", params={"status": "open"}
        ).json()
        self.assertEqual(opened["total"], 1)
        self.assertEqual(opened["items"][0]["severity"], "P1")
        p0 = self.client.get(
            f"/nodes/{node_id}/risk-events", params={"severity": "P0"}
        ).json()
        self.assertEqual(p0["total"], 1)
        by_rule = self.client.get(
            f"/nodes/{node_id}/risk-events", params={"rule_id": rule_id}
        ).json()
        self.assertEqual(by_rule["total"], 3)
        empty = self.client.get(
            f"/nodes/{node_id}/risk-events", params={"rule_id": 9999}
        ).json()
        self.assertEqual(empty["total"], 0)
        invalid = self.client.get(
            f"/nodes/{node_id}/risk-events", params={"status": "unknown"}
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(self.client.get("/nodes/9999/risk-events").status_code, 404)


if __name__ == "__main__":
    unittest.main()
