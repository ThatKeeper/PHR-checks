"""Fase 6 — cambio de contraseña, estado del sistema, límites de tamaño y de peticiones."""
import pytest

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, Api, login

NEW_PASSWORD = "otra-contraseña-segura-456"


# ------------------------------------------------------------------ cambio de contraseña
def test_change_password_closes_other_devices_but_keeps_this_one(make_client, admin):
    pc, phone = make_client(), make_client()
    api_pc = Api(pc, login(pc).json()["csrf_token"])
    login(phone)
    assert phone.get("/api/v1/auth/me").status_code == 200

    r = api_pc.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD})
    assert r.status_code == 200 and r.json() == {"revoked_other_sessions": 1}
    assert pc.get("/api/v1/auth/me").status_code == 200       # este dispositivo sigue abierto
    assert phone.get("/api/v1/auth/me").status_code == 401    # el otro se cerró

    fresh = make_client()
    assert login(fresh, password=ADMIN_PASSWORD).status_code == 401   # la anterior ya no sirve
    assert login(fresh, password=NEW_PASSWORD).status_code == 200


def test_change_password_requires_the_current_password(api, client):
    r = api.post("/auth/change-password", json={"current_password": "incorrecta-incorrecta", "new_password": NEW_PASSWORD})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "current_password"
    assert login(client, password=NEW_PASSWORD).status_code == 401    # no cambió nada
    assert "incorrecta" not in r.text.replace("La contraseña actual no es correcta.", "")  # no se repite lo escrito


def test_change_password_validates_the_new_one(api):
    short = api.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": "corta"})
    assert short.status_code == 422 and short.json()["error"]["details"][0]["field"] == "new_password"
    same = api.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": ADMIN_PASSWORD})
    assert same.status_code == 422 and same.json()["error"]["details"][0]["field"] == "new_password"


def test_failed_password_changes_trigger_the_same_lockout_as_login(api):
    for _ in range(5):
        api.post("/auth/change-password", json={"current_password": "mal-mal-mal-mal", "new_password": NEW_PASSWORD})
    blocked = api.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD})
    assert blocked.status_code == 429


def test_change_password_needs_session_and_csrf(api, client, make_client):
    assert client.post("/api/v1/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD}).status_code == 403
    anon = make_client()
    assert anon.post("/api/v1/auth/change-password", json={"current_password": "x", "new_password": "y"}).status_code in (401, 403)


def test_change_password_is_audited_without_secrets(api, db):
    from sqlalchemy import select

    from app.models import AuditLog

    api.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD})
    blob = " ".join(str(l.after_data) for l in db.scalars(select(AuditLog)))
    assert "password_changed" in blob and NEW_PASSWORD not in blob and ADMIN_PASSWORD not in blob


# ------------------------------------------------------------------ estado del sistema
def test_system_status_shape(api):
    s = api.get("/settings/system").json()
    assert s["database"]["ok"] is True and s["storage"]["ok"] is True
    assert s["app_version"] and s["environment"] == "test"
    assert s["backup"]["state"] == "not_configured"
    assert set(s) >= {"checked_at", "https"}


def test_system_status_requires_session(client):
    assert client.get("/api/v1/settings/system").status_code == 401


def test_system_status_reads_the_backup_record(api, tmp_path, monkeypatch):
    from app.core.config import get_settings

    (tmp_path / "last_backup.json").write_text('{"ok": true, "finished_at": "2099-01-01T00:00:00Z", "file": "phr-x.tar.enc", "size_bytes": 5, "encrypted": true, "kept": 4}')
    monkeypatch.setenv("STATUS_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        b = api.get("/settings/system").json()["backup"]
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert b["state"] == "ok" and b["encrypted"] is True and b["kept"] == 4


# ------------------------------------------------------------------ tamaño y límite de peticiones
def test_oversized_request_is_rejected_before_processing(api):
    r = api.c.post("/api/v1/transactions", content=b"x", headers={**api.h, "content-length": str(50 * 1024 * 1024), "content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


@pytest.fixture
def limited_app(monkeypatch):
    """Aplicación con límites bajos para probar el 429 (la suite normal los desactiva)."""
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_API_PER_MIN", "5")
    monkeypatch.setenv("RATE_LIMIT_UPLOAD_PER_MIN", "2")
    get_settings.cache_clear()
    app = create_app()
    try:
        with TestClient(app) as c:
            yield c
    finally:
        monkeypatch.undo()          # restaurar el entorno ANTES de vaciar la caché: si no, el resto de la suite
        get_settings.cache_clear()  # heredaría los límites bajos y fallaría con 429


def test_rate_limit_returns_429_with_retry_after_and_spares_health(limited_app):
    codes = [limited_app.get("/api/v1/clients").status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    blocked = limited_app.get("/api/v1/clients")
    assert blocked.json()["error"]["code"] == "rate_limited" and int(blocked.headers["retry-after"]) >= 1
    assert blocked.headers["x-content-type-options"] == "nosniff"          # también las respuestas tempranas llevan cabeceras
    assert limited_app.get("/api/v1/health").status_code == 200            # el healthcheck nunca se limita


def test_upload_has_its_own_stricter_limit(limited_app):
    codes = [limited_app.post("/api/v1/documents", params={"client_id": "x"}).status_code for _ in range(3)]
    assert codes[2] == 429 and codes[0] != 429


def test_responses_carry_isolation_headers(client):
    h = client.get("/api/v1/health").headers
    assert h["cross-origin-opener-policy"] == "same-origin" and h["cross-origin-resource-policy"] == "same-origin"
