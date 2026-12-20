import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import bcrypt
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.system import AuditLog, SysUser
from app.services import auth as auth_service

SECRET = "unit-test-auth-secret-value-32bytes"


class AuthAPITests(unittest.TestCase):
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
        self.client = TestClient(application)
        self.client.__enter__()
        self.env = patch.dict(
            os.environ,
            {
                "SMARTOPS_AUTH_SECRET": SECRET,
                "SMARTOPS_TOKEN_TTL_MINUTES": "480",
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.client.__exit__(None, None, None)
        self.engine.dispose()
        self.directory.cleanup()

    def user(self, username="operator-1", password="S3cret-pass", **overrides):
        values = {
            "username": username,
            "password_hash": bcrypt.hashpw(
                password.encode("utf-8"), bcrypt.gensalt(rounds=4)
            ).decode("utf-8"),
            "display_name": "运维一号",
            "role": "operator",
        }
        values.update(overrides)
        with self.sessions() as db:
            user = SysUser(**values)
            db.add(user)
            db.commit()
            return user.id

    def login(self, path="/login", username="operator-1", password="S3cret-pass"):
        return self.client.post(path, json={"username": username, "password": password})

    def audit_rows(self, result=None):
        with self.sessions() as db:
            query = select(AuditLog).where(AuditLog.action == "auth.login")
            if result is not None:
                query = query.where(AuditLog.result == result)
            return list(db.scalars(query.order_by(AuditLog.id)).all())

    def token_for(self, username, role):
        user_id = self.user(username, role=role)
        response = self.login(username=username)
        self.assertEqual(response.status_code, 200, response.text)
        return user_id, response.json()["access_token"]

    def auth_header(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_login_success_returns_token_and_writes_audit(self):
        user_id = self.user()

        response = self.login()

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["expires_in"], 480 * 60)
        self.assertEqual(body["user"]["id"], user_id)
        self.assertEqual(body["user"]["username"], "operator-1")
        self.assertEqual(body["user"]["role"], "operator")
        self.assertNotIn("password", body)
        payload_b64, signature = body["access_token"].split(".")
        self.assertTrue(payload_b64 and signature)
        self.assertNotIn(SECRET, body["access_token"])

        payload = auth_service.verify_token(body["access_token"])
        self.assertEqual(payload["sub"], user_id)
        self.assertEqual(payload["role"], "operator")

        with self.sessions() as db:
            user = db.get(SysUser, user_id)
            self.assertIsNotNone(user.last_login_at)
            self.assertEqual(user.last_login_at.tzinfo.utcoffset(None), timedelta(0))

        rows = self.audit_rows("success")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].user_id, user_id)
        self.assertEqual(rows[0].username, "operator-1")
        self.assertEqual(rows[0].method, "POST")
        self.assertEqual(rows[0].path, "/login")
        self.assertEqual(rows[0].detail_json, {"role": "operator"})

        prefixed = self.login(path="/api/v1/login")
        self.assertEqual(prefixed.status_code, 200, prefixed.text)
        self.assertEqual(prefixed.json()["user"]["id"], user_id)

    def test_login_rejects_invalid_credentials(self):
        user_id = self.user()

        wrong_password = self.login(password="wrong-pass")
        unknown_user = self.login(username="ghost")

        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.json()["detail"], "用户名或密码错误")
        self.assertEqual(unknown_user.json()["detail"], "用户名或密码错误")

        with self.sessions() as db:
            self.assertIsNone(db.get(SysUser, user_id).last_login_at)

        rows = self.audit_rows("failed")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].detail_json, {"reason": "invalid_password"})
        self.assertEqual(rows[1].detail_json, {"reason": "unknown_user"})
        self.assertIsNone(rows[1].user_id)
        self.assertEqual(rows[1].username, "ghost")

    def test_login_rejects_disabled_user(self):
        user_id = self.user(status=False)

        response = self.login()

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "账号已禁用，请联系管理员")
        rows = self.audit_rows("failed")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].user_id, user_id)
        self.assertEqual(rows[0].detail_json, {"reason": "disabled"})

    def test_login_fails_closed_without_valid_configuration(self):
        self.user()

        with patch.dict(os.environ, {"SMARTOPS_AUTH_SECRET": ""}):
            missing = self.login()
        self.assertEqual(missing.status_code, 503)

        with patch.dict(os.environ, {"SMARTOPS_AUTH_SECRET": "too-short"}):
            short = self.login()
        self.assertEqual(short.status_code, 503)

        for value in ("0", "abc", "10081"):
            with patch.dict(os.environ, {"SMARTOPS_TOKEN_TTL_MINUTES": value}):
                invalid_ttl = self.login()
            self.assertEqual(invalid_ttl.status_code, 503, value)
            self.assertEqual(invalid_ttl.json()["detail"], "登录令牌有效期配置无效")

    def test_login_request_validation(self):
        cases = [
            {},
            {"username": "operator-1"},
            {"username": "operator-1", "password": ""},
            {"username": "operator-1", "password": "S3cret-pass", "remember": True},
            {"username": "u" * 65, "password": "S3cret-pass"},
        ]

        for payload in cases:
            response = self.client.post("/login", json=payload)
            self.assertEqual(response.status_code, 422, payload)

    def test_token_verification_rejects_tampered_and_expired_tokens(self):
        self.user()
        token = self.login().json()["access_token"]

        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
        with self.assertRaises(auth_service.AuthError) as tampered_error:
            auth_service.verify_token(tampered)
        self.assertEqual(tampered_error.exception.status_code, 401)

        for invalid in ("", "only-one-part", ".signature", "payload."):
            with self.assertRaises(auth_service.AuthError) as malformed_error:
                auth_service.verify_token(invalid)
            self.assertEqual(malformed_error.exception.status_code, 401)

        with (
            patch(
                "app.services.auth.utc_now",
                return_value=utc_now() + timedelta(minutes=600),
            ),
            self.assertRaises(auth_service.AuthError) as expired_error,
        ):
            auth_service.verify_token(token)
        self.assertEqual(expired_error.exception.status_code, 401)
        self.assertEqual(expired_error.exception.detail, "登录令牌已过期，请重新登录")

    def test_protected_endpoints_require_valid_token(self):
        for path in ("/clusters", "/api/v1/clusters"):
            missing = self.client.get(path)
            self.assertEqual(missing.status_code, 401, missing.text)
            self.assertEqual(missing.json()["detail"], "未提供登录令牌")

        for token in ("not-a-token", "payload."):
            invalid = self.client.get("/clusters", headers=self.auth_header(token))
            self.assertEqual(invalid.status_code, 401)
            self.assertEqual(invalid.json()["detail"], "登录令牌无效")

        user_id, token = self.token_for("admin-1", "admin")
        with self.sessions() as db:
            db.execute(delete(AuditLog).where(AuditLog.user_id == user_id))
            db.delete(db.get(SysUser, user_id))
            db.commit()
        missing_user = self.client.get("/clusters", headers=self.auth_header(token))
        self.assertEqual(missing_user.status_code, 401)
        self.assertEqual(missing_user.json()["detail"], "登录令牌对应的用户不存在")

    def test_disabled_user_token_is_rejected(self):
        user_id, token = self.token_for("admin-2", "admin")
        with self.sessions() as db:
            db.get(SysUser, user_id).status = False
            db.commit()

        response = self.client.get("/clusters", headers=self.auth_header(token))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "账号已禁用，请联系管理员")

    def test_write_endpoints_require_operator_role(self):
        _, viewer_token = self.token_for("viewer-1", "viewer")
        viewer_headers = self.auth_header(viewer_token)

        self.assertEqual(
            self.client.get("/clusters", headers=viewer_headers).status_code, 200
        )
        denied = self.client.post(
            "/clusters",
            json={"cluster_code": "viewer-cluster", "name": "viewer-cluster"},
            headers=viewer_headers,
        )
        self.assertEqual(denied.status_code, 403, denied.text)
        self.assertEqual(denied.json()["detail"], "当前角色无权执行该操作")
        for prefix in ("", "/api/v1"):
            for path in (
                "/clusters",
                "/nodes",
                "/nodes/1/collect",
                "/risk/rules",
                "/alerts/1/ack",
                "/alerts/1/retry",
                "/dingtalk/robots",
                "/alert-silences",
                "/system/configs",
            ):
                with self.subTest(path=f"{prefix}{path}"):
                    response = self.client.post(
                        f"{prefix}{path}", json={}, headers=viewer_headers
                    )
                    self.assertEqual(response.status_code, 403, response.text)

        _, operator_token = self.token_for("operator-2", "operator")
        created = self.client.post(
            "/api/v1/clusters",
            json={"cluster_code": "operator-cluster", "name": "operator-cluster"},
            headers=self.auth_header(operator_token),
        )
        self.assertEqual(created.status_code, 201, created.text)
