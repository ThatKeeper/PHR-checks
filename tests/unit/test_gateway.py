"""Pasarela Vercel → PC (v1.6): solo se confía en las cabeceras de la pasarela si traen la clave compartida."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import get_settings

SECRET = "s" * 40


@pytest.fixture
def gateway(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "gateway_secret", SECRET)
    monkeypatch.setattr(settings, "gateway_only_hosts", "mi-pc.tail1234.ts.net")
    return settings


def _headers(secret=SECRET, **extra):
    return {"x-phr-gateway": secret, "x-phr-client-ip": "203.0.113.7", "x-phr-forwarded-host": "phr-consultas.vercel.app", **extra}


def test_direct_access_to_the_tunnel_is_refused(gateway, client):
    r = client.get("/api/v1/health", headers={"host": "mi-pc.tail1234.ts.net"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "gateway_only"
    r = client.get("/api/v1/health", headers={"host": "mi-pc.tail1234.ts.net", **_headers(secret="x" * 40)})
    assert r.status_code == 403
    assert client.get("/api/v1/health", headers={"host": "mi-pc.tail1234.ts.net", **_headers()}).status_code == 200
    assert client.get("/api/v1/health").status_code == 200          # en la red local (otra dirección) sigue funcionando


def test_client_ip_and_origin_are_trusted_only_with_the_secret(gateway):
    from starlette.requests import Request

    from app.api.deps import get_client_ip, verify_origin
    from app.core.errors import Forbidden

    def req(headers):
        scope = {"type": "http", "method": "POST", "path": "/", "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                 "client": ("10.0.0.2", 1234), "server": ("mi-pc.tail1234.ts.net", 443), "scheme": "http", "query_string": b""}
        return Request(scope)

    good = req({"host": "mi-pc.tail1234.ts.net", "origin": "https://phr-consultas.vercel.app", **_headers()})
    assert get_client_ip(good) == "203.0.113.7"
    verify_origin(good)                                            # el Origin de Vercel es válido vía pasarela
    forged = req({"host": "mi-pc.tail1234.ts.net", "origin": "https://phr-consultas.vercel.app", **_headers(secret="y" * 40)})
    assert get_client_ip(forged) == "10.0.0.2"
    with pytest.raises(Forbidden):
        verify_origin(forged)


def test_settings_require_a_long_gateway_secret(monkeypatch):
    from app.core.config import Settings

    with pytest.raises(ValueError):
        Settings(gateway_secret="corta")
    with pytest.raises(ValueError):
        Settings(gateway_only_hosts="a.ts.net")


def test_daily_drive_backup_is_due_once_per_day_after_the_hour():
    from app.services.gdrive.scheduler import _due

    tz = timezone(timedelta(hours=-4))
    now = datetime(2026, 12, 15, 3, 0, tzinfo=tz)
    assert _due({}, 2, now) is True
    assert _due({}, 4, now) is False                                                     # todavía no es la hora
    assert _due({"last_backup": {"ok": True, "at": "2026-12-15T06:30:00+00:00"}}, 2, now) is False   # ya hay copia hoy
    assert _due({"last_backup": {"ok": True, "at": "2026-12-14T06:30:00+00:00"}}, 2, now) is True
    assert _due({"last_backup": {"ok": False, "at": "2026-12-15T06:30:00+00:00"}}, 2, now) is True   # la de hoy falló


def test_https_is_forced_when_required(monkeypatch, client):
    settings = get_settings()
    monkeypatch.setattr(settings, "force_https", True)
    r = client.get("/login", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"].startswith("https://")
    assert client.post("/api/v1/auth/login", json={}).status_code == 403            # la API no acepta HTTP
    assert client.get("/api/v1/health").status_code == 200                         # el healthcheck interno sí
    ok = client.get("/login", headers={"x-forwarded-proto": "https"})               # tras Vercel/Caddy
    assert ok.status_code == 200 and "preload" in ok.headers["strict-transport-security"]
    assert "upgrade-insecure-requests" in ok.headers["content-security-policy"]
    monkeypatch.setattr(settings, "force_https", False)
    plain = client.get("/login")
    assert plain.status_code == 200 and "upgrade-insecure-requests" not in plain.headers["content-security-policy"]


def test_https_required_defaults():
    from app.core.config import Settings

    base = dict(app_secret_key="x" * 40, database_url="sqlite://")
    assert Settings(**base).https_required is False
    assert Settings(**base, app_env="production", session_cookie_secure=True, allowed_origins="https://a.b").https_required is True
    assert Settings(**base, app_env="production", lan_mode=True).https_required is False
