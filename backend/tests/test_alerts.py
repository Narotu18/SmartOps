import base64
import hashlib
import hmac
import unittest
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.core.asset_security import CredentialCipher
from app.models.assets import Node
from app.models.risk import (
    AlertRecord,
    AlertSilence,
    DingtalkRobot,
    RiskEvent,
    RiskRule,
)
from app.models.system import SysUser
from app.services import notify
from tests.test_risk import RiskTestCase


class AlertTestCase(RiskTestCase):
    def setUp(self):
        super().setUp()
        clock = patch("app.services.notify.utc_now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.http = patch("app.services.notify.httpx.Client")
        self.http_client = self.http.start()
        self.addCleanup(self.http.stop)
        self.post = self.http_client.return_value.__enter__.return_value.post
        self.post.return_value = httpx.Response(
            200, json={"errcode": 0, "errmsg": "ok"}
        )
        self.rule()
        self.sample()
        self.evaluate()
        self.event_id = self.events()[0].id
        self.robot_id = self.robot()
        with self.sessions() as db:
            user = SysUser(
                username="alert-operator",
                password_hash="test-only-not-login",
                role="operator",
            )
            db.add(user)
            db.commit()
            self.user_id = user.id

    def robot(
        self,
        webhook="https://oapi.dingtalk.com/robot/send?access_token=test-only",
        secret="test-signing-secret",
        **extra,
    ):
        with self.sessions() as db:
            cipher = CredentialCipher.from_environment()
            robot = DingtalkRobot(
                name="test-robot",
                webhook_cipher="pending",
                webhook_iv="pending",
                encryption_key_id=cipher.key_id,
                at_mobiles="13800000000, 13900000000",
                **extra,
            )
            db.add(robot)
            db.flush()
            robot.webhook_cipher, robot.webhook_iv = cipher.encrypt(
                webhook, f"robot:{robot.id}:webhook"
            )
            if secret:
                robot.secret_cipher, robot.secret_iv = cipher.encrypt(
                    secret, f"robot:{robot.id}:secret"
                )
            db.commit()
            return robot.id

    def create_alert(self):
        with self.sessions() as db:
            event = db.get(RiskEvent, self.event_id)
            node = db.get(Node, self.node_id)
            rule = db.get(RiskRule, event.rule_id)
            alert = notify.create_alert_for_event(
                db, event, node, rule, self.cluster_id
            )
            return alert

    def pending_alert(self, **extra):
        values = {
            "alert_no": f"AL{uuid4().hex[:20]}",
            "risk_event_id": self.event_id,
            "cluster_id": self.cluster_id,
            "node_id": self.node_id,
            "robot_id": self.robot_id,
            "severity": "P1",
            "title": "test title",
            "content": "test content",
            "next_retry_at": self.now,
            "created_at": self.now,
        }
        values.update(extra)
        with self.sessions() as db:
            alert = AlertRecord(**values)
            db.add(alert)
            db.commit()
            return alert.id

    def push(self, alert_id):
        with self.sessions() as db:
            return notify.push_alert(db, db.get(AlertRecord, alert_id))


class AlertAPITests(AlertTestCase):
    def test_list_detail_filters_pagination_and_aliases(self):
        alert = self.create_alert()
        self.assertEqual(alert.title, "CPU IO 等待")
        self.pending_alert(channel="wecom", push_status="failed", severity="P2")
        for prefix in ("", "/api/v1"):
            response = self.client.get(f"{prefix}/alerts", params={"page_size": 1})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(
                (response.json()["total"], len(response.json()["items"])), (2, 1)
            )
            response = self.client.get(f"{prefix}/alerts/{alert.id}")
            self.assertEqual(response.status_code, 200, response.text)
            detail = response.json()
            self.assertEqual(detail["risk_event"]["rule_code"], "cpu-high")
            self.assertEqual(detail["risk_event"]["evidence_json"]["current_value"], 90)
            self.assertEqual(
                Decimal(detail["risk_event"]["current_value"]), Decimal(90)
            )
            for secret in ("access_token", "test-signing-secret", "webhook_cipher"):
                self.assertNotIn(secret, response.text)
        for key, value in (
            ("node_id", self.node_id),
            ("cluster_id", self.cluster_id),
            ("severity", "P1"),
            ("push_status", "success"),
            ("channel", "dingtalk"),
        ):
            with self.subTest(key=key):
                result = self.client.get("/alerts", params={key: value}).json()
                self.assertEqual(
                    result["total"], 2 if key in ("node_id", "cluster_id") else 1
                )
        self.assertEqual(self.client.get("/alerts?node_id=999").json()["total"], 0)
        self.assertEqual(
            self.client.get("/alerts?page=3&page_size=1").json()["items"], []
        )

    def test_ack_is_idempotent_and_preserves_recovery(self):
        alert = self.create_alert()
        response = self.client.post(
            f"/alerts/{alert.id}/ack",
            json={"ack_by": self.user_id, "ack_note": "checked"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        first = response.json()
        self.assertEqual(
            (first["ack_status"], first["risk_event"]["status"]), ("acked", "acked")
        )
        self.assertEqual(first["ack_by"], self.auth_user_id)
        self.now += timedelta(seconds=10)
        second = self.client.post(
            f"/api/v1/alerts/{alert.id}/ack", json={"ack_note": "overwrite"}
        ).json()
        self.assertEqual(second["ack_note"], "checked")
        self.assertEqual(second["ack_at"], first["ack_at"])
        self.sample(10)
        self.evaluate()
        self.assertEqual(
            self.client.post(f"/alerts/{alert.id}/ack", json={}).json()["risk_event"][
                "status"
            ],
            "closed",
        )
        self.assertEqual(self.client.get("/alerts?ack_status=acked").json()["total"], 1)

    def test_retry_redetects_without_resending_and_recovers(self):
        alert = self.create_alert()
        self.post.reset_mock()
        response = self.client.post(
            f"/alerts/{alert.id}/retry", json={"operator_id": self.user_id}
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["risk_exists"])
        self.assertEqual((body["evaluated_rules"], body["triggered_rules"]), (1, 1))
        self.assertEqual(
            body["alert"]["risk_event"]["evidence_json"]["retry_by"],
            self.auth_user_id,
        )
        self.post.assert_not_called()
        self.now += timedelta(seconds=10)
        self.sample(10)
        response = self.client.post(f"/api/v1/alerts/{alert.id}/retry", json={})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["risk_exists"])
        self.assertEqual(response.json()["risk_event_status"], "closed")
        self.assertEqual(response.json()["alert"]["push_status"], "success")
        self.post.assert_not_called()

    def test_retry_without_samples_keeps_active_risk(self):
        alert = self.create_alert()
        self.now += timedelta(days=2)
        response = self.client.post(f"/alerts/{alert.id}/retry", json={})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["evaluated_rules"], 0)
        self.assertTrue(response.json()["risk_exists"])

    def test_missing_alert_and_invalid_requests(self):
        for prefix in ("", "/api/v1"):
            self.assertEqual(self.client.get(f"{prefix}/alerts/999").status_code, 404)
            for action in ("ack", "retry"):
                self.assertEqual(
                    self.client.post(
                        f"{prefix}/alerts/999/{action}", json={}
                    ).status_code,
                    404,
                )
        for query in (
            "page=0",
            "page_size=101",
            "node_id=0",
            "cluster_id=-1",
            "severity=P9",
            "push_status=bad",
            "ack_status=bad",
        ):
            self.assertEqual(self.client.get(f"/alerts?{query}").status_code, 422)
        self.assertEqual(self.client.get("/alerts/0").status_code, 422)
        alert = self.create_alert()
        for payload in ({"ack_by": 0}, {"ack_note": "x" * 513}, {"unknown": True}):
            self.assertEqual(
                self.client.post(f"/alerts/{alert.id}/ack", json=payload).status_code,
                422,
            )
        self.assertEqual(
            self.client.post(
                f"/alerts/{alert.id}/retry", json={"operator_id": 0}
            ).status_code,
            422,
        )

    def test_retry_reopens_closed_event_if_risk_returns(self):
        alert = self.create_alert()
        self.now += timedelta(seconds=10)
        self.sample(10)
        self.evaluate()
        self.now += timedelta(seconds=10)
        self.sample(95)
        response = self.client.post(f"/alerts/{alert.id}/retry", json={})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["triggered_rules"], 1)
        self.assertTrue(response.json()["risk_exists"])

    def test_alert_time_range_filters_and_validation(self):
        self.pending_alert(created_at=self.now - timedelta(hours=2))
        recent_id = self.pending_alert(created_at=self.now - timedelta(minutes=10))
        start = (self.now - timedelta(hours=1)).isoformat()
        end = (self.now - timedelta(minutes=5)).isoformat()

        for prefix in ("", "/api/v1"):
            response = self.client.get(
                f"{prefix}/alerts", params={"start_at": start, "end_at": end}
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["total"], 1)
            self.assertEqual(response.json()["items"][0]["id"], recent_id)

        only_end = self.client.get(
            "/alerts", params={"end_at": (self.now - timedelta(hours=1)).isoformat()}
        )
        self.assertEqual(only_end.status_code, 200, only_end.text)
        self.assertEqual(only_end.json()["total"], 1)
        self.assertEqual(
            self.client.get(
                "/alerts",
                params={"start_at": (self.now + timedelta(minutes=1)).isoformat()},
            ).json()["total"],
            0,
        )

        self.assertEqual(
            self.client.get(
                "/alerts",
                params={"start_at": self.now.replace(tzinfo=None).isoformat()},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/alerts", params={"start_at": start, "end_at": start}
            ).status_code,
            422,
        )


