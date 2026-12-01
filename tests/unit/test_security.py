import uuid

import pytest

from app.core import security
from app.core.sessions import device_label_from_ua


def test_hash_is_argon2id_and_verifies():
    h = security.hash_password("una-contraseña-larga-1")
    assert h.startswith("$argon2id$")
    assert security.verify_password(h, "una-contraseña-larga-1")
    assert not security.verify_password(h, "otra")


def test_verify_with_invalid_hash_is_false():
    assert security.verify_password("no-es-un-hash", "x") is False


def test_password_policy_and_email():
    with pytest.raises(ValueError):
        security.validate_password_strength("corta")
    security.validate_password_strength("x" * 12)
    assert security.validate_email("  Admin@PHR.local ") == "admin@phr.local"
    with pytest.raises(ValueError):
        security.validate_email("no-es-correo")


def test_token_hash_is_not_the_token():
    token = security.generate_session_token()
    assert len(token) >= 40
    assert security.hash_token(token) != token
    assert len(security.hash_token(token)) == 64
    assert security.generate_session_token() != token


def test_csrf_is_bound_to_session():
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    t1 = security.csrf_token_for(s1)
    assert security.verify_csrf(s1, t1)
    assert not security.verify_csrf(s2, t1)
    assert not security.verify_csrf(s1, None)
    assert not security.verify_csrf(s1, "falso")


def test_device_label():
    ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile Safari/604.1"
    assert device_label_from_ua(ua) == "Safari en iPhone"
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36 Edg/120.0"
    assert device_label_from_ua(ua) == "Edge en Windows"
    assert device_label_from_ua(None) == "Dispositivo desconocido"
