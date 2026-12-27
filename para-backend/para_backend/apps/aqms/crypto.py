"""
Cryptographic primitives for the AQMS app:

1. **At-rest secret encryption (`CredentialVault`)**:
   Authenticated encryption via ``cryptography.fernet.MultiFernet`` using master
   keys managed strictly outside the database (``PARA_BACKEND_AQMS_ENCRYPTION_KEY``
   and optional ``PARA_BACKEND_AQMS_ENCRYPTION_KEY_FALLBACKS``).
   Supports zero-downtime key rotation via ``CredentialVault.rotate()``.

2. **AQMS transport encryption (`AQMSTransportCrypto`)**:
   AES-256-CBC with PKCS7 padding and Base64 encoding matching the external
   ``aqms.doe.ir`` API specification.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .exceptions import (
    AQMSConfigError,
    AQMSPayloadEncryptionError,
    AQMSResponseDecryptionError,
)


AES_256_KEY_LENGTH = 32
AES_CBC_IV_LENGTH = 16


@dataclass(frozen=True)
class DecryptedAQMSSecrets:
    """In-memory ephemeral secret bundle. Never serialize or log."""

    username: str
    password: str
    aes_key_bytes: bytes
    aes_iv_bytes: bytes

    def __repr__(self) -> str:
        return f"DecryptedAQMSSecrets(username={self.username!r}, secrets=[REDACTED])"


def validate_aes_key_b64(raw_b64: str) -> bytes:
    """Validate and decode a Base64-encoded 256-bit (32-byte) AES key."""
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        raise ValueError("AES encryption key must be a non-empty Base64 string.")
    try:
        key_bytes = base64.b64decode(raw_b64.strip().encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("AES encryption key is not valid Base64.") from exc
    if len(key_bytes) != AES_256_KEY_LENGTH:
        raise ValueError(
            f"AES encryption key must decode to {AES_256_KEY_LENGTH} bytes "
            f"(got {len(key_bytes)} bytes)."
        )
    return key_bytes


def validate_aes_iv_b64(raw_b64: str) -> bytes:
    """Validate and decode a Base64-encoded 128-bit (16-byte) AES IV."""
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        raise ValueError("AES initialization vector (IV) must be a non-empty Base64 string.")
    try:
        iv_bytes = base64.b64decode(raw_b64.strip().encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("AES initialization vector (IV) is not valid Base64.") from exc
    if len(iv_bytes) != AES_CBC_IV_LENGTH:
        raise ValueError(
            f"AES initialization vector (IV) must decode to {AES_CBC_IV_LENGTH} bytes "
            f"(got {len(iv_bytes)} bytes)."
        )
    return iv_bytes


def _derive_dev_fallback_key() -> bytes:
    """
    Deterministic Fernet key ONLY for DEBUG/TEST environments when no explicit
    AQMS_ENCRYPTION_KEY is configured. Production MUST configure an explicit key.
    """
    seed = f"aqms-dev-key:{getattr(settings, 'SECRET_KEY', 'dev')}".encode("utf-8")
    return base64.urlsafe_b64encode(hashlib.sha256(seed).digest())


class CredentialVault:
    """
    Authenticated encryption wrapper around ``MultiFernet`` for storing
    recoverable AQMS credentials safely at rest.
    """

    @classmethod
    def _load_key_ring(cls) -> list[Fernet]:
        primary = (getattr(settings, "AQMS_ENCRYPTION_KEY", "") or "").strip()
        fallbacks = list(getattr(settings, "AQMS_ENCRYPTION_KEY_FALLBACKS", ()) or ())

        raw_keys: list[str | bytes] = []
        if primary:
            raw_keys.append(primary)
        raw_keys.extend(k.strip() for k in fallbacks if isinstance(k, str) and k.strip())

        if not raw_keys:
            if getattr(settings, "DEBUG", False) or getattr(settings, "TEST", False):
                raw_keys = [_derive_dev_fallback_key()]
            else:
                raise ImproperlyConfigured(
                    "PARA_BACKEND_AQMS_ENCRYPTION_KEY must be configured in production. "
                    "Generate one with: python -c "
                    "\"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
                )

        fernets: list[Fernet] = []
        for idx, raw_key in enumerate(raw_keys):
            key_bytes = raw_key.encode("utf-8") if isinstance(raw_key, str) else raw_key
            try:
                fernets.append(Fernet(key_bytes))
            except Exception as exc:
                raise ImproperlyConfigured(
                    f"Invalid AQMS Fernet encryption key at index {idx}."
                ) from exc
        return fernets

    @classmethod
    def _cipher(cls) -> MultiFernet:
        return MultiFernet(cls._load_key_ring())

    @classmethod
    def encrypt_secret(cls, plaintext: str) -> str:
        if not isinstance(plaintext, str) or plaintext == "":
            raise ValueError("Cannot encrypt an empty secret.")
        token = cls._cipher().encrypt(plaintext.encode("utf-8"))
        return token.decode("ascii")

    @classmethod
    def decrypt_secret(cls, ciphertext: str) -> str:
        if not ciphertext:
            raise AQMSConfigError(
                "Encrypted AQMS secret is missing.",
                error_code="missing_encrypted_secret",
            )
        try:
            plaintext_bytes = cls._cipher().decrypt(ciphertext.encode("ascii"))
            return plaintext_bytes.decode("utf-8")
        except (InvalidToken, ValueError, TypeError) as exc:
            raise AQMSConfigError(
                "Failed to decrypt AQMS credential secret with configured master key(s).",
                error_code="secret_decryption_failed",
            ) from exc

    @classmethod
    def rotate_ciphertext(cls, ciphertext: str) -> str:
        """Re-encrypt an existing ciphertext under the current primary Fernet key."""
        if not ciphertext:
            return ciphertext
        try:
            rotated = cls._cipher().rotate(ciphertext.encode("ascii"))
            return rotated.decode("ascii")
        except (InvalidToken, ValueError, TypeError) as exc:
            raise AQMSConfigError(
                "Failed to rotate AQMS ciphertext with configured master key(s).",
                error_code="secret_rotation_failed",
            ) from exc

    @classmethod
    def decrypt_credential(cls, credential) -> DecryptedAQMSSecrets:
        """
        Explicitly decrypt all secrets for an ``AQMSCredential`` instance.
        Secrets are never auto-decrypted on ORM model loads.
        """
        if not credential.has_complete_secrets:
            raise AQMSConfigError(
                f"Credential '{credential.label}' is missing one or more required secrets "
                "(password, AES key, or AES IV).",
                error_code="incomplete_credential_secrets",
            )
        password = cls.decrypt_secret(credential.password_encrypted)
        aes_key_b64 = cls.decrypt_secret(credential.aes_key_encrypted)
        aes_iv_b64 = cls.decrypt_secret(credential.aes_iv_encrypted)
        try:
            key_bytes = validate_aes_key_b64(aes_key_b64)
            iv_bytes = validate_aes_iv_b64(aes_iv_b64)
        except ValueError as exc:
            raise AQMSConfigError(
                f"Stored AES key/IV for credential '{credential.label}' is invalid: {exc}",
                error_code="invalid_aes_material",
            ) from exc
        return DecryptedAQMSSecrets(
            username=credential.username,
            password=password,
            aes_key_bytes=key_bytes,
            aes_iv_bytes=iv_bytes,
        )


class AQMSTransportCrypto:
    """
    AES-256-CBC + PKCS7 + Base64 encryption/decryption required by the external
    AQMS API (``https://aqms.doe.ir/Service/api/v2/GasHourly/Insert``).
    """

    @staticmethod
    def encrypt_json(payload: Any, key: bytes, iv: bytes) -> str:
        if len(key) != AES_256_KEY_LENGTH:
            raise AQMSPayloadEncryptionError(
                f"Invalid AES key length: expected {AES_256_KEY_LENGTH} bytes, got {len(key)}."
            )
        if len(iv) != AES_CBC_IV_LENGTH:
            raise AQMSPayloadEncryptionError(
                f"Invalid AES IV length: expected {AES_CBC_IV_LENGTH} bytes, got {len(iv)}."
            )
        try:
            raw_json = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            padder = sym_padding.PKCS7(128).padder()
            padded = padder.update(raw_json) + padder.finalize()
            cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
            encryptor = cipher.encryptor()
            encrypted = encryptor.update(padded) + encryptor.finalize()
            return base64.b64encode(encrypted).decode("ascii")
        except Exception as exc:
            raise AQMSPayloadEncryptionError(
                f"Failed to AES-CBC encrypt AQMS payload: {exc.__class__.__name__}"
            ) from exc

    @staticmethod
    def decrypt_json(encrypted_b64: str, key: bytes, iv: bytes) -> Any:
        if len(key) != AES_256_KEY_LENGTH or len(iv) != AES_CBC_IV_LENGTH:
            raise AQMSResponseDecryptionError(
                "Invalid AES key or IV length during AQMS response decryption."
            )
        if not isinstance(encrypted_b64, str) or not encrypted_b64.strip():
            raise AQMSResponseDecryptionError("AQMS encrypted response payload is empty.")
        try:
            encrypted_bytes = base64.b64decode(encrypted_b64.strip().encode("ascii"))
            cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
            decryptor = cipher.decryptor()
            decrypted_padded = decryptor.update(encrypted_bytes) + decryptor.finalize()
            unpadder = sym_padding.PKCS7(128).unpadder()
            decrypted = unpadder.update(decrypted_padded) + unpadder.finalize()
            return json.loads(decrypted.decode("utf-8"))
        except Exception as exc:
            raise AQMSResponseDecryptionError(
                f"Failed to decrypt/decode AQMS response data: {exc.__class__.__name__}"
            ) from exc
