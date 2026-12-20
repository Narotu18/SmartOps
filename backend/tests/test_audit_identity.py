import os
import unittest
from datetime import timedelta
from typing import cast
from unittest.mock import patch

import bcrypt
from fastapi import FastAPI
from sqlalchemy import select

from app.api.deps import get_current_user
from app.db.base import utc_now
from app.models.risk import AlertSilence, RiskRule
from app.models.system import AuditLog, SysConfig, SysUser
from tests.test_alerts import AlertTestCase

SECRET = "unit-test-audit-identity-secret-32bytes"


class AuditIdentityTests(AlertTestCase):
    def setUp(self):
        super().setUp()
        application = cast(FastAPI, self.client.app)
        application.dependency_overrides.pop(get_current_user, None)
        self.env = patch.dict(os.environ, {"SMARTOPS_AUTH_SECRET": SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.operator_id, self.operator_headers = self.authenticated(
            "audit-operator", "operator"
        )
        self.admin_id, self.admin_headers = self.authenticated("audit-admin", "admin")

    def create_user(self, username, role="operator", password="S3cret-pass"):
        with self.sessions() as db:
            user = SysUser(
                username=username,
                password_hash=bcrypt.hashpw(
                    password.encode("utf-8"), bcrypt.gensalt(rounds=4)
                ).decode("utf-8"),
                display_name=username,
                role=role,
            )
            db.add(user)
            db.commit()
            return user.id

    def authenticated(self, username, role):
        user_id = self.create_user(username, role)
        response = self.client.post(
            "/login", json={"username": username, "password": "S3cret-pass"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return user_id, {"Authorization": f"Bearer {response.json()['access_token']}"}

    def audit(self, action):
        with self.sessions() as db:
            return list(
                db.scalars(
                    select(AuditLog)
                    .where(AuditLog.action == action)
                    .order_by(AuditLog.id)
                ).all()
            )

    def test_ack_uses_authenticated_user_over_forged_ack_by(self):
        alert = self.create_alert()
        response = self.client.post(
            f"/alerts/{alert.id}/ack",
            json={"ack_by": self.admin_id, "ack_note": "forged"},
            headers=self.operator_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["ack_by"], self.operator_id)
        self.assertEqual(response.json()["risk_event"]["status"], "acked")

    def test_ack_ignores_nonexistent_ack_by_and_allows_omission(self):
        alert = self.create_alert()
        forged = self.client.post(
            f"/alerts/{alert.id}/ack",
            json={"ack_by": 9999, "ack_note": "unknown"},
            headers=self.operator_headers,
        )
        self.assertEqual(forged.status_code, 200, forged.text)
        self.assertEqual(forged.json()["ack_by"], self.operator_id)

        alert = self.create_alert()
        omitted = self.client.post(
            f"/alerts/{alert.id}/ack", json={}, headers=self.operator_headers
        )
        self.assertEqual(omitted.status_code, 200, omitted.text)
        self.assertEqual(omitted.json()["ack_by"], self.operator_id)

    def test_retry_records_authenticated_user_over_forged_operator_id(self):
        alert = self.create_alert()
        response = self.client.post(
            f"/alerts/{alert.id}/retry",
            json={"operator_id": self.admin_id},
            headers=self.operator_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["alert"]["risk_event"]["evidence_json"]["retry_by"],
            self.operator_id,
        )

        omitted = self.client.post(
            f"/alerts/{alert.id}/retry", json={}, headers=self.operator_headers
        )
        self.assertEqual(omitted.status_code, 200, omitted.text)
        self.assertEqual(
            omitted.json()["alert"]["risk_event"]["evidence_json"]["retry_by"],
            self.operator_id,
        )

    def test_robot_audit_uses_authenticated_user_over_forged_operator_id(self):
        payload = {
            "name": "identity-robot",
            "webhook": "https://oapi.dingtalk.com/robot/send?access_token=plain-token",
            "scope_type": "global",
            "operator_id": self.admin_id,
        }
        response = self.client.post(
            "/dingtalk/robots", json=payload, headers=self.operator_headers
        )
        self.assertEqual(response.status_code, 200, response.text)

        rows = self.audit("dingtalk_robot.create")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].user_id, self.operator_id)
        self.assertEqual(rows[0].username, "audit-operator")

    def test_silence_uses_authenticated_user_over_forged_created_by(self):
        now = utc_now()
        payload = {
            "name": "identity-silence",
            "scope_type": "global",
            "start_at": (now - timedelta(hours=1)).isoformat(),
            "end_at": (now + timedelta(hours=1)).isoformat(),
            "reason": "forged identity",
            "created_by": 9999,
        }
        response = self.client.post(
            "/alert-silences", json=payload, headers=self.operator_headers
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["created_by"], self.operator_id)

        payload.pop("created_by")
        omitted = self.client.post(
            "/alert-silences", json=payload, headers=self.operator_headers
        )
        self.assertEqual(omitted.status_code, 200, omitted.text)
        self.assertEqual(omitted.json()["created_by"], self.operator_id)

        with self.sessions() as db:
            silences = db.scalars(
                select(AlertSilence).where(AlertSilence.name == "identity-silence")
            ).all()
            self.assertEqual(len(silences), 2)
            self.assertTrue(
                all(item.created_by == self.operator_id for item in silences)
            )

        rows = self.audit("alert_silence.create")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.user_id == self.operator_id for row in rows))

    def test_config_uses_authenticated_user_over_forged_operator_id(self):
        response = self.client.post(
            "/system/configs",
            json={
                "config_key": "identity.flag",
                "config_value": "true",
                "value_type": "bool",
                "operator_id": self.admin_id,
            },
            headers=self.operator_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["updated_by"], self.operator_id)

        omitted = self.client.post(
            "/system/configs",
            json={
                "config_key": "identity.omitted",
                "config_value": "1",
                "value_type": "int",
            },
            headers=self.operator_headers,
        )
        self.assertEqual(omitted.status_code, 200, omitted.text)
        self.assertEqual(omitted.json()["updated_by"], self.operator_id)

        with self.sessions() as db:
            config = db.get(SysConfig, "identity.flag")
            self.assertEqual(config.updated_by, self.operator_id)
            self.assertEqual(
                db.get(SysConfig, "identity.omitted").updated_by, self.operator_id
            )

        rows = self.audit("system_config.upsert")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.user_id == self.operator_id for row in rows))

    def test_risk_rule_created_by_comes_from_authenticated_user(self):
        response = self.client.post(
            "/risk/rules",
            json={
                "rule_code": "identity-rule",
                "name": "identity rule",
                "metric_code": "cpu_iowait_pct",
                "operator": "gt",
                "threshold_value": 70,
                "severity": "P2",
            },
            headers=self.operator_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        with self.sessions() as db:
            rule = db.scalar(
                select(RiskRule).where(RiskRule.rule_code == "identity-rule")
            )
            self.assertEqual(rule.created_by, self.operator_id)

        updated = self.client.post(
            "/risk/rules",
            json={
                "id": response.json()["id"],
                "rule_code": "identity-rule",
                "name": "identity rule",
                "metric_code": "cpu_iowait_pct",
                "operator": "gt",
                "threshold_value": 75,
                "severity": "P2",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        with self.sessions() as db:
            rule = db.scalar(
                select(RiskRule).where(RiskRule.rule_code == "identity-rule")
            )
            self.assertEqual(rule.created_by, self.operator_id)


if __name__ == "__main__":
    unittest.main()
