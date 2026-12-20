import base64
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.collector.config import Settings
from app.db.base import Base
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.assets import CollectRun, CollectRunItem
from app.models.metrics import (
    CpuMetric,
    CustomCollectOutput,
    FsMetric,
    KernelEvent,
    MemMetric,
)
from app.models.risk import MetricBaseline, RiskEvent
from app.models.system import SysUser
from app.services import risk


class RiskTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = build_engine(
            f"sqlite:///{Path(directory.name).as_posix()}/test.db"
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.now = datetime(2026, 10, 21, 8, tzinfo=UTC)
        with self.sessions() as db:
            user = SysUser(
                username="risk-auth",
                password_hash="test-only-not-login",
                role="operator",
            )
            db.add(user)
            db.commit()
            self.auth_user_id = user.id
        environment = patch.dict(
            os.environ,
            {
                "SMARTOPS_CREDENTIAL_KEY_ID": "unit-test",
                "SMARTOPS_CREDENTIAL_KEY": base64.b64encode(b"k" * 32).decode(),
                "SMARTOPS_NOTIFY_CONFIG": "",
            },
        )
        environment.start()
        self.addCleanup(environment.stop)
        scheduler = patch(
            "app.tasks.collector.load_settings",
            return_value=Settings(scheduler_enabled=False),
        )
        scheduler.start()
        self.addCleanup(scheduler.stop)
        clock = patch("app.services.risk.utc_now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        application = create_app()

        def override_db():
            with self.sessions() as db:
                yield db

        application.dependency_overrides[get_db] = override_db
        application.dependency_overrides[get_current_user] = lambda: {
            "sub": self.auth_user_id,
            "username": "risk-auth",
            "role": "operator",
        }
        self.client = TestClient(application)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        response = self.client.post(
            "/clusters", json={"cluster_code": "risk-test", "name": "risk-test"}
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.cluster_id = response.json()["id"]
        response = self.client.post(
            "/nodes",
            json={
                "cluster_id": self.cluster_id,
                "hostname": "risk-node",
                "ip": "192.0.2.10",
                "ssh_user": "root",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.node_id = response.json()["id"]

    def rule_payload(self, **extra):
        return {
            "rule_code": "cpu-high",
            "name": "CPU high",
            "metric_code": "cpu_iowait_pct",
            "operator": "gt",
            "threshold_value": 80,
            "severity": "P1",
            **extra,
        }

    def rule(self, **extra):
        response = self.client.post("/risk/rules", json=self.rule_payload(**extra))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def sample(self, value=90, at=None, model=CpuMetric, **extra):
        at = at or self.now
        with self.sessions() as db:
            run = CollectRun(
                run_uuid=str(uuid4()),
                node_id=self.node_id,
                trigger_type="manual",
                started_at=at,
                status="success",
                ssh_user="root",
                collector_version="test",
                command_registry_version="test",
            )
            db.add(run)
            db.flush()
            values = {"iowait_pct": value} if model is CpuMetric else extra
            db.add(
                model(
                    node_id=self.node_id,
                    run_id=run.id,
                    collected_at=at,
                    **values,
                )
            )
            db.commit()
            return run.id

    def evaluate(self, run_id=None, notify_alerts=False):
        with self.sessions() as db:
            return risk.evaluate_node_risks(
                db, self.node_id, run_id, notify_alerts=notify_alerts
            )

    def events(self):
        with self.sessions() as db:
            return list(db.scalars(select(RiskEvent).order_by(RiskEvent.id)))


class RiskRuleTests(RiskTestCase):
    def test_upsert_conflict_version_filters_and_alias(self):
        original = self.rule()
        unchanged = self.rule(id=original["id"])
        self.assertEqual(unchanged["version"], 1)
        updated = self.rule(id=original["id"], threshold_value=85)
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["created_at"], original["created_at"])
        self.assertEqual(
            self.client.post("/risk/rules", json=self.rule_payload()).status_code,
            409,
        )
        self.rule(rule_code="disabled", enabled=False, severity="P3")
        for prefix in ("", "/api/v1"):
            result = self.client.get(
                f"{prefix}/risk/rules",
                params={
                    "enabled": True,
                    "metric_code": "cpu_iowait_pct",
                    "severity": "P1",
                    "scope_type": "global",
                    "page_size": 1,
                },
            )
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["total"], 1)
            self.assertEqual(result.json()["items"][0]["version"], 2)
        self.assertEqual(
            self.client.post("/risk/rules", json=self.rule_payload(id=999)).status_code,
            404,
        )
        for query in ("page=0", "page_size=101", "severity=P9", "scope_type=bad"):
            self.assertEqual(self.client.get(f"/risk/rules?{query}").status_code, 422)

    def test_rule_validation_errors_and_warnings(self):
        base = {
            "metric_code": "cpu_iowait_pct",
            "operator": "gt",
            "threshold_value": 80,
        }
        invalid = (
            {"metric_code": "unknown"},
            {"operator": "contains"},
            {"threshold_value": None},
            {"dimension_pattern": "["},
            {"operator": "in", "parameters_json": {"values": []}},
            {"operator": "zscore_gt"},
            {"operator": "rate_gt", "compare_window_sec": 1},
            {"scope_type": "node"},
            {"scope_id": self.node_id},
            {"metric_code": "nic_link_state", "operator": "eq", "parameters_json": {}},
        )
        for extra in invalid:
            with self.subTest(extra=extra):
                response = self.client.post(
                    "/risk/rules/validate", json={**base, **extra}
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertFalse(response.json()["valid"])
                self.assertTrue(response.json()["errors"])
        response = self.client.post(
            "/api/v1/risk/rules/validate",
            json={
                **base,
                "threshold_unit": "ms",
                "dimension_pattern": "cpu",
                "duration_sec": 400,
            },
        )
        self.assertTrue(response.json()["valid"])
        self.assertEqual(len(response.json()["warnings"]), 3)
        self.assertEqual(response.json()["metric"]["kind"], "numeric")
        for extra in ({"duration_sec": -1}, {"severity": "P9"}, {"unknown": True}):
            self.assertEqual(
                self.client.post(
                    "/risk/rules", json=self.rule_payload(**extra)
                ).status_code,
                422,
            )

    def test_numeric_and_state_operator_boundaries(self):
        for operator, expected in (
            ("gt", False),
            ("gte", True),
            ("lt", False),
            ("lte", True),
            ("eq", True),
            ("ne", False),
        ):
            with self.subTest(operator=operator):
                self.assertEqual(
                    risk._numeric_condition(Decimal(80), operator, Decimal(80), {}),
                    expected,
                )
                self.assertFalse(
                    risk._numeric_condition(None, operator, Decimal(80), {})
                )
        for operator, parameters, expected in (
            ("eq", {"expected": " DOWN "}, True),
            ("ne", {"expected": "up"}, True),
            ("in", {"values": ["DOWN", "failed"]}, True),
            ("not_in", {"values": ["up"]}, True),
            ("contains", {"substring": "OW"}, True),
            ("predict_full", {}, False),
        ):
            with self.subTest(operator=operator):
                self.assertEqual(
                    risk._state_condition(" down ", operator, parameters), expected
                )
        self.assertTrue(risk._state_condition("true", "predict_full", {}))
        self.assertIsNone(risk._deviation(Decimal(1), Decimal(0)))

    def _event_run(self, command_key: str, items: list[dict], started_at=None):
        at = started_at or self.now
        with self.sessions() as db:
            run = CollectRun(
                run_uuid=str(uuid4()),
                node_id=self.node_id,
                trigger_type="manual",
                started_at=at,
                status="success",
                ssh_user="root",
                collector_version="test",
                command_registry_version="test",
            )
            db.add(run)
            db.flush()
            db.add(
                CollectRunItem(
                    run_id=run.id,
                    command_key=command_key,
                    category="kernel",
                    command_text="test command",
                    parse_status="success",
                    duration_ms=10,
                )
            )
            for model, values in items:
                row_values = {"collected_at": at, **values}
                db.add(model(node_id=self.node_id, run_id=run.id, **row_values))
            db.commit()
            return run.id

    def test_multi_level_threshold_severity_and_recovery(self):
        response = self.client.post(
            "/risk/rules",
            json={
                "rule_code": "mem-levels",
                "name": "内存分级",
                "metric_code": "mem_used_pct",
                "operator": "gte",
                "threshold_value": None,
                "threshold_unit": "%",
                "severity": "P3",
                "compare_window_sec": 300,
                "parameters_json": {
                    "levels": [
                        {"operator": "gte", "threshold": 50, "severity": "P3"},
                        {"operator": "gte", "threshold": 60, "severity": "P2"},
                        {"operator": "gte", "threshold": 90, "severity": "P1"},
                    ]
                },
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        run1 = self.sample(model=MemMetric, used_pct=Decimal("95"))
        self.evaluate(run1)
        events = self.events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].severity, "P1")
        run2 = self.sample(model=MemMetric, used_pct=Decimal("65"))
        self.evaluate(run2)
        active = [event for event in self.events() if event.status == "open"]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].severity, "P2")
        run3 = self.sample(model=MemMetric, used_pct=Decimal("30"))
        self.evaluate(run3)
        self.assertEqual(
            [event.status for event in self.events()], ["closed"]
        )

    def test_error_event_only_new_time_window_and_keywords(self):
        response = self.client.post(
            "/risk/rules",
            json={
                "rule_code": "new-errors",
                "name": "新增错误日志",
                "metric_code": "new_error_event_count",
                "operator": "gt",
                "threshold_value": 0,
                "severity": "P2",
                "compare_window_sec": 86400,
                "parameters_json": {
                    "only_new": True,
                    "min_severity": "P2",
                    "keywords": "ECC,EXT4",
                    "exclude_keywords": "drop_caches,purgePageCache",
                },
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        old_time = self.now - timedelta(days=3)
        line_a = "Dec 18 10:20:30 host kernel: EXT4-fs error (device sda1): I/O error"
        card_a = {
            "fingerprint": "fp-a",
            "raw_line": line_a,
            "occurrence_count": 1,
            "category": "EXT4",
            "severity": "P1",
            "normalized_code": "EXT4_EVENT",
            "event_time": self.now - timedelta(minutes=5),
            "collected_at": self.now,
        }
        self._event_run("journal_err", [(KernelEvent, card_a)])
        self.evaluate()
        self.assertEqual(self.events(), [])
        card_b = {
            **card_a,
            "fingerprint": "fp-b",
            "raw_line": "ECC error on DIMM0",
            "category": "EDAC",
            "severity": "P1",
        }
        old_card = {
            **card_a,
            "fingerprint": "fp-old",
            "event_time": old_time,
            "collected_at": old_time,
        }
        noise_card = {
            **card_b,
            "fingerprint": "fp-noise",
            "raw_line": "ECC noise purgePageCache. (3770634): drop_caches: 1",
        }
        run2 = self._event_run(
            "journal_err",
            [
                (KernelEvent, card_a),
                (KernelEvent, card_b),
                (KernelEvent, old_card),
                (KernelEvent, noise_card),
            ],
            started_at=self.now + timedelta(seconds=30),
        )
        self.evaluate(run2)
        events = self.events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].severity, "P2")
        self.assertEqual(events[0].dimension, "EDAC")
        self.assertEqual(events[0].current_value, 1)
        self.assertEqual(
            events[0].evidence_json["matched_events"][0]["raw_line"],
            "ECC error on DIMM0",
        )

    def test_hardware_health_smart_and_edac_rules(self):
        for payload in (
            {
                "rule_code": "smart-fail",
                "name": "磁盘健康异常",
                "metric_code": "smart_health_issue_count",
                "operator": "gt",
                "threshold_value": 0,
                "severity": "P0",
            },
            {
                "rule_code": "edac-ue",
                "name": "内存不可纠正错误",
                "metric_code": "memory_edac_ue_count",
                "operator": "gt",
                "threshold_value": 0,
                "severity": "P0",
            },
        ):
            response = self.client.post("/risk/rules", json=payload)
            self.assertEqual(response.status_code, 200, response.text)
        self._event_run(
            "smart_health",
            [
                (
                    CustomCollectOutput,
                    {
                        "item_key": "smart_health",
                        "item_label": "磁盘健康",
                        "command_text": "smartctl",
                        "parser_key": "raw",
                        "raw_text": "== /dev/sda ==\nSMART overall-health self-assessment test result: FAILED!\n",
                    },
                )
            ],
        )
        self._event_run(
            "memory_edac",
            [
                (
                    CustomCollectOutput,
                    {
                        "item_key": "memory_edac",
                        "item_label": "内存健康",
                        "command_text": "edac",
                        "parser_key": "raw",
                        "raw_text": "/sys/devices/system/edac/mc/mc0/ce_count 2\n/sys/devices/system/edac/mc/mc0/ue_count 1\n",
                    },
                )
            ],
        )
        self.evaluate()
        events = self.events()
        self.assertEqual(len(events), 2)
        by_metric = {event.metric_code: event for event in events}
        self.assertEqual(by_metric["smart_health_issue_count"].dimension, "/dev/sda")
        self.assertEqual(by_metric["memory_edac_ue_count"].dimension, "mc0")
        self.assertEqual(by_metric["memory_edac_ue_count"].current_value, 1)

    def test_scope_and_disabled_rules(self):
        self.rule()
        self.rule(rule_code="cluster", scope_type="cluster", scope_id=self.cluster_id)
        self.rule(rule_code="node", scope_type="node", scope_id=self.node_id)
        self.rule(rule_code="other", scope_type="node", scope_id=999)
        self.rule(rule_code="disabled", enabled=False)
        self.sample()
        result = self.evaluate()
        self.assertEqual((result.evaluated_rules, result.created_events), (3, 3))
        with self.sessions() as db:
            with self.assertRaises(risk.RiskError) as error:
                risk.evaluate_node_risks(db, 999)
            self.assertEqual(error.exception.status_code, 404)


class RiskLifecycleTests(RiskTestCase):
    def test_trigger_dedup_recovery_recurrence_and_snapshot(self):
        rule = self.rule()
        run_id = self.sample()
        first = self.evaluate(run_id)
        self.assertEqual((first.triggered_rules, first.created_events), (1, 1))
        event = self.events()[0]
        self.assertEqual(event.run_id, run_id)
        self.assertEqual(event.current_value, Decimal(90))
        self.assertEqual(event.rule_snapshot["threshold_value"], 80)
        self.assertEqual(event.evidence_json["run_id"], run_id)
        self.assertEqual(len(event.dedup_key), 64)
        self.rule(id=rule["id"], threshold_value=85)
        self.now += timedelta(seconds=10)
        second = self.evaluate(self.sample(95))
        self.assertEqual((second.created_events, second.updated_events), (0, 1))
        active = self.events()[0]
        self.assertEqual(active.trigger_count, 2)
        self.assertEqual(active.rule_version, 1)
        self.assertEqual(active.rule_snapshot, event.rule_snapshot)
        self.assertEqual(active.evidence_json["rule_snapshot_version"], 2)
        self.now += timedelta(seconds=10)
        recovered = self.evaluate(self.sample(20))
        self.assertEqual(recovered.recovered_events, 1)
        self.assertEqual(self.events()[0].status, "closed")
        self.assertEqual(self.events()[0].closed_at, self.now)
        self.now += timedelta(seconds=10)
        self.assertEqual(self.evaluate(self.sample(90)).created_events, 1)
        events = self.events()
        self.assertEqual(len(events), 2)
        self.assertNotEqual(events[0].dedup_key, events[1].dedup_key)
        self.assertNotEqual(events[0].event_no, events[1].event_no)
        self.assertEqual(events[1].rule_version, 2)

    def test_no_samples_do_not_close_active_event(self):
        self.rule()
        self.sample()
        self.evaluate()
        self.now += timedelta(days=2)
        result = self.evaluate()
        self.assertEqual((result.evaluated_rules, result.recovered_events), (0, 0))
        self.assertEqual(self.events()[0].status, "open")

    def test_dimensions_and_boolean_state(self):
        self.rule(
            metric_code="fs_readonly",
            operator="eq",
            threshold_value=None,
            dimension_pattern="^/data",
            parameters_json={"expected": "true"},
        )
        self.sample(model=FsMetric, mount_point="/data", is_readonly=True)
        self.sample(model=FsMetric, mount_point="/", is_readonly=True)
        self.assertEqual(self.evaluate().created_events, 1)
        event = self.events()[0]
        self.assertEqual(event.dimension, "/data")
        self.assertIsNone(event.current_value)
        self.assertEqual(event.evidence_json["current_state"], "true")
        self.now += timedelta(seconds=10)
        self.sample(model=FsMetric, mount_point="/data", is_readonly=False)
        self.assertEqual(self.evaluate().recovered_events, 1)

    def test_rate_history_and_insufficient_samples(self):
        self.rule(operator="rate_gt", threshold_value=1, compare_window_sec=60)
        self.sample(20, at=self.now - timedelta(seconds=20))
        self.assertEqual(self.evaluate().triggered_rules, 0)
        self.sample(80)
        result = self.evaluate()
        self.assertEqual(result.created_events, 1)
        event = self.events()[0]
        self.assertEqual(event.evidence_json["rate_per_sec"], 3)
        self.assertEqual(event.baseline_value, Decimal(20))
        self.assertEqual(event.deviation_ratio, Decimal(300))

    def test_zscore_uses_versioned_baseline(self):
        self.rule(operator="zscore_gt", threshold_value=3, baseline_window_days=7)
        self.sample(90)
        self.assertEqual(self.evaluate().created_events, 0)
        with self.sessions() as db:
            db.add(
                MetricBaseline(
                    node_id=self.node_id,
                    metric_code="cpu_iowait_pct",
                    dimension="",
                    window_days=7,
                    mean=50,
                    stddev=10,
                    sample_count=100,
                    calculated_at=self.now,
                    version=2,
                )
            )
            db.commit()
        self.assertEqual(self.evaluate().created_events, 1)
        event = self.events()[0]
        self.assertEqual(event.baseline_value, Decimal(50))
        self.assertEqual(event.evidence_json["zscore"], 4)
        self.assertEqual(event.evidence_json["baseline_version"], 2)

    def test_duration_accepts_samples_spanning_cutoff(self):
        self.rule(duration_sec=60)
        self.sample(90, at=self.now - timedelta(seconds=61))
        self.sample(95, at=self.now - timedelta(seconds=1))
        self.assertEqual(self.evaluate().created_events, 1)

    def test_numeric_membership_compares_decimal_values(self):
        self.rule(operator="in", threshold_value=None, parameters_json={"values": [90]})
        self.sample(90)
        self.assertEqual(self.evaluate().created_events, 1)

    def test_missing_dimension_does_not_imply_recovery(self):
        self.rule(metric_code="fs_used_pct", dimension_pattern="^/data$")
        self.sample(model=FsMetric, mount_point="/data", used_pct=95)
        self.assertEqual(self.evaluate().created_events, 1)
        self.now += timedelta(seconds=10)
        run_id = self.sample(model=FsMetric, mount_point="/", used_pct=20)
        self.assertEqual(self.evaluate(run_id).recovered_events, 0)
        self.assertEqual(self.events()[0].status, "open")


if __name__ == "__main__":
    unittest.main()
