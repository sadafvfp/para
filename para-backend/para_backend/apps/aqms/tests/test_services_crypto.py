import base64
from datetime import timedelta

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.management import call_command
from django.utils import timezone
import pytest

from para_backend.apps.aqms.crypto import (
    AQMSTransportCrypto,
    CredentialVault,
    DecryptedAQMSSecrets,
    validate_aes_iv_b64,
    validate_aes_key_b64,
)
from para_backend.apps.aqms.exceptions import (
    AQMSConfigError,
    AQMSPayloadEncryptionError,
    AQMSResponseDecryptionError,
)
from para_backend.apps.aqms.models import AQMSCredential


@pytest.fixture
def aes_key_bytes():
    return b"0123456789abcdef0123456789abcdef"  # 32 bytes (AES-256)


@pytest.fixture
def aes_iv_bytes():
    return b"abcdef0123456789"  # 16 bytes


def test_transport_crypto_roundtrip_and_batch_payloads(aes_key_bytes, aes_iv_bytes):
    payload = [
        {
            "PM10": 42.5,
            "PM2_5": 18.25,
            "SO2": None,
            "PM10_Percent": 100,
            "PM2_5_Percent": 100,
            "SO2_Percent": 0,
            "Date": "2026-12-26 14:00:00",
        },
        {
            "PM10": 50.0,
            "PM2_5": 22.0,
            "PM10_Percent": 100,
            "PM2_5_Percent": 100,
            "Date": "2026-12-26 15:00:00",
        },
    ]
    encrypted = AQMSTransportCrypto.encrypt_json(payload, aes_key_bytes, aes_iv_bytes)
    assert isinstance(encrypted, str)
    assert "2026-12-26" not in encrypted

    decrypted = AQMSTransportCrypto.decrypt_json(encrypted, aes_key_bytes, aes_iv_bytes)
    assert decrypted == payload


def test_transport_crypto_rejects_wrong_key_iv_and_lengths(aes_key_bytes, aes_iv_bytes):
    encrypted = AQMSTransportCrypto.encrypt_json(
        ["2026-12-26 14:00:00"], aes_key_bytes, aes_iv_bytes
    )
    wrong_key = b"fedcba9876543210fedcba9876543210"
    wrong_iv = b"9876543210fedcba"

    with pytest.raises(AQMSResponseDecryptionError):
        AQMSTransportCrypto.decrypt_json(encrypted, wrong_key, aes_iv_bytes)
    with pytest.raises(AQMSResponseDecryptionError):
        AQMSTransportCrypto.decrypt_json(encrypted, aes_key_bytes, wrong_iv)
    with pytest.raises(AQMSPayloadEncryptionError):
        AQMSTransportCrypto.encrypt_json({}, b"short", aes_iv_bytes)
    with pytest.raises(AQMSPayloadEncryptionError):
        AQMSTransportCrypto.encrypt_json({}, aes_key_bytes, b"short")


def test_aes_base64_validators(aes_key_bytes, aes_iv_bytes):
    key_b64 = base64.b64encode(aes_key_bytes).decode("ascii")
    iv_b64 = base64.b64encode(aes_iv_bytes).decode("ascii")
    assert validate_aes_key_b64(key_b64) == aes_key_bytes
    assert validate_aes_iv_b64(iv_b64) == aes_iv_bytes

    with pytest.raises(ValueError, match="32 bytes"):
        validate_aes_key_b64(iv_b64)
    with pytest.raises(ValueError, match="16 bytes"):
        validate_aes_iv_b64(key_b64)
    with pytest.raises(ValueError, match="Base64"):
        validate_aes_key_b64("not-valid-base64!!!")


def test_vault_requires_explicit_key_in_production(settings):
    settings.DEBUG = False
    settings.TEST = False
    settings.AQMS_ENCRYPTION_KEY = ""
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []

    with pytest.raises(ImproperlyConfigured, match="PARA_BACKEND_AQMS_ENCRYPTION_KEY"):
        CredentialVault.encrypt_secret("top-secret")


