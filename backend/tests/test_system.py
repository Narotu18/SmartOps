import base64
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.collector.config import load_settings
from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.risk import AlertSilence, DingtalkRobot
from app.models.system import AuditLog, SysConfig, SysUser
from app.services.notify import load_notify_settings


class SystemAPITests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = build_engine(
            f"sqlite:///{Path(self.directory.name).as_posix()}/test.db"
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.auth_user_id = self.user()
        application = create_app()

        def override_db():
            with self.sessions() as session:
                yield session

        application.dependency_overrides[get_db] = override_db
        application.dependency_overrides[get_current_user] = lambda: {
            "sub": self.auth_user_id,
            "username": "operator-1",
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

    def user(self, username="operator-1"):
        with self.sessions() as db:
            existing = db.scalar(select(SysUser).where(SysUser.username == username))
            if existing is not None:
                return existing.id
            user = SysUser(
                username=username,
                password_hash="test-only-not-login",
                role="operator",
            )
            db.add(user)
            db.commit()
            return user.id

    def cluster(self, code="cluster-1"):
        response = self.client.post(
            "/clusters", json={"cluster_code": code, "name": code}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def node(self, cluster_id, ip="192.0.2.10", hostname="system-node-1"):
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

    def robot(self, **overrides):
        payload = {
            "name": "ops-robot",
            "webhook": "https://oapi.dingtalk.com/robot/send?access_token=plain-token",
            "secret": "SEC-signing-secret",
            "at_mobiles": "13800000000",
            "scope_type": "global",
        }
        payload.update(overrides)
        return self.client.post("/dingtalk/robots", json=payload)

    def silence(self, created_by, **overrides):
        now = utc_now()
        payload = {
            "name": "maintenance-window",
            "scope_type": "global",
            "metric_code": "cpu_user_pct",
            "severity": "P1",
            "start_at": (now - timedelta(hours=1)).isoformat(),
            "end_at": (now + timedelta(hours=1)).isoformat(),
            "reason": "计划维护",
            "created_by": created_by,
        }
        payload.update(overrides)
        return self.client.post("/alert-silences", json=payload)

    def test_robot_create_and_list_masks_secret(self):
        user_id = self.user()
        response = self.robot(operator_id=user_id)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(
            body["webhook_masked"],
            "https://oapi.dingtalk.com/robot/send?access_token=***",
        )
        self.assertTrue(body["secret_configured"])
        self.assertNotIn("plain-token", response.text)
        self.assertNotIn("SEC-signing-secret", response.text)

        with self.sessions() as db:
            robot = db.scalars(select(DingtalkRobot)).one()
            self.assertNotEqual(robot.webhook_cipher, "plain-token")
            self.assertEqual(robot.scope_type, "global")
            self.assertIsNone(robot.scope_id)

        listed = self.client.get("/dingtalk/robots", params={"enabled": True})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 1)
        self.assertEqual(listed.json()["items"][0]["name"], "ops-robot")

        prefixed = self.client.get("/api/v1/dingtalk/robots")
        self.assertEqual(prefixed.status_code, 200, prefixed.text)

    def test_robot_validation(self):
        cluster_id = self.cluster()
        self.assertEqual(
            self.robot(scope_type="global", scope_id=cluster_id).status_code, 422
        )
        self.assertEqual(self.robot(scope_type="cluster").status_code, 422)
        self.assertEqual(
            self.robot(scope_type="cluster", scope_id=cluster_id).status_code, 200
        )
        self.assertEqual(
            self.robot(scope_type="cluster", scope_id=9999).status_code, 422
        )
        self.assertEqual(self.robot(webhook="ftp://example.com/hook").status_code, 422)
        self.assertEqual(self.robot(rate_limit_per_min=0).status_code, 422)

    def test_robot_encryption_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            response = self.robot()
        self.assertEqual(response.status_code, 503, response.text)

    def test_silence_create_and_filters(self):
        user_id = self.user()
        response = self.silence(user_id)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["active"])
        self.assertEqual(body["created_by"], user_id)
        self.assertEqual(body["metric_code"], "cpu_user_pct")

        active = self.client.get("/alert-silences", params={"active": True})
        self.assertEqual(active.status_code, 200, active.text)
        self.assertEqual(active.json()["total"], 1)

        inactive = self.client.get("/alert-silences", params={"active": False})
        self.assertEqual(inactive.json()["total"], 0)

        by_metric = self.client.get(
            "/alert-silences", params={"metric_code": "mem_used_pct"}
        )
        self.assertEqual(by_metric.json()["total"], 0)

        by_severity = self.client.get("/alert-silences", params={"severity": "P1"})
        self.assertEqual(by_severity.json()["total"], 1)

    def test_silence_validation(self):
        user_id = self.user()
        cluster_id = self.cluster()
        node_id = self.node(cluster_id)
        now = utc_now()

        self.assertEqual(
            self.silence(
                user_id,
                start_at=now.isoformat(),
                end_at=(now - timedelta(minutes=5)).isoformat(),
            ).status_code,
            422,
        )
        self.assertEqual(
            self.silence(
                user_id, start_at=now.replace(tzinfo=None).isoformat()
            ).status_code,
            422,
        )
        self.assertEqual(
            self.silence(user_id, metric_code="unknown_metric").status_code, 422
        )
        self.assertEqual(self.silence(9999).status_code, 200)
        self.assertEqual(
            self.silence(user_id, scope_type="node", scope_id=node_id).status_code, 200
        )
        self.assertEqual(
            self.silence(user_id, scope_type="cluster", scope_id=9999).status_code, 422
        )

        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(AlertSilence)).all()), 2)

    def test_config_upsert_and_list(self):
        user_id = self.user()
        response = self.client.post(
            "/system/configs",
            json={
                "config_key": "collect.interval_sec",
                "config_value": "300",
                "value_type": "int",
                "description": "采集周期",
                "operator_id": user_id,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["config_value"], "300")
        self.assertEqual(response.json()["updated_by"], user_id)

        updated = self.client.post(
            "/system/configs",
            json={
                "config_key": "collect.interval_sec",
                "config_value": "600",
                "value_type": "int",
                "operator_id": user_id,
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["config_value"], "600")

        listed = self.client.get("/system/configs", params={"config_key": "collect"})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 1)

        with self.sessions() as db:
            configs = db.scalars(select(SysConfig)).all()
            self.assertEqual(len(configs), 1)
            self.assertEqual(configs[0].config_value, "600")

        self.assertEqual(
            self.client.post(
                "/system/configs",
                json={
                    "config_key": "bad.int",
                    "config_value": "abc",
                    "value_type": "int",
                },
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/system/configs",
                json={
                    "config_key": "bad.json",
                    "config_value": "{not-json}",
                    "value_type": "json",
                },
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/system/configs",
                json={
                    "config_key": "ok.json",
                    "config_value": '{"a": 1}',
                    "value_type": "json",
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/system/configs",
                json={
                    "config_key": "flag.enabled",
                    "config_value": "TRUE",
                    "value_type": "bool",
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/system/configs",
                json={
                    "config_key": "user.bound",
                    "config_value": "1",
                    "value_type": "int",
                    "operator_id": 9999,
                },
            ).status_code,
            200,
        )

    def test_audit_logs_record_mutations(self):
        user_id = self.user()
        self.robot(operator_id=user_id)
        self.silence(user_id)
        self.client.post(
            "/system/configs",
            json={
                "config_key": "notify.timeout_sec",
                "config_value": "5",
                "value_type": "int",
                "operator_id": user_id,
            },
        )

        response = self.client.get("/audit-logs", params={"page": 1, "page_size": 10})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["total"], 3)
        actions = {item["action"] for item in body["items"]}
        self.assertEqual(
            actions,
            {"dingtalk_robot.create", "alert_silence.create", "system_config.upsert"},
        )
        for item in body["items"]:
            self.assertEqual(item["result"], "success")
            self.assertEqual(item["username"], "operator-1")
            self.assertEqual(item["user_id"], user_id)
            self.assertEqual(item["method"], "POST")

        robot_log = self.client.get(
            "/audit-logs", params={"action": "dingtalk_robot.create"}
        ).json()["items"][0]
        self.assertEqual(
            robot_log["detail_json"]["webhook_masked"],
            "https://oapi.dingtalk.com/robot/send?access_token=***",
        )
        self.assertNotIn("plain-token", str(robot_log["detail_json"]))

        config_log = self.client.get(
            "/audit-logs", params={"resource_type": "sys_config"}
        ).json()
        self.assertEqual(config_log["total"], 1)
        self.assertEqual(config_log["items"][0]["resource_id"], "notify.timeout_sec")

        self.assertEqual(
            self.client.get("/audit-logs", params={"result": "failed"}).json()["total"],
            0,
        )

    def test_audit_logs_time_validation(self):
        now = utc_now()
        self.assertEqual(
            self.client.get(
                "/audit-logs",
                params={
                    "start_at": now.isoformat(),
                    "end_at": (now - timedelta(minutes=1)).isoformat(),
                },
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/audit-logs",
                params={"start_at": now.replace(tzinfo=None).isoformat()},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/audit-logs",
                params={
                    "start_at": (now - timedelta(hours=1)).isoformat(),
                    "end_at": now.isoformat(),
                },
            ).status_code,
            200,
        )

    def test_audit_logs_filters(self):
        user_id = self.user()
        self.robot(operator_id=user_id)
        filtered = self.client.get(
            "/audit-logs",
            params={"username": "operator-1", "resource_id": "1"},
        )
        self.assertEqual(filtered.status_code, 200, filtered.text)
        self.assertEqual(filtered.json()["total"], 1)

        missing = self.client.get("/audit-logs", params={"request_id": "not-exists"})
        self.assertEqual(missing.json()["total"], 0)

        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 1)

    def test_sys_config_overrides_runtime_settings(self):
        with self.sessions() as db:
            db.add(
                SysConfig(
                    config_key="collect.interval_sec",
                    config_value="600",
                    value_type="int",
                )
            )
            db.add(
                SysConfig(
                    config_key="collect.scheduler_enabled",
                    config_value="true",
                    value_type="bool",
                )
            )
            db.add(
                SysConfig(
                    config_key="notify.max_retries",
                    config_value="5",
                    value_type="int",
                )
            )
            db.commit()

            settings = load_settings(db)
            self.assertEqual(settings.interval_sec, 600)
            self.assertTrue(settings.scheduler_enabled)
            self.assertEqual(load_notify_settings(db).max_retries, 5)

        with self.sessions() as db:
            db.get(SysConfig, "collect.interval_sec").config_value = "10"
            db.add(
                SysConfig(
                    config_key="collect.timeout_sec",
                    config_value="abc",
                    value_type="int",
                )
            )
            db.get(SysConfig, "notify.max_retries").config_value = "99"
            db.commit()

            settings = load_settings(db)
            self.assertEqual(settings.interval_sec, 300)
            self.assertEqual(settings.timeout_sec, 20)
            self.assertEqual(load_notify_settings(db).max_retries, 3)
