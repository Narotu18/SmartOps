import base64
import dataclasses
import os
import time
import traceback
import types
import unittest
from unittest.mock import MagicMock, patch

from app.collector.ssh import SSHError, SSHSession, SSHTimeoutError
from app.core.asset_security import CredentialCipher
from app.models.assets import Node, NodeCredential


@dataclasses.dataclass(frozen=True)
class Command:
    key: str
    text: str
    category: str


class Channel:
    def __init__(self, stdout=(), stderr=(), status=0, hang=False):
        self.stdout = list(stdout)
        self.stderr = list(stderr)
        self.status = status
        self.hang = hang
        self.closed = False
        self.history = []
        self.executed = []

    @property
    def eof_received(self):
        return not self.hang and not self.stdout and not self.stderr

    def settimeout(self, timeout):
        self.timeout = timeout

    def exec_command(self, command):
        self.executed.append(command)

    def shutdown_write(self):
        self.stdin_closed = True

    def recv_ready(self):
        return bool(self.stdout)

    def recv_stderr_ready(self):
        return bool(self.stderr)

    def recv(self, size):
        self.history.append("stdout")
        return self.stdout.pop(0)

    def recv_stderr(self, size):
        self.history.append("stderr")
        return self.stderr.pop(0)

    def exit_status_ready(self):
        return not self.hang

    def recv_exit_status(self):
        return self.status

    def close(self):
        self.closed = True


