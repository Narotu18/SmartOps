import base64
import os
import re
import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import bcrypt
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.collector.config import load_settings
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
from app.models.risk import (
    AlertRecord,
    AlertSilence,
    DingtalkRobot,
    RiskEvent,
    RiskRule,
)
from app.models.system import AuditLog, SysConfig, SysUser
from app.services.notify import decrypt_robot
from app.services.risk import evaluate_node_risks


class FrontendWorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = build_engine(
            f"sqlite:///{Path(directory.name).as_posix()}/frontend-workflows.db"
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        environment = patch.dict(
            os.environ,
            {
                "SMARTOPS_AUTH_SECRET": "frontend-workflow-test-secret-32bytes",
                "SMARTOPS_TOKEN_TTL_MINUTES": "480",
                "SMARTOPS_CREDENTIAL_KEY_ID": "frontend-workflow-test",
                "SMARTOPS_CREDENTIAL_KEY": base64.b64encode(b"t" * 32).decode(),
                "SMARTOPS_COLLECTOR_CONFIG": "",
                "SMARTOPS_NOTIFY_CONFIG": "",
            },
        )
        environment.start()
        self.addCleanup(environment.stop)
        scheduler_database = patch("app.tasks.collector.SessionLocal", self.sessions)
        scheduler_database.start()
        self.addCleanup(scheduler_database.stop)
        application = create_app()

        def temporary_db():
            with self.sessions() as db:
                yield db

        application.dependency_overrides[get_db] = temporary_db
        self.application = application
        self.client = TestClient(application)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.user_id, self.headers = self.login_user("workflow-operator", "operator")
        self.cluster_id = self.post(
            "/clusters", {"cluster_code": "frontend-test", "name": "前端串联集群"}, 201
        )["id"]
        self.node_id = self.post(
            "/nodes",
            {
                "cluster_id": self.cluster_id,
                "hostname": "frontend-node",
                "ip": "192.0.2.41",
                "ssh_user": "cloud",
                "cpu_cores": 16,
                "mem_total_kb": 33554432,
            },
            201,
        )["id"]
        self.now = utc_now()

    def login_user(self, username, role):
        with self.sessions() as db:
            user = SysUser(
                username=username,
                password_hash=bcrypt.hashpw(
                    b"Workflow-test-password", bcrypt.gensalt(rounds=4)
                ).decode(),
                role=role,
            )
            db.add(user)
            db.commit()
            user_id = user.id
        response = self.client.post(
            "/api/v1/login",
            json={"username": username, "password": "Workflow-test-password"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["user"]["id"], user_id)
        self.assertEqual(body["user"]["role"], role)
        self.assertEqual(body["token_type"], "bearer")
        self.assertGreater(body["expires_in"], 0)
        return user_id, {"Authorization": f"Bearer {body['access_token']}"}

    def get(self, path, params=None):
        response = self.client.get(
            f"/api/v1{path}", params=params, headers=self.headers
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def post(self, path, payload, status=200):
        response = self.client.post(
            f"/api/v1{path}", json=payload, headers=self.headers
        )
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def page(self, path, params=None, total=1):
        body = self.get(path, {"page": 1, "page_size": 20, **(params or {})})
        self.assertEqual(body["total"], total)
        self.assertEqual(body["page"], 1)
        self.assertEqual(body["page_size"], 20)
        self.assertEqual(len(body["items"]), min(total, 20))
        return body

    def keys(self, body, names):
        self.assertTrue(
            set(names.split()).issubset(body), set(names.split()) - body.keys()
        )

    def rule_payload(self):
        return {
            "rule_code": "frontend.cpu.wait",
            "name": "CPU IO等待",
            "metric_code": "cpu_iowait_pct",
            "dimension_pattern": None,
            "operator": "gt",
            "threshold_value": "80.25",
            "threshold_unit": "%",
            "duration_sec": 0,
            "compare_window_sec": 300,
            "baseline_window_days": None,
            "severity": "P1",
            "scope_type": "node",
            "scope_id": self.node_id,
            "dedup_window_sec": 300,
            "silence_window_sec": 0,
            "enabled": True,
            "description": "前端表单完整字段",
            "parameters_json": None,
        }

    def validate_rule(self, payload):
        keys = [
            "metric_code",
            "dimension_pattern",
            "operator",
            "threshold_value",
            "threshold_unit",
            "duration_sec",
            "compare_window_sec",
            "baseline_window_days",
            "severity",
            "scope_type",
            "scope_id",
            "parameters_json",
        ]
        return self.post("/risk/rules/validate", {key: payload[key] for key in keys})

    def configure_notifications(self):
        webhook = "https://oapi.dingtalk.com/robot/send?access_token=workflow-only"
        robot = self.post(
            "/dingtalk/robots",
            {
                "name": "frontend-robot",
                "webhook": webhook,
                "secret": "workflow-signing-secret",
                "at_mobiles": "13800000000",
                "at_all": False,
                "scope_type": "cluster",
                "scope_id": self.cluster_id,
                "enabled": True,
                "rate_limit_per_min": 15,
                "operator_id": self.user_id,
            },
        )
        self.keys(
            robot,
            "id name webhook_masked secret_configured encryption_key_id at_mobiles "
            "at_all scope_type scope_id enabled rate_limit_per_min last_test_at "
            "last_test_result created_at updated_at",
        )
        self.assertTrue(robot["secret_configured"])
        self.assertIsNone(robot["last_test_at"])
        self.assertIsNone(robot["last_test_result"])
        self.assertNotIn("workflow-only", str(robot))
        self.assertNotIn("workflow-signing-secret", str(robot))
        with self.sessions() as db:
            stored = db.get(DingtalkRobot, robot["id"])
            self.assertNotEqual(stored.webhook_cipher, webhook)
            self.assertEqual(
                decrypt_robot(stored), (webhook, "workflow-signing-secret")
            )
        self.page(
            "/dingtalk/robots",
            {"enabled": True, "scope_type": "cluster", "scope_id": self.cluster_id},
        )
        silence = self.post(
            "/alert-silences",
            {
                "name": "frontend-maintenance",
                "scope_type": "node",
                "scope_id": self.node_id,
                "metric_code": "cpu_iowait_pct",
                "severity": "P1",
                "start_at": (self.now - timedelta(hours=1)).isoformat(),
                "end_at": (self.now + timedelta(hours=1)).isoformat(),
                "reason": "集成测试禁止外部通知",
                "enabled": True,
                "created_by": self.user_id,
            },
        )
        self.assertTrue(silence["active"])
        self.assertEqual(silence["created_by"], self.user_id)
        self.page(
            "/alert-silences",
            {
                "enabled": True,
                "active": True,
                "scope_type": "node",
                "scope_id": self.node_id,
                "metric_code": "cpu_iowait_pct",
                "severity": "P1",
            },
        )
        self.page("/alert-silences", {"active": False}, total=0)
        return robot, silence

    def sample(self, value="92.50", at=None, complete=False):
        at = at or self.now
        with self.sessions() as db:
            run = CollectRun(
                run_uuid=str(uuid4()),
                node_id=self.node_id,
                trigger_type="manual",
                started_at=at,
                finished_at=at,
                duration_ms=20,
                status="success",
                items_total=1,
                items_success=1,
                items_failed=0,
                ssh_user="cloud",
                collector_version="workflow-test",
                command_registry_version="workflow-test",
            )
            db.add(run)
            db.flush()
            common = {"node_id": self.node_id, "run_id": run.id, "collected_at": at}
            db.add(
                CpuMetric(
                    **common,
                    cpu_cores=16,
                    iowait_pct=Decimal(value),
                    user_pct=Decimal("5.25"),
                )
            )
            if complete:
                db.add_all(
                    [
                        MemMetric(
                            **common, mem_total_kb=33554432, used_pct=Decimal("40.50")
                        ),
                        FsMetric(**common, mount_point="/", used_pct=Decimal("60.25")),
                        DiskIoMetric(
                            **common, device="sda", read_iops=Decimal("123.4567")
                        ),
                        NicMetric(
                            **common, iface="eth0", link_state="up", speed_mbps=1000
                        ),
                        ServiceStatus(
                            **common,
                            service_name="sshd.service",
                            active_state="active",
                            is_critical=True,
                        ),
                        KernelEvent(
                            **common,
                            raw_line="test IO error",
                            fingerprint="f" * 64,
                            category="IO_ERROR",
                            severity="P1",
                        ),
                    ]
                )
                controller = RaidController(
                    **common, tool="storcli", controller_index=0, status="Optimal"
                )
                db.add(controller)
                db.flush()
                db.add_all(
                    [
                        RaidVd(
                            **common,
                            controller_id=controller.id,
                            vd_id=0,
                            state="Optimal",
                        ),
                        RaidPd(
                            **common,
                            controller_id=controller.id,
                            slot_id=0,
                            state="Online",
                            predictive_failure=False,
                        ),
                    ]
                )
            node = db.get(Node, self.node_id)
            node.status = "online"
            node.last_collect_at = at
            node.last_collect_status = "success"
            db.commit()
            return run.id

    def prepare_risk(self, complete=False):
        rule = self.post("/risk/rules", self.rule_payload())
        self.configure_notifications()
        run_id = self.sample(complete=complete)
        with self.sessions() as db:
            evaluate_node_risks(db, self.node_id, run_id, notify_alerts=True)
            alert = db.scalar(select(AlertRecord))
            self.assertIsNotNone(alert)
            self.assertEqual(alert.push_status, "suppressed")
            self.assertIsNone(alert.sent_at)
            self.assertIsNone(alert.http_status)
            self.assertEqual(db.scalar(select(func.count(RiskEvent.id))), 1)
            return rule, run_id, alert.id

    def test_dashboard_clusters_nodes_and_all_seven_tabs(self):
        rule, run_id, _ = self.prepare_risk(complete=True)
        summary = self.get("/dashboard/summary")
        self.keys(
            summary,
            "generated_at clusters_total nodes_total online_nodes offline_nodes "
            "unknown_nodes monitored_nodes cpu_cores_total mem_total_kb active_risk_events "
            "risk_nodes risks_by_severity alerts_pending alerts_last_24h "
            "collect_runs_last_24h collect_failed_last_24h last_collect_at",
        )
        self.assertEqual(summary["nodes_total"], 1)
        self.assertEqual(summary["online_nodes"], 1)
        self.assertEqual(summary["active_risk_events"], 1)
        self.assertEqual(summary["risks_by_severity"]["P1"], 1)
        self.assertEqual(summary["alerts_pending"], 1)
        self.assertEqual(summary["collect_runs_last_24h"], 1)
        cluster = self.page("/clusters")["items"][0]
        self.keys(cluster, "id cluster_code name env region owner description status")
        cluster_summary = self.get(f"/clusters/{self.cluster_id}/summary")
        self.keys(
            cluster_summary,
            "total_nodes monitored_nodes online_nodes offline_nodes unknown_nodes risk_nodes active_risk_events risks_by_severity cpu_cores_total mem_total_kb last_collect_at",
        )
        self.assertEqual(cluster_summary["total_nodes"], 1)
        self.assertEqual(cluster_summary["active_risk_events"], 1)
        nodes = self.page(
            "/nodes",
            {
                "cluster_id": self.cluster_id,
                "status": "online",
                "monitor_enabled": True,
            },
        )
        self.assertEqual(nodes["items"][0]["id"], self.node_id)
        self.keys(
            nodes["items"][0],
            "id cluster_id hostname ip ssh_user status monitor_enabled last_collect_at last_collect_status",
        )
        self.page("/nodes", {"status": "offline"}, total=0)
        prefix = f"/nodes/{self.node_id}"
        overview = self.get(f"{prefix}/overview")
        self.keys(
            overview,
            "node_id cluster_id cluster_code cluster_name hostname ip ssh_user status monitor_enabled node_role rack room tags last_collect_at last_collect_status last_collect_error latest_metrics raid services kernel_events risks latest_run",
        )
        self.assertEqual(overview["latest_run"]["id"], run_id)
        self.assertEqual(overview["risks"]["active_risk_events"], 1)
        self.assertEqual(overview["services"]["running"], 1)
        self.assertEqual(overview["kernel_events"]["by_category"]["IO_ERROR"], 1)
        self.assertEqual(
            Decimal(overview["latest_metrics"]["filesystems"][0]["used_pct"]),
            Decimal("60.25"),
        )
        times = {
            "start": (self.now - timedelta(minutes=5)).isoformat(),
            "end": (self.now + timedelta(minutes=5)).isoformat(),
        }
        metrics = self.get(f"{prefix}/metrics", {**times, "limit": 500})
        self.keys(
            metrics,
            "node_id start_time end_time cpu memory filesystems disk_io network current",
        )
        for group in ("cpu", "memory", "filesystems", "disk_io", "network"):
            self.assertEqual(len(metrics[group]), 1)
        self.assertEqual(len(metrics["current"]["filesystems"]), 1)
        self.assertEqual(len(metrics["current"]["disk_io"]), 1)
        self.assertEqual(len(metrics["current"]["network"]), 1)
        self.assertEqual(
            Decimal(metrics["disk_io"][0]["read_iops"]), Decimal("123.4567")
        )
        raid = self.get(f"{prefix}/raid")
        self.keys(
            raid,
            "node_id collected_at controllers vd_total pd_total pd_failed pd_predictive_failure vd_degraded vd_offline health",
        )
        self.assertEqual(
            (raid["vd_total"], raid["pd_total"], raid["pd_failed"]), (1, 1, 0)
        )
        controller = raid["controllers"][0]
        self.assertEqual(len(controller["virtual_disks"]), 1)
        self.assertEqual(len(controller["physical_disks"]), 1)
        services = self.page(f"{prefix}/services")
        self.assertEqual(services["summary"]["critical_total"], 1)
        kernel = self.page(
            f"{prefix}/kernel-events",
            {**times, "severity": "P1", "category": "IO_ERROR"},
        )
        self.assertEqual(kernel["items"][0]["raw_line"], "test IO error")
        runs = self.page(
            f"{prefix}/collect-runs",
            {**times, "status": "success", "trigger_type": "manual"},
        )
        self.assertEqual(runs["items"][0]["id"], run_id)
        risks = self.page(
            f"{prefix}/risk-events",
            {**times, "status": "open", "severity": "P1", "rule_id": rule["id"]},
        )
        self.assertEqual(risks["items"][0]["rule_code"], rule["rule_code"])
        self.assertEqual(risks["items"][0]["evidence_json"]["run_id"], run_id)
        self.assert_component_fields(metrics, raid, services, kernel, runs, risks)

    def assert_component_fields(self, metrics, raid, services, kernel, runs, risks):
        root = (
            Path(__file__).resolve().parents[2]
            / "frontend"
            / "src"
            / "components"
            / "node-tabs"
        )
        cases = {
            "MetricsTab.vue": (
                metrics["cpu"][0],
                metrics["memory"][0],
                metrics["filesystems"][0],
                metrics["disk_io"][0],
                metrics["network"][0],
            ),
            "RaidTab.vue": (
                raid,
                raid["controllers"][0],
                raid["controllers"][0]["virtual_disks"][0],
                raid["controllers"][0]["physical_disks"][0],
            ),
            "ServicesTab.vue": (services["summary"], services["items"][0]),
            "KernelEventsTab.vue": (kernel["items"][0],),
            "CollectRunsTab.vue": (runs["items"][0],),
            "RiskEventsTab.vue": (risks["items"][0],),
        }
        for filename, records in cases.items():
            with self.subTest(component=filename):
                source = (root / filename).read_text(encoding="utf-8")
                fields = set(
                    re.findall(r"(?:\['|column\(')([a-z][a-z0-9_]*)'\s*,", source)
                )
                fields |= set(re.findall(r"\brow\.([a-z][a-z0-9_]*)", source))
                self.assertTrue(fields)
                available = set().union(*(record.keys() for record in records))
                self.assertFalse(fields - available, fields - available)

    def test_alert_filter_detail_ack_retry_and_dashboard_convergence(self):
        rule, _, alert_id = self.prepare_risk()
        params = {
            "cluster_id": self.cluster_id,
            "node_id": self.node_id,
            "severity": "P1",
            "push_status": "suppressed",
            "ack_status": "pending",
            "channel": "dingtalk",
            "start_at": (self.now - timedelta(minutes=5)).isoformat(),
            "end_at": (self.now + timedelta(minutes=5)).isoformat(),
        }
        self.assertEqual(self.page("/alerts", params)["items"][0]["id"], alert_id)
        for key, value in {
            "cluster_id": self.cluster_id + 1,
            "node_id": self.node_id + 1,
            "severity": "P2",
            "push_status": "failed",
            "ack_status": "acked",
            "channel": "wecom",
            "start_at": (self.now + timedelta(minutes=1)).isoformat(),
            "end_at": (self.now - timedelta(minutes=1)).isoformat(),
        }.items():
            with self.subTest(filter=key):
                self.page("/alerts", {**params, key: value}, total=0)
        detail = self.get(f"/alerts/{alert_id}")
        self.keys(
            detail,
            "id alert_no risk_event_id cluster_id node_id channel robot_id severity title content push_status retry_count next_retry_at http_status response_body sent_at ack_status ack_by ack_at ack_note created_at risk_event",
        )
        self.assertEqual(detail["risk_event"]["rule_code"], rule["rule_code"])
        ack = self.post(
            f"/alerts/{alert_id}/ack",
            {"ack_by": self.user_id, "ack_note": "已确认，继续观察"},
        )
        self.assertEqual(ack["ack_by"], self.user_id)
        self.assertEqual(ack["ack_note"], "已确认，继续观察")
        self.assertEqual(ack["risk_event"]["status"], "acked")
        repeated = self.post(
            f"/alerts/{alert_id}/ack", {"ack_by": self.user_id, "ack_note": "重复确认"}
        )
        self.assertEqual(repeated["ack_at"][:23], ack["ack_at"][:23])
        self.assertEqual(repeated["ack_note"], ack["ack_note"])
        self.page("/alerts", params, total=0)
        self.page("/alerts", {**params, "ack_status": "acked"})
        retry = self.post(f"/alerts/{alert_id}/retry", {"operator_id": self.user_id})
        self.keys(
            retry, "alert risk_exists risk_event_status evaluated_rules triggered_rules"
        )
        self.assertTrue(retry["risk_exists"])
        self.assertEqual(retry["risk_event_status"], "acked")
        self.assertEqual((retry["evaluated_rules"], retry["triggered_rules"]), (1, 1))
        self.assertEqual(
            retry["alert"]["risk_event"]["evidence_json"]["retry_by"], self.user_id
        )
        self.sample("10.00", at=utc_now())
        recovered = self.post(
            f"/alerts/{alert_id}/retry", {"operator_id": self.user_id}
        )
        self.assertFalse(recovered["risk_exists"])
        self.assertEqual(recovered["risk_event_status"], "closed")
        self.assertEqual(recovered["triggered_rules"], 0)
        self.assertEqual(self.get("/dashboard/summary")["active_risk_events"], 0)
        self.assertEqual(self.get("/dashboard/summary")["alerts_pending"], 0)
        self.assertEqual(
            self.get(f"/clusters/{self.cluster_id}/summary")["risk_nodes"], 0
        )
        self.page(f"/nodes/{self.node_id}/risk-events", {"status": "closed"})
        with self.sessions() as db:
            event = db.get(RiskEvent, detail["risk_event_id"])
            self.assertEqual(event.status, "closed")
            self.assertIsNotNone(event.closed_at)
            alert = db.get(AlertRecord, alert_id)
            self.assertEqual(alert.ack_by, self.user_id)
            self.assertEqual(alert.push_status, "suppressed")
            self.assertIsNone(alert.sent_at)
            self.assertEqual(db.scalar(select(func.count(AlertRecord.id))), 1)
            self.assertEqual(db.scalar(select(func.count(CollectRun.id))), 2)

    def test_rule_validation_upsert_precision_version_and_filters(self):
        payload = self.rule_payload()
        invalid = {**payload, "metric_code": "not_a_metric"}
        validation = self.validate_rule(invalid)
        self.assertFalse(validation["valid"])
        self.assertTrue(validation["errors"])
        response = self.client.post(
            "/api/v1/risk/rules", json=invalid, headers=self.headers
        )
        self.assertEqual(response.status_code, 422, response.text)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(RiskRule.id))), 0)
        validation = self.validate_rule(payload)
        self.keys(
            validation, "valid errors warnings metric normalized_operator severity"
        )
        self.assertTrue(validation["valid"], validation)
        self.assertEqual(validation["metric"]["code"], payload["metric_code"])
        original = self.post("/risk/rules", payload)
        self.assertEqual(Decimal(original["threshold_value"]), Decimal("80.25"))
        self.assertEqual(original["created_by"], self.user_id)
        unchanged = self.post("/risk/rules", {**payload, "id": original["id"]})
        self.assertEqual(unchanged["version"], original["version"])
        updated_payload = {
            **payload,
            "id": original["id"],
            "threshold_value": "81.1250",
        }
        self.assertTrue(self.validate_rule(updated_payload)["valid"])
        updated = self.post("/risk/rules", updated_payload)
        self.assertEqual(updated["id"], original["id"])
        self.assertEqual(updated["version"], original["version"] + 1)
        self.assertEqual(updated["created_at"], original["created_at"])
        self.assertEqual(Decimal(updated["threshold_value"]), Decimal("81.1250"))
        listed = self.page(
            "/risk/rules",
            {
                "enabled": True,
                "metric_code": payload["metric_code"],
                "scope_type": "node",
                "severity": "P1",
            },
        )
        self.assertEqual(listed["items"][0], updated)
        duplicate = self.client.post(
            "/api/v1/risk/rules", json=payload, headers=self.headers
        )
        self.assertEqual(duplicate.status_code, 409)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(RiskRule.id))), 1)
            self.assertEqual(
                db.get(RiskRule, original["id"]).threshold_value, Decimal("81.1250")
            )

    def test_settings_config_upsert_robot_silence_and_audit(self):
        payload = {
            "config_key": "collect.interval_sec",
            "config_value": "300",
            "value_type": "int",
            "description": "采集周期",
            "operator_id": self.user_id,
        }
        self.post("/system/configs", payload)
        updated = self.post("/system/configs", {**payload, "config_value": "600"})
        self.assertEqual(updated["updated_by"], self.user_id)
        self.assertEqual(
            self.page("/system/configs", {"config_key": "collect.interval_sec"})[
                "items"
            ][0],
            updated,
        )
        self.configure_notifications()
        with self.sessions() as db:
            self.assertEqual(load_settings(db).interval_sec, 600)
            self.assertEqual(db.scalar(select(func.count(SysConfig.config_key))), 1)
            self.assertEqual(db.scalar(select(AlertSilence)).created_by, self.user_id)
            logs = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
            actions = [log.action for log in logs]
            for action in (
                "auth.login",
                "system_config.upsert",
                "dingtalk_robot.create",
                "alert_silence.create",
            ):
                self.assertIn(action, actions)
            for log in logs:
                self.assertEqual(log.user_id, self.user_id)
                self.assertTrue(log.path.startswith("/api/v1/"))
                self.assertEqual(log.result, "success")
                self.assertNotIn("workflow-only", str(log.detail_json))
                self.assertNotIn("workflow-signing-secret", str(log.detail_json))

    def test_real_token_read_write_permissions_and_empty_states(self):
        paths = [
            "/dashboard/summary",
            "/clusters",
            "/nodes",
            "/alerts",
            "/risk/rules",
            "/system/configs",
            "/dingtalk/robots",
            "/alert-silences",
        ]
        paths += [
            f"/nodes/{self.node_id}/{tab}"
            for tab in (
                "overview",
                "metrics",
                "raid",
                "services",
                "kernel-events",
                "collect-runs",
                "risk-events",
            )
        ]
        self.assertEqual(set(self.application.dependency_overrides), {get_db})
        _, viewer = self.login_user("workflow-viewer", "viewer")
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/api/v1{path}").status_code, 401)
                self.assertEqual(
                    self.client.get(f"/api/v1{path}", headers=viewer).status_code, 200
                )
        writes = [
            ("/risk/rules", self.rule_payload()),
            (
                "/system/configs",
                {
                    "config_key": "test.flag",
                    "config_value": "true",
                    "value_type": "bool",
                },
            ),
            (
                "/dingtalk/robots",
                {
                    "name": "denied",
                    "webhook": "https://oapi.dingtalk.com/robot/send?access_token=test",
                },
            ),
            (
                "/alert-silences",
                {
                    "name": "denied",
                    "scope_type": "global",
                    "start_at": self.now.isoformat(),
                    "end_at": (self.now + timedelta(hours=1)).isoformat(),
                    "reason": "test",
                },
            ),
            ("/alerts/999/ack", {"ack_by": self.user_id}),
            ("/alerts/999/retry", {"operator_id": self.user_id}),
        ]
        for path, payload in writes:
            with self.subTest(write=path):
                response = self.client.post(
                    f"/api/v1{path}", json=payload, headers=viewer
                )
                self.assertEqual(response.status_code, 403, response.text)
        validation = self.client.post(
            "/api/v1/risk/rules/validate",
            json={
                "metric_code": "cpu_iowait_pct",
                "operator": "gt",
                "threshold_value": "80",
            },
            headers=viewer,
        )
        self.assertEqual(validation.status_code, 200, validation.text)
        self.assertTrue(validation.json()["valid"], validation.text)
        prefix = f"/nodes/{self.node_id}"
        self.assertIsNone(self.get(f"{prefix}/overview")["latest_metrics"])
        self.assertEqual(self.get(f"{prefix}/raid")["controllers"], [])
        self.assertEqual(self.get(f"{prefix}/metrics")["cpu"], [])
        for path in (
            "/alerts",
            "/risk/rules",
            "/system/configs",
            "/dingtalk/robots",
            "/alert-silences",
            f"{prefix}/services",
            f"{prefix}/kernel-events",
            f"{prefix}/collect-runs",
            f"{prefix}/risk-events",
        ):
            self.page(path, total=0)
        for tab in (
            "overview",
            "metrics",
            "raid",
            "services",
            "kernel-events",
            "collect-runs",
            "risk-events",
        ):
            response = self.client.get(
                f"/api/v1/nodes/99999/{tab}", headers=self.headers
            )
            self.assertEqual(response.status_code, 404, response.text)


if __name__ == "__main__":
    unittest.main()
