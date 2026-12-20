import base64
import errno
import hashlib
import importlib
import io
import logging
import math
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.asset_security import CredentialCipher
from app.models.assets import Node, NodeCredential

logger = logging.getLogger(__name__)


class SSHError(RuntimeError):
    pass


class SSHTimeoutError(SSHError):
    pass


class SSHUnreachableError(SSHError):
    pass


def _is_unreachable(exc: BaseException) -> bool:
    name = type(exc).__name__
    if name in {"NoValidConnectionsError", "gaierror"}:
        return True
    if isinstance(exc, OSError):
        return getattr(exc, "errno", None) in {
            errno.ECONNREFUSED,
            errno.ENETUNREACH,
            errno.EHOSTUNREACH,
            errno.EHOSTDOWN,
            errno.ETIMEDOUT,
        }
    return False


@dataclass(frozen=True)
class SSHResult:
    stdout: bytes
    exit_code: int
    duration_ms: int
    truncated: bool


def _registered_text(
    command: Any, allowed_commands: tuple[Any, ...] | None = None
) -> str:
    try:
        registry = importlib.import_module("app.collector.registry")
        config = importlib.import_module("app.collector.config")
        if type(command) is not registry.Command:
            raise ValueError
        registered = (
            allowed_commands
            if allowed_commands is not None
            else registry.commands(config.load_settings())
        )
        entries = registered.values() if isinstance(registered, Mapping) else registered
        matches = [item for item in entries if item.key == command.key]
        if len(matches) != 1:
            raise ValueError
        current = matches[0]
        if (
            type(current) is not registry.Command
            or current.text != command.text
            or current.category != command.category
            or not isinstance(current.text, str)
            or not current.text
        ):
            raise ValueError
        return current.text
    except (ImportError, OSError, AttributeError, TypeError, ValueError):
        raise SSHError("命令未通过注册表校验") from None


def _decrypt(credential: NodeCredential, node: Node) -> tuple[str, str | None]:
    try:
        if (
            not credential.is_active
            or credential.node_id != node.id
            or credential.username != node.ssh_user
            or credential.auth_type not in {"password", "key"}
        ):
            raise ValueError
        cipher = CredentialCipher.from_environment()
        if credential.encryption_key_id != cipher.key_id:
            raise ValueError
        context = f"node:{node.id}:username:{node.ssh_user}"

        def decode(ciphertext: str, nonce: str, purpose: str) -> str:
            iv = base64.b64decode(nonce, validate=True)
            if len(iv) != 12:
                raise ValueError
            return (
                AESGCM(cipher.key)
                .decrypt(
                    iv,
                    base64.b64decode(ciphertext, validate=True),
                    f"{context}:{purpose}".encode(),
                )
                .decode("utf-8")
            )

        secret = decode(credential.secret_cipher, credential.secret_iv, "secret")
        passphrase = None
        if bool(credential.passphrase_cipher) != bool(credential.passphrase_iv):
            raise ValueError
        if credential.passphrase_cipher and credential.passphrase_iv:
            if credential.auth_type != "key":
                raise ValueError
            passphrase = decode(
                credential.passphrase_cipher, credential.passphrase_iv, "passphrase"
            )
        if not secret:
            raise ValueError
        return secret, passphrase
    except (AttributeError, TypeError, ValueError, InvalidTag):
        raise SSHError("SSH凭据不可用") from None


def _private_key(paramiko: Any, secret: str, passphrase: str | None) -> Any:
    errors: list[type[Exception]] = [OSError, TypeError, ValueError]
    ssh_error = getattr(paramiko, "SSHException", None)
    if isinstance(ssh_error, type) and issubclass(ssh_error, Exception):
        errors.append(ssh_error)
    caught = tuple(errors)
    for name in ("Ed25519Key", "ECDSAKey", "RSAKey"):
        try:
            return getattr(paramiko, name).from_private_key(
                io.StringIO(secret), password=passphrase
            )
        except caught:
            continue
    raise SSHError("SSH私钥不可用") from None