class SSHTests(unittest.TestCase):
    def setUp(self):
        self.key = b"k" * 32
        self.cipher = CredentialCipher("test-v1", self.key)
        self.node = Node(
            id=7,
            ip="2001:db8::1",
            ssh_port=2222,
            ssh_user="cloud",
            host_key_algorithm="ssh-ed25519",
            host_key_public="ssh-ed25519 " + base64.b64encode(b"host-key").decode(),
        )
        self.credential = NodeCredential(
            node_id=7,
            username="cloud",
            auth_type="password",
            encryption_key_id="test-v1",
            is_active=True,
        )
        self.set_secret("private-password")
        self.command = Command("lscpu", "LC_ALL=C lscpu", "cpu")
        self.registry = types.ModuleType("app.collector.registry")
        self.registry.Command = Command
        self.registry.commands = MagicMock(return_value={"lscpu": self.command})
        self.config = types.ModuleType("app.collector.config")
        self.config.load_settings = MagicMock(return_value=object())
        self.paramiko = types.ModuleType("paramiko")
        self.paramiko.SSHClient = MagicMock()
        self.paramiko.RejectPolicy = MagicMock()
        self.paramiko.PKey = MagicMock()
        self.paramiko.Ed25519Key = MagicMock()
        self.paramiko.ECDSAKey = MagicMock()
        self.paramiko.RSAKey = MagicMock()
        self.host_key = self.paramiko.PKey.from_type_string.return_value
        self.host_key.get_name.return_value = "ssh-ed25519"
        self.host_key.asbytes.return_value = b"host-key"
        self.client = self.paramiko.SSHClient.return_value
        self.transport = self.client.get_transport.return_value
        self.transport.get_remote_server_key.return_value = self.host_key
        self.channel = Channel([b"cpu", b" data"], [b"warning"], status=3)
        self.transport.open_session.return_value = self.channel
        self.env = patch.dict(
            os.environ,
            SMARTOPS_CREDENTIAL_KEY_ID="test-v1",
            SMARTOPS_CREDENTIAL_KEY=base64.b64encode(self.key).decode(),
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.modules = patch.dict(
            "sys.modules",
            {
                "paramiko": self.paramiko,
                "app.collector.registry": self.registry,
                "app.collector.config": self.config,
            },
        )
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def set_secret(self, secret, passphrase=None):
        context = "node:7:username:cloud"
        self.credential.secret_cipher, self.credential.secret_iv = self.cipher.encrypt(
            secret, f"{context}:secret"
        )
        self.credential.passphrase_cipher = None
        self.credential.passphrase_iv = None
        if passphrase is not None:
            (
                self.credential.passphrase_cipher,
                self.credential.passphrase_iv,
            ) = self.cipher.encrypt(passphrase, f"{context}:passphrase")

    def session(self, timeout=1, limit=1024):
        return SSHSession(self.node, self.credential, timeout, limit)

    def test_pinned_host_reject_policy_and_password_auth(self):
        with self.session() as session:
            result = session.execute(self.command)
        self.client.set_missing_host_key_policy.assert_called_once_with(
            self.paramiko.RejectPolicy.return_value
        )
        self.client.get_host_keys.return_value.add.assert_called_once_with(
            "[2001:db8::1]:2222", "ssh-ed25519", self.host_key
        )
        options = self.client.connect.call_args.kwargs
        self.assertEqual(options["password"], "private-password")
        self.assertEqual(options["hostname"], self.node.ip)
        self.assertEqual(options["port"], 2222)
        self.assertFalse(options["look_for_keys"])
        self.assertFalse(options["allow_agent"])
        self.client.load_system_host_keys.assert_not_called()
        self.client.load_host_keys.assert_not_called()
        self.assertEqual(result.stdout, b"cpu data")
        self.assertEqual(result.exit_code, 3)
        self.assertFalse(result.truncated)
        self.assertGreaterEqual(result.duration_ms, 0)
        self.assertEqual(self.channel.executed, [self.command.text])
        self.assertEqual(self.channel.history, ["stdout", "stderr", "stdout"])
        self.assertTrue(self.channel.closed)
        self.assertTrue(self.channel.stdin_closed)
        self.client.close.assert_called_once()

    def test_default_port_and_base64_only_host_key(self):
        self.node.ssh_port = 22
        self.node.host_key_public = base64.b64encode(b"host-key").decode()
        with self.session():
            pass
        self.client.get_host_keys.return_value.add.assert_called_once_with(
            self.node.ip, "ssh-ed25519", self.host_key
        )

    def test_missing_invalid_and_mismatched_host_key_fail_closed(self):
        for algorithm, public in (
            (None, self.node.host_key_public),
            ("ssh-ed25519", None),
            ("ssh-ed25519", "not-base64!"),
            ("ssh-ed25519", "ssh-rsa aG9zdC1rZXk="),
        ):
            with self.subTest(algorithm=algorithm, public=public):
                self.node.host_key_algorithm = algorithm
                self.node.host_key_public = public
                with self.assertRaises(SSHError), self.session():
                    pass
        self.client.connect.assert_not_called()

    def test_key_blob_algorithm_and_remote_key_mismatch(self):
        self.host_key.get_name.return_value = "ssh-rsa"
        with self.assertRaises(SSHError), self.session():
            pass
        self.client.connect.assert_not_called()
        self.host_key.get_name.return_value = "ssh-ed25519"
        self.transport.get_remote_server_key.return_value = object()
        with self.assertRaises(SSHError), self.session():
            pass
        self.client.close.assert_called()

    def test_unpinned_probe_discovers_host_key_with_auto_add_policy(self):
        self.paramiko.AutoAddPolicy = MagicMock()
        self.node.host_key_algorithm = None
        self.node.host_key_public = None
        self.host_key.get_name.return_value = "ssh-ed25519"
        self.host_key.asbytes.return_value = b"host-key"
        session = SSHSession(self.node, self.credential, 1, 1024, allow_unpinned=True)
        with session:
            pass
        self.client.set_missing_host_key_policy.assert_called_once_with(
            self.paramiko.AutoAddPolicy.return_value
        )
        self.client.get_host_keys.return_value.add.assert_not_called()
        self.assertEqual(session.discovered_host_key["algorithm"], "ssh-ed25519")
        self.assertEqual(
            base64.b64decode(session.discovered_host_key["public"]), b"host-key"
        )
        self.assertTrue(session.discovered_host_key["fingerprint"].startswith("SHA256:"))
        self.assertEqual(
            self.client.connect.call_args.kwargs["password"], "private-password"
        )

    def test_unpinned_mode_still_pins_when_host_key_is_provided(self):
        session = SSHSession(self.node, self.credential, 1, 1024, allow_unpinned=True)
        with session:
            pass
        self.client.set_missing_host_key_policy.assert_called_once_with(
            self.paramiko.RejectPolicy.return_value
        )
        self.assertIsNone(session.discovered_host_key)

    def test_reject_policy_connection_failure_is_sanitized(self):
        self.client.connect.side_effect = RuntimeError("private-password private-key")
        with self.assertRaises(SSHError) as caught, self.session():
            pass
        rendered = "".join(traceback.format_exception(caught.exception))
        self.assertNotIn("private-password", rendered)
        self.assertNotIn("private-key", rendered)
        self.client.close.assert_called_once()

    def test_credential_identity_active_key_id_and_aad(self):
        for field, value in (
            ("node_id", 8),
            ("username", "root"),
            ("is_active", False),
            ("encryption_key_id", "wrong"),
            ("auth_type", "agent"),
            ("secret_iv", base64.b64encode(b"bad").decode()),
            ("secret_cipher", base64.b64encode(b"tampered").decode()),
            ("passphrase_cipher", "bad"),
        ):
            original = getattr(self.credential, field)
            with self.subTest(field=field):
                setattr(self.credential, field, value)
                with self.assertRaises(SSHError), self.session():
                    pass
                setattr(self.credential, field, original)
        self.client.connect.assert_not_called()
        self.credential.secret_cipher, self.credential.secret_iv = self.cipher.encrypt(
            "private-password", "node:8:username:cloud:secret"
        )
        with self.assertRaises(SSHError), self.session():
            pass

    def test_missing_external_key_fails_closed(self):
        with (
            patch.dict(os.environ, SMARTOPS_CREDENTIAL_KEY=""),
            self.assertRaises(SSHError),
            self.session(),
        ):
            pass
        self.client.connect.assert_not_called()

    def test_private_key_with_separate_passphrase_aad(self):
        self.credential.auth_type = "key"
        self.set_secret("private-key", "private-passphrase")
        self.paramiko.Ed25519Key.from_private_key.side_effect = ValueError(
            "private-key"
        )
        expected = self.paramiko.ECDSAKey.from_private_key.return_value
        with self.session():
            pass
        args, kwargs = self.paramiko.ECDSAKey.from_private_key.call_args
        self.assertEqual(args[0].getvalue(), "private-key")
        self.assertEqual(kwargs["password"], "private-passphrase")
        options = self.client.connect.call_args.kwargs
        self.assertEqual(options["pkey"], expected)
        self.assertNotIn("password", options)
        self.assertNotIn("passphrase", options)

    def test_invalid_private_key_errors_do_not_expose_secret(self):
        self.credential.auth_type = "key"
        self.set_secret("private-key", "private-passphrase")
        for name in ("Ed25519Key", "ECDSAKey", "RSAKey"):
            getattr(self.paramiko, name).from_private_key.side_effect = ValueError(
                "private-key private-passphrase"
            )
        with self.assertRaises(SSHError) as caught, self.session():
            pass
        rendered = "".join(traceback.format_exception(caught.exception))
        self.assertNotIn("private-key", rendered)
        self.assertNotIn("private-passphrase", rendered)
        self.client.connect.assert_not_called()

    def test_command_type_key_text_category_revalidated_on_every_execution(self):
        class Subcommand(Command):
            pass

        with self.session() as session:
            for command in (
                "lscpu",
                types.SimpleNamespace(**dataclasses.asdict(self.command)),
                Subcommand(**dataclasses.asdict(self.command)),
                Command("missing", self.command.text, "cpu"),
                dataclasses.replace(self.command, text="reboot"),
                dataclasses.replace(self.command, category="other"),
            ):
                with self.subTest(command=command), self.assertRaises(SSHError):
                    session.execute(command)
            self.transport.open_session.assert_not_called()
            session.execute(self.command)
            self.registry.commands.return_value = {}
            with self.assertRaises(SSHError):
                session.execute(self.command)
        self.config.load_settings.assert_called()
        self.registry.commands.assert_called_with(
            self.config.load_settings.return_value
        )

    def test_duplicate_registry_keys_rejected(self):
        self.registry.commands.return_value = [self.command, self.command]
        with self.session() as session, self.assertRaises(SSHError):
            session.execute(self.command)
        self.transport.open_session.assert_not_called()

    def test_both_streams_drained_after_shared_byte_limit(self):
        self.channel = Channel([b"1234", b"5678"], [b"abcdef", b"ghijkl"])
        self.transport.open_session.return_value = self.channel
        with self.session(limit=5) as session:
            result = session.execute(self.command)
        self.assertEqual(result.stdout, b"1234")
        self.assertTrue(result.truncated)
        self.assertFalse(self.channel.stdout)
        self.assertFalse(self.channel.stderr)
        self.assertEqual(self.channel.history, ["stdout", "stderr", "stdout", "stderr"])

    def test_exact_limit_empty_output_and_binary_output(self):
        for stdout, limit in ((b"", 1), (b"1234", 4), (b"\xff\x00", 2)):
            self.transport.open_session.return_value = Channel([stdout])
            with self.subTest(stdout=stdout), self.session(limit=limit) as session:
                result = session.execute(self.command)
                self.assertEqual(result.stdout, stdout)
                self.assertFalse(result.truncated)

    def test_timeout_closes_channel_and_connection(self):
        self.channel.hang = True
        started = time.monotonic()
        with self.session(timeout=0.03) as session:
            with self.assertRaises(SSHTimeoutError):
                session.execute(self.command)
            self.assertTrue(self.channel.closed)
            self.client.close.assert_called()
        self.assertLess(time.monotonic() - started, 1)

    def test_exec_request_wait_is_interrupted_by_deadline(self):
        def blocked_exec(command):
            while not self.channel.closed:
                time.sleep(0.001)
            raise RuntimeError("private-password")

        self.channel.exec_command = blocked_exec
        with self.session(timeout=0.03) as session, self.assertRaises(SSHTimeoutError):
            session.execute(self.command)
        self.assertTrue(self.channel.closed)

    def test_connect_deadline_closes_client(self):
        closed = False

        def close():
            nonlocal closed
            closed = True

        def connect(**kwargs):
            while not closed:
                time.sleep(0.001)
            raise RuntimeError("private-password")

        self.client.close.side_effect = close
        self.client.connect.side_effect = connect
        with self.assertRaises(SSHTimeoutError), self.session(timeout=0.03):
            pass
        self.assertTrue(closed)

    def test_read_failure_and_missing_exit_status_are_sanitized(self):
        def fail(size):
            raise RuntimeError("private-password")

        self.channel.recv = fail
        with self.session() as session, self.assertRaises(SSHError) as caught:
            session.execute(self.command)
        self.assertNotIn(
            "private-password", "".join(traceback.format_exception(caught.exception))
        )
        self.transport.open_session.return_value = Channel(status=-1)
        with self.session() as session, self.assertRaises(SSHError):
            session.execute(self.command)

    def test_context_closes_on_caller_failure(self):
        with self.assertRaises(ValueError), self.session():
            raise ValueError("caller failure")
        self.client.close.assert_called_once()

    def test_unopened_session_and_invalid_limits(self):
        with self.assertRaises(SSHError):
            self.session().execute(self.command)
        for timeout, limit in (
            (0, 1),
            (-1, 1),
            (float("nan"), 1),
            (float("inf"), 1),
            (True, 1),
            (1, 0),
            (1, -1),
            (1, True),
            (1, 1.5),
        ):
            with (
                self.subTest(timeout=timeout, limit=limit),
                self.assertRaises(SSHError),
            ):
                self.session(timeout, limit)


if __name__ == "__main__":
    unittest.main()
