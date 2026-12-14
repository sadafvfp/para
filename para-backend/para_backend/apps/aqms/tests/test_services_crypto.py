import pytest
from Cryptodome.Random import get_random_bytes

from ..services.encrypton_service import Encryption, Decryption


@pytest.fixture
def key():
    return get_random_bytes(32)  # AES-256


@pytest.fixture
def iv():
    return get_random_bytes(16)


def test_encrypt_decrypt_roundtrip(key, iv):
    payload = {
        "name": "test",
        "age": 30,
        "active": True,
    }

    encrypted = Encryption.encrypt_encode(payload, key, iv)
    decrypted = Decryption.decrypt_decode(encrypted, key, iv)

    assert decrypted == payload


def test_encrypt_returns_string(key, iv):
    payload = {"h": "h"}

    encrypted = Encryption.encrypt_encode(payload, key, iv)

    assert isinstance(encrypted, str)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"a": 1},
        {"name": "test"},
        {"list": [1, 2, 3]},
        {"nested": {"a": 1, "b": 2}},
    ],
)
def test_multiple_payloads(key, iv, payload):
    encrypted = Encryption.encrypt_encode(payload, key, iv)
    decrypted = Decryption.decrypt_decode(encrypted, key, iv)

    assert decrypted == payload


def test_wrong_key_raises_error(key, iv):
    payload = {"secret": "data"}

    encrypted = Encryption.encrypt_encode(payload, key, iv)

    wrong_key = get_random_bytes(32)

    with pytest.raises(ValueError):
        Decryption.decrypt_decode(encrypted, wrong_key, iv)


def test_wrong_iv_raises_error(key, iv):
    payload = {"secret": "data"}

    encrypted = Encryption.encrypt_encode(payload, key, iv)

    wrong_iv = get_random_bytes(16)

    with pytest.raises(ValueError):
        Decryption.decrypt_decode(encrypted, key, wrong_iv)