@pytest.mark.django_db
def test_credential_encryption_at_rest_and_zero_downtime_key_rotation(
    settings, aes_key_bytes, aes_iv_bytes
):
    key_v1 = Fernet.generate_key().decode("ascii")
    key_v2 = Fernet.generate_key().decode("ascii")
    key_b64 = base64.b64encode(aes_key_bytes).decode("ascii")
    iv_b64 = base64.b64encode(aes_iv_bytes).decode("ascii")

    settings.AQMS_ENCRYPTION_KEY = key_v1
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []

    cred = AQMSCredential(
        label="Account #1",
        username="fanpaya_test",
        expiration_date=timezone.localdate() + timedelta(days=5),
    )
    cred.set_password("SuperSecret!123")
    cred.set_aes_key(key_b64)
    cred.set_aes_iv(iv_b64)
    cred.save()

    # Ciphertext stored in DB must never contain plaintext secrets
    cred.refresh_from_db()
    assert "SuperSecret!123" not in cred.password_encrypted
    assert key_b64 not in cred.aes_key_encrypted
    assert iv_b64 not in cred.aes_iv_encrypted
    assert "SuperSecret!123" not in repr(cred)

    decrypted = CredentialVault.decrypt_credential(cred)
    assert isinstance(decrypted, DecryptedAQMSSecrets)
    assert decrypted.password == "SuperSecret!123"
    assert decrypted.aes_key_bytes == aes_key_bytes
    assert decrypted.aes_iv_bytes == aes_iv_bytes
    assert "SuperSecret!123" not in repr(decrypted)

    # Rotate master key: primary = v2, fallback = v1
    settings.AQMS_ENCRYPTION_KEY = key_v2
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = [key_v1]

    # Still readable before rotation
    assert CredentialVault.decrypt_credential(cred).password == "SuperSecret!123"

    # Run management command to re-encrypt under v2
    call_command("aqms_rotate_key", "--key-version=2")

    # Drop v1 from fallbacks; v2 alone must decrypt cleanly!
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []
    cred.refresh_from_db()
    assert cred.encryption_key_version == 2
    assert CredentialVault.decrypt_credential(cred).password == "SuperSecret!123"

    # Wrong key fails with AQMSConfigError (never silently corrupts)
    settings.AQMS_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")
    with pytest.raises(AQMSConfigError, match="decrypt"):
        CredentialVault.decrypt_credential(cred)


@pytest.mark.django_db
def test_credential_dynamic_expiry_thresholds(aes_key_bytes, aes_iv_bytes):
    today = timezone.localdate()
    cred = AQMSCredential(
        label="Expiry Test",
        username="exp_user",
        expiration_date=today + timedelta(days=6),
    )
    cred.set_password("pw")
    cred.set_aes_key(base64.b64encode(aes_key_bytes).decode())
    cred.set_aes_iv(base64.b64encode(aes_iv_bytes).decode())
    cred.save()

    assert cred.days_until_expiration(today=today) == 6
    assert cred.get_expiry_status(warning_days=3, today=today) == "ok"
    assert cred.get_expiry_status(warning_days=7, today=today) == "expiring_soon"
    assert cred.get_expiry_status(warning_days=14, today=today) == "expiring_soon"
    assert cred.requires_attention(warning_days=3, today=today) is False
    assert cred.requires_attention(warning_days=7, today=today) is True

    # Past expiration date
    cred.expiration_date = today - timedelta(days=1)
    assert cred.get_expiry_status(warning_days=3, today=today) == "expired"
    assert cred.is_date_expired(today=today) is True
    assert cred.is_submission_blocked(today=today) is True

    # Invalid key validation on setter
    with pytest.raises(ValidationError):
        cred.set_aes_key("bad-key")
