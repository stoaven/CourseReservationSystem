"""Task 2.6：敏感字段加密、脱敏与盲索引。"""

import base64

import pytest
from cryptography.exceptions import InvalidTag

from app.errors import AppError
from app.security.crypto import (
    blind_index,
    decrypt,
    encrypt,
    mask_id_number,
    mask_phone,
)

KEY = base64.b64encode(b"rowing-test-key-" + b"0" * 16).decode()


def test_encrypt_decrypt_roundtrip():
    plain = "330106199001011234"
    token = encrypt(plain)
    assert token != plain
    assert decrypt(token) == plain


def test_encrypt_uses_random_nonce():
    """同一明文两次加密结果不同（随机 nonce）。"""
    a = encrypt("330106199001011234")
    b = encrypt("330106199001011234")
    assert a != b
    assert decrypt(a) == decrypt(b) == "330106199001011234"


def test_encrypt_none_is_none():
    assert encrypt(None) is None
    assert decrypt(None) is None


def test_decrypt_rejects_tampered_ciphertext():
    token = encrypt("330106199001011234")
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(InvalidTag):
        decrypt(tampered)


def test_blind_index_is_stable_and_scoped():
    a = blind_index("330106199001011234", "id_card")
    b = blind_index("330106199001011234", "id_card")
    c = blind_index("330106199001011234", "passport")
    d = blind_index("330106199001011235", "id_card")
    assert a == b
    assert a != c
    assert a != d


def test_mask_id_number():
    assert mask_id_number("330106199001011234") == "3301**********1234"
    assert mask_id_number("123456789") == "1234*6789"
    assert mask_id_number(None) is None


def test_mask_phone():
    assert mask_phone("13812345678") == "138****5678"
    assert mask_phone(None) is None


def test_missing_key_raises(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(AppError):
            encrypt("x")
    finally:
        get_settings.cache_clear()


def test_bad_key_length_raises(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("ENCRYPTION_KEY", base64.b64encode(b"short").decode())
    get_settings.cache_clear()
    try:
        with pytest.raises(AppError):
            encrypt("x")
    finally:
        get_settings.cache_clear()