class AlertPushTests(AlertTestCase):
    def test_dingtalk_encryption_signature_payload_and_success(self):
        with patch("app.services.notify.time.time", return_value=1700000000):
            alert = self.create_alert()
        self.assertEqual(alert.push_status, "success")
        self.assertEqual(alert.created_at, self.now)
        self.assertEqual(alert.sent_at, self.now)
        self.assertEqual(alert.http_status, 200)
        self.assertIsNone(alert.next_retry_at)
        url = self.post.call_args.args[0]
        query = parse_qs(urlparse(url).query)
        expected = base64.b64encode(
            hmac.new(
                b"test-signing-secret",
                b"1700000000000\ntest-signing-secret",
                hashlib.sha256,
            ).digest()
        ).decode()
        self.assertEqual(query["timestamp"], ["1700000000000"])
        self.assertEqual(query["sign"], [expected])
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["msgtype"], "markdown")
        self.assertEqual(
            payload["at"],
            {"atMobiles": ["13800000000", "13900000000"], "isAtAll": False},
        )
        self.assertEqual(payload["markdown"]["title"], "CPU IO 等待")
        self.assertIn("risk-node", payload["markdown"]["text"])
        self.assertIn(self.events()[0].event_no, payload["markdown"]["text"])
        with self.sessions() as db:
            robot = db.get(DingtalkRobot, self.robot_id)
            self.assertNotIn("access_token", robot.webhook_cipher)
            self.assertNotEqual(robot.webhook_iv, robot.secret_iv)
            self.assertEqual(notify.decrypt_robot(robot)[1], "test-signing-secret")

    def test_wecom_payload_and_node_robot_priority(self):
        robot_id = self.robot(
            webhook="https://qyapi.wecom.qq.com/cgi-bin/webhook/send?key=test-only",
            secret=None,
            scope_type="node",
            scope_id=self.node_id,
        )
        alert = self.create_alert()
        self.assertEqual(
            (alert.channel, alert.robot_id, alert.push_status),
            ("wecom", robot_id, "success"),
        )
        self.assertNotIn("sign=", self.post.call_args.args[0])
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(set(payload), {"msgtype", "markdown"})
        self.assertEqual(set(payload["markdown"]), {"content"})
        self.assertIn("risk-node", payload["markdown"]["content"])

    def test_http_and_business_failures_retry_then_exhaust(self):
        for response in (
            httpx.Response(200, json={"errcode": 310000}),
            httpx.Response(503, json={"errcode": 0}),
            httpx.Response(200, text="not-json"),
        ):
            with self.subTest(response=response):
                self.post.return_value = response
                alert_id = self.pending_alert()
                for attempt, expected in ((1, "retry"), (2, "retry"), (3, "failed")):
                    alert = self.push(alert_id)
                    self.assertEqual(
                        (alert.push_status, alert.retry_count), (expected, attempt)
                    )
                    if attempt < 3:
                        self.assertEqual(
                            alert.next_retry_at,
                            self.now + timedelta(seconds=30 * 2 ** (attempt - 1)),
                        )
                    else:
                        self.assertIsNone(alert.next_retry_at)
                self.assertIsNone(alert.sent_at)

    def test_network_timeout_redacted_and_dispatch_recovers(self):
        self.post.side_effect = httpx.ReadTimeout("secret-url-must-not-leak")
        alert_id = self.pending_alert()
        alert = self.push(alert_id)
        self.assertEqual((alert.push_status, alert.http_status), ("retry", None))
        self.assertEqual(alert.response_body, "网络请求失败")
        self.post.side_effect = None
        self.post.reset_mock()
        with self.sessions() as db:
            self.assertEqual(notify.dispatch_pending_alerts(db), 0)
            self.now += timedelta(seconds=30)
            self.assertEqual(notify.dispatch_pending_alerts(db), 1)
            self.assertEqual(db.get(AlertRecord, alert_id).push_status, "success")
            self.assertEqual(notify.dispatch_pending_alerts(db), 0)
        self.post.assert_called_once()

    def test_disabled_robot_and_wrong_key_fail_without_network(self):
        alert_id = self.pending_alert()
        with self.sessions() as db:
            robot = db.get(DingtalkRobot, self.robot_id)
            robot.enabled = False
            db.commit()
        self.assertEqual(self.push(alert_id).push_status, "failed")
        with self.sessions() as db:
            robot = db.get(DingtalkRobot, self.robot_id)
            robot.enabled = True
            robot.encryption_key_id = "wrong-key"
            db.commit()
        alert = self.push(alert_id)
        self.assertEqual(alert.push_status, "failed")
        self.assertIn("解密失败", alert.response_body)
        self.post.assert_not_called()

    def test_silence_suppresses_push_but_keeps_risk(self):
        with self.sessions() as db:
            db.add(
                AlertSilence(
                    name="maintenance",
                    scope_type="node",
                    scope_id=self.node_id,
                    metric_code="cpu_iowait_pct",
                    severity="P1",
                    start_at=self.now - timedelta(seconds=1),
                    end_at=self.now + timedelta(minutes=1),
                    reason="test",
                    created_by=self.user_id,
                )
            )
            db.commit()
        alert = self.create_alert()
        self.assertEqual(alert.push_status, "suppressed")
        self.assertIsNone(alert.next_retry_at)
        self.assertEqual(self.events()[0].status, "open")
        self.post.assert_not_called()

    def test_dedup_and_repeat_notification_silence_windows(self):
        first = self.create_alert()
        self.post.reset_mock()
        self.now += timedelta(seconds=10)
        self.sample()
        self.assertEqual(self.evaluate(notify_alerts=True).alerts, 0)
        self.now += timedelta(seconds=300)
        self.sample()
        self.assertEqual(self.evaluate(notify_alerts=True).alerts, 1)
        with self.sessions() as db:
            rows = list(db.scalars(select(AlertRecord).order_by(AlertRecord.id)))
            self.assertEqual(
                [row.push_status for row in rows], ["success", "suppressed"]
            )
            self.assertEqual(rows[0].risk_event_id, rows[1].risk_event_id)
            self.assertEqual(rows[0].id, first.id)
            self.assertEqual(rows[1].created_at, self.now)
        self.post.assert_not_called()
        self.now += timedelta(seconds=1801)
        self.sample()
        self.assertEqual(self.evaluate(notify_alerts=True).alerts, 1)
        self.post.assert_called_once()
        self.assertEqual(len(self.events()), 1)

    def test_no_robot_creates_internal_recorded_alert(self):
        with self.sessions() as db:
            db.get(DingtalkRobot, self.robot_id).enabled = False
            db.commit()
        alert = self.create_alert()
        self.assertIsNotNone(alert)
        self.assertEqual(alert.channel, "internal")
        self.assertIsNone(alert.robot_id)
        self.assertEqual(alert.push_status, "recorded")
        self.assertIsNotNone(alert.sent_at)
        self.post.assert_not_called()

    def test_dispatch_does_not_send_exhausted_alert(self):
        alert_id = self.pending_alert(push_status="retry", retry_count=3)
        with self.sessions() as db:
            self.assertEqual(notify.dispatch_pending_alerts(db), 0)
            alert = db.get(AlertRecord, alert_id)
            self.assertEqual(alert.push_status, "failed")
            self.assertIsNone(alert.next_retry_at)
        self.post.assert_not_called()

    def test_rate_limited_alert_is_dispatched_after_delay(self):
        with self.sessions() as db:
            db.get(DingtalkRobot, self.robot_id).rate_limit_per_min = 1
            db.commit()
        self.assertEqual(self.push(self.pending_alert()).push_status, "success")
        second_id = self.pending_alert()
        second = self.push(second_id)
        self.assertEqual(second.push_status, "suppressed")
        self.assertEqual(second.next_retry_at, self.now + timedelta(seconds=60))
        self.post.reset_mock()
        self.now += timedelta(seconds=61)
        with self.sessions() as db:
            self.assertEqual(notify.dispatch_pending_alerts(db), 1)
            self.assertEqual(db.get(AlertRecord, second_id).push_status, "success")
        self.post.assert_called_once()

    def test_non_object_json_response_is_a_failed_push(self):
        self.post.return_value = httpx.Response(200, json=[])
        alert = self.push(self.pending_alert())
        self.assertEqual(alert.push_status, "retry")

    def test_response_body_does_not_expose_webhook_secret(self):
        self.post.return_value = httpx.Response(
            400,
            json={
                "errcode": 1,
                "errmsg": "invalid https://oapi.dingtalk.com/robot/send?access_token=test-only",
            },
        )
        alert_id = self.pending_alert()
        self.push(alert_id)
        response = self.client.get(f"/alerts/{alert_id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("access_token=test-only", response.text)


if __name__ == "__main__":
    unittest.main()
