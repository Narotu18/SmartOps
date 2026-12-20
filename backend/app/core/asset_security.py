import base64
import binascii
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class CredentialCipher:
    key_id: str
    key: bytes

    @classmethod
    def from_environment(cls) -> "CredentialCipher":
        key_id = os.getenv("SMARTOPS_CREDENTIAL_KEY_ID", "")
        encoded = os.getenv("SMARTOPS_CREDENTIAL_KEY", "")
        if not key_id or len(key_id) > 64:
            raise ValueError("凭据加密密钥版本未正确配置")
        try:
            key = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("凭据加密密钥未正确配置") from exc
        if len(key) != 32:
            raise ValueError("凭据加密密钥必须为Base64编码的32字节密钥")
        return cls(key_id=key_id, key=key)

    def encrypt(self, value: str, context: str) -> tuple[str, str]:
        nonce = os.urandom(12)
        ciphertext = AESGCM(self.key).encrypt(
            nonce, value.encode("utf-8"), context.encode("utf-8")
        )
        return (
            base64.b64encode(ciphertext).decode("ascii"),
            base64.b64encode(nonce).decode("ascii"),
        )

    def decrypt(self, ciphertext: str, nonce: str, context: str) -> str:
        try:
            raw_nonce = base64.b64decode(nonce, validate=True)
            raw_ciphertext = base64.b64decode(ciphertext, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("密文Base64编码无效") from exc
        if len(raw_nonce) != 12:
            raise ValueError("密文nonce长度无效")
        try:
            plaintext = AESGCM(self.key).decrypt(
                raw_nonce, raw_ciphertext, context.encode("utf-8")
            )
        except (InvalidTag, ValueError) as exc:
            raise ValueError("密文解密失败，密钥或上下文不匹配") from exc
        try:
            return plaintext.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("密文内容不是有效UTF-8") from exc