class SSHSession:
    def __init__(
        self,
        node: Node,
        credential: NodeCredential,
        timeout: float,
        max_output_bytes: int,
        allow_unpinned: bool = False,
        allowed_commands: Any = None,
    ) -> None:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (float, int))
            or not math.isfinite(timeout)
            or timeout <= 0
            or type(max_output_bytes) is not int
            or max_output_bytes <= 0
        ):
            raise SSHError("SSH执行限制无效")
        self.node = node
        self.credential = credential
        self.timeout = float(timeout)
        self.max_output_bytes = max_output_bytes
        self.allow_unpinned = bool(allow_unpinned)
        self.allowed_commands = (
            tuple(allowed_commands) if allowed_commands is not None else None
        )
        self.discovered_host_key: dict[str, str] | None = None
        self._client: Any = None

    def __enter__(self) -> Self:
        if self._client is not None:
            raise SSHError("SSH会话已打开")
        client = None
        timer = None
        expired = threading.Event()
        try:
            paramiko = importlib.import_module("paramiko")
            node = self.node
            host_key = None
            if self.allow_unpinned and not (
                node.host_key_algorithm and node.host_key_public
            ):
                pinned = False
            else:
                if not node.host_key_algorithm or not node.host_key_public:
                    raise SSHError("SSH主机公钥未登记")
                fields = node.host_key_public.split()
                if len(fields) == 1:
                    encoded = fields[0]
                elif len(fields) >= 2 and fields[0] == node.host_key_algorithm:
                    encoded = fields[1]
                else:
                    raise SSHError("SSH主机公钥登记无效")
                raw = base64.b64decode(encoded, validate=True)
                host_key = paramiko.PKey.from_type_string(
                    node.host_key_algorithm, raw
                )
                if (
                    host_key.get_name() != node.host_key_algorithm
                    or host_key.asbytes() != raw
                ):
                    raise SSHError("SSH主机公钥登记无效")
                pinned = True
            secret, passphrase = _decrypt(self.credential, node)
            options: dict[str, Any] = {}
            if self.credential.auth_type == "password":
                options["password"] = secret
            else:
                options["pkey"] = _private_key(paramiko, secret, passphrase)
            client = paramiko.SSHClient()
            if pinned:
                client.set_missing_host_key_policy(paramiko.RejectPolicy())
                host = (
                    node.ip if node.ssh_port == 22 else f"[{node.ip}]:{node.ssh_port}"
                )
                client.get_host_keys().add(
                    host, node.host_key_algorithm, host_key
                )
            else:
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            def expire() -> None:
                expired.set()
                self._safe_close(client)

            timer = threading.Timer(self.timeout, expire)
            timer.daemon = True
            timer.start()
            client.connect(
                hostname=node.ip,
                port=node.ssh_port,
                username=node.ssh_user,
                timeout=self.timeout,
                banner_timeout=self.timeout,
                auth_timeout=self.timeout,
                channel_timeout=self.timeout,
                allow_agent=False,
                look_for_keys=False,
                **options,
            )
            transport = client.get_transport()
            if transport is None or not transport.is_active():
                raise SSHError("SSH主机公钥校验失败")
            if pinned:
                if transport.get_remote_server_key() != host_key:
                    raise SSHError("SSH主机公钥校验失败")
            else:
                server_key = transport.get_remote_server_key()
                algorithm = server_key.get_name()
                raw_key = server_key.asbytes()
                if not algorithm or not isinstance(raw_key, bytes) or not raw_key:
                    raise SSHError("SSH主机公钥获取失败")
                self.discovered_host_key = {
                    "algorithm": algorithm,
                    "public": base64.b64encode(raw_key).decode(),
                    "fingerprint": "SHA256:"
                    + base64.b64encode(hashlib.sha256(raw_key).digest())
                    .decode()
                    .rstrip("="),
                }
            if expired.is_set():
                raise SSHTimeoutError("SSH连接超时")
            self._client = client
            return self
        except (
            SSHError,
            ValueError,
            OSError,
            RuntimeError,
            TypeError,
            ImportError,
            EOFError,
            getattr(importlib.import_module("paramiko"), "SSHException", SSHError),
        ) as exc:
            self._safe_close(client)
            if expired.is_set():
                raise SSHTimeoutError("SSH连接超时") from None
            logger.warning("SSH连接异常: %s", type(exc).__name__, exc_info=False)
            if _is_unreachable(exc):
                raise SSHUnreachableError(
                    "SSH连接失败，请检查网络连通性、依赖与配置"
                ) from None
            raise SSHError("SSH连接失败，请检查依赖、配置、主机公钥及凭据") from None
        finally:
            if timer is not None:
                timer.cancel()
                timer.join()

    @staticmethod
    def _safe_close(resource: Any) -> None:
        if resource is not None:
            try:
                resource.close()
            except (OSError, RuntimeError, ValueError):
                logger.debug(
                    "SSH资源关闭异常: %s", type(resource).__name__, exc_info=False
                )

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._safe_close(self._client)
        self._client = None

    def execute(self, command: Any) -> SSHResult:
        text = _registered_text(command, self.allowed_commands)
        if self._client is None:
            raise SSHError("SSH会话未打开")
        started = time.monotonic()
        deadline = started + self.timeout
        expired = threading.Event()
        channel = None

        def expire() -> None:
            expired.set()
            self._safe_close(channel)
            self._safe_close(self._client)

        timer = threading.Timer(self.timeout, expire)
        timer.daemon = True
        timer.start()
        try:
            transport = self._client.get_transport()
            if transport is None or not transport.is_active():
                raise SSHError("SSH连接不可用")
            channel = transport.open_session(
                timeout=max(0.001, deadline - time.monotonic())
            )
            channel.settimeout(max(0.001, deadline - time.monotonic()))
            channel.exec_command(text)
            channel.shutdown_write()
            output = bytearray()
            total = 0
            truncated = False
            while True:
                if expired.is_set() or time.monotonic() >= deadline:
                    raise SSHTimeoutError("SSH命令执行超时")
                progress = False
                for is_stdout, ready, receive in (
                    (True, channel.recv_ready, channel.recv),
                    (False, channel.recv_stderr_ready, channel.recv_stderr),
                ):
                    if ready():
                        chunk = receive(32768)
                        progress = bool(chunk) or progress
                        remaining = max(0, self.max_output_bytes - total)
                        if is_stdout:
                            output.extend(chunk[:remaining])
                        total += len(chunk)
                        truncated = truncated or total > self.max_output_bytes
                if (
                    (channel.eof_received or channel.closed)
                    and not channel.recv_ready()
                    and not channel.recv_stderr_ready()
                ):
                    if not channel.exit_status_ready():
                        raise SSHError("SSH命令未返回退出状态")
                    exit_code = channel.recv_exit_status()
                    if exit_code < 0:
                        raise SSHError("SSH命令未返回退出状态")
                    if expired.is_set() or time.monotonic() >= deadline:
                        raise SSHTimeoutError("SSH命令执行超时")
                    return SSHResult(
                        bytes(output),
                        exit_code,
                        int((time.monotonic() - started) * 1000),
                        truncated,
                    )
                if not progress:
                    time.sleep(min(0.005, max(0, deadline - time.monotonic())))
        except (
            SSHError,
            ValueError,
            OSError,
            RuntimeError,
            TypeError,
            ImportError,
            EOFError,
            getattr(importlib.import_module("paramiko"), "SSHException", SSHError),
        ) as exc:
            if expired.is_set() or time.monotonic() >= deadline:
                self._safe_close(channel)
                self._safe_close(self._client)
                raise SSHTimeoutError("SSH命令执行超时") from None
            logger.warning("SSH命令执行异常: %s", type(exc).__name__, exc_info=False)
            raise SSHError("SSH命令执行失败") from None
        finally:
            timer.cancel()
            timer.join()
            self._safe_close(channel)
