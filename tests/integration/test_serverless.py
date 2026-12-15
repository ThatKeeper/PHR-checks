"""Despliegue sin disco permanente (Vercel): almacenamiento en la base de datos, URL de Neon, IP real y arranque."""
import uuid

import pytest

from app.core.config import Settings
from app.services.documents.storage import DatabaseStorage, StorageError
from tests.integration.test_api_documents import pdf_bytes, up

SECRET = "x" * 40


def test_database_storage_round_trip_and_client_tree():
    s = DatabaseStorage()
    client, other = uuid.uuid4(), uuid.uuid4()
    k1 = s.make_key(client_id=client, doc_id=uuid.uuid4(), extension="pdf", category_slug="facturas")
    k2 = s.make_key(client_id=other, doc_id=uuid.uuid4(), extension="pdf", category_slug=None)
    s.save(k1, b"uno"); s.save(k2, b"dos")
    assert s.read(k1) == b"uno" and s.exists(k1)
    s.delete_client_tree(client)
    assert not s.exists(k1) and s.read(k2) == b"dos"          # solo se borra el cliente indicado
    s.delete(k2)
    with pytest.raises(FileNotFoundError):
        s.read(k2)


@pytest.mark.parametrize("bad", ["../etc/passwd", "clients/x/../../a.pdf", "clients/%/2026/a/b.pdf"])
def test_database_storage_rejects_foreign_keys(bad):
    with pytest.raises(StorageError):
        DatabaseStorage().read(bad)


def test_documents_api_works_with_database_storage(api, monkeypatch):
    from app.api.v1.endpoints import documents as endpoint

    storage = DatabaseStorage()
    monkeypatch.setattr(endpoint, "get_storage", lambda: storage)
    cid = api.post("/clients", json=dict(legal_name="Nube SRL", rnc="303030303", tax_regime="x", phone="809")).json()["id"]
    data = pdf_bytes(2)
    doc = up(api, cid, "factura nube.pdf", data=data).json()["item"]
    r = api.get(f"/documents/{doc['id']}/download", client_id=cid)
    assert r.status_code == 200 and r.content == data and r.headers["content-disposition"].startswith("attachment")
    p = api.get(f"/documents/{doc['id']}/preview", client_id=cid, page=2)
    assert p.status_code == 200 and p.headers["x-total-pages"] == "2" and p.content[:4] == b"\x89PNG"
    assert api.delete(f"/documents/{doc['id']}", client_id=cid).status_code == 204
    assert api.get(f"/documents/{doc['id']}/download", client_id=cid).status_code == 404


@pytest.mark.parametrize("raw", ["postgres://u:p@h/db?sslmode=require", "postgresql://u:p@h/db?sslmode=require"])
def test_neon_urls_are_normalized_to_psycopg(raw):
    s = Settings(app_secret_key=SECRET, database_url=raw)
    assert s.database_url == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_vercel_switches_storage_and_migrations(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    local = Settings(app_secret_key=SECRET, database_url="sqlite://")
    assert local.effective_storage_backend == "file" and not local.should_auto_migrate
    monkeypatch.setenv("VERCEL", "1")
    cloud = Settings(app_secret_key=SECRET, database_url="sqlite://")
    assert cloud.serverless and cloud.effective_storage_backend == "database" and cloud.should_auto_migrate
    with pytest.raises(ValueError):
        Settings(app_secret_key=SECRET, database_url="sqlite://", storage_backend="s3")


def test_client_ip_comes_from_vercel_header_only_on_vercel(monkeypatch):
    from starlette.requests import Request

    from app.api.deps import get_client_ip
    from app.core.config import get_settings

    req = Request({"type": "http", "headers": [(b"x-real-ip", b"203.0.113.9")], "client": ("10.0.0.1", 1)})
    monkeypatch.delenv("VERCEL", raising=False); get_settings.cache_clear()
    assert get_client_ip(req) == "10.0.0.1"                    # en el servidor local la cabecera no se cree
    monkeypatch.setenv("VERCEL", "1"); get_settings.cache_clear()
    try:
        assert get_client_ip(req) == "203.0.113.9"
    finally:
        monkeypatch.delenv("VERCEL"); get_settings.cache_clear()


def test_bootstrap_admin_is_created_once_and_only_without_an_admin(monkeypatch, db):
    from sqlalchemy import func, select

    from app.core import bootstrap
    from app.core.config import get_settings
    from app.models import AdminUser

    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "dueno@nube.do")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "una-clave-muy-larga-123")
    get_settings.cache_clear()
    try:
        bootstrap._bootstrap_admin()
        bootstrap._bootstrap_admin()                              # la segunda vez no hace nada
        assert db.scalar(select(func.count()).select_from(AdminUser)) == 1
    finally:
        monkeypatch.undo(); get_settings.cache_clear()


def _run_bootstrap(monkeypatch, *, email, password, reset=False):
    from app.core import bootstrap
    from app.core.config import get_settings

    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", email)
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", password)
    if reset:
        monkeypatch.setenv("BOOTSTRAP_ADMIN_RESET", "true")
    get_settings.cache_clear()
    try:
        bootstrap._bootstrap_admin()
    finally:
        monkeypatch.delenv("BOOTSTRAP_ADMIN_EMAIL"); monkeypatch.delenv("BOOTSTRAP_ADMIN_PASSWORD")
        if reset:
            monkeypatch.delenv("BOOTSTRAP_ADMIN_RESET")
        get_settings.cache_clear()


def _login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_bootstrap_changed_later_is_ignored_without_reset(monkeypatch, client):
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="una-clave-muy-larga-123")
    _run_bootstrap(monkeypatch, email="otro@nube.do", password="otra-clave-muy-larga-456")
    assert _login(client, "otro@nube.do", "otra-clave-muy-larga-456").status_code == 401
    assert _login(client, "dueno@nube.do", "una-clave-muy-larga-123").status_code == 200


def test_bootstrap_reset_restores_owner_access(monkeypatch, client):
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="una-clave-muy-larga-123")
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="nueva-clave-muy-larga-789", reset=True)
    assert _login(client, "dueno@nube.do", "nueva-clave-muy-larga-789").status_code == 200
    _run_bootstrap(monkeypatch, email="nuevo@nube.do", password="nueva-clave-muy-larga-789", reset=True)
    r = _login(client, "nuevo@nube.do", "nueva-clave-muy-larga-789")
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"


def test_bootstrap_reset_is_idempotent_and_keeps_sessions(monkeypatch, client):
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="una-clave-muy-larga-123")
    assert _login(client, "dueno@nube.do", "una-clave-muy-larga-123").status_code == 200
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="una-clave-muy-larga-123", reset=True)
    assert client.get("/api/v1/auth/me").status_code == 200


def test_pending_only_database_promotes_bootstrap_account(monkeypatch, client, db):
    from app.models import AdminUser
    from app.core.security import hash_password

    db.add(AdminUser(email="dueno@nube.do", full_name="Dueño", password_hash=hash_password("otra-cosa-larga-000"),
                     role="member", status="pending", is_active=False))
    db.commit()
    _run_bootstrap(monkeypatch, email="dueno@nube.do", password="una-clave-muy-larga-123")
    r = _login(client, "dueno@nube.do", "una-clave-muy-larga-123")
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"


def test_full_app_refuses_to_run_on_vercel_only_when_cloud_database_is_disabled(monkeypatch):
    """Por defecto la app corre en Vercel como siempre. Con ALLOW_CLOUD_DATABASE=false (modo pasarela) no arranca allí."""
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("VERCEL", "1"); monkeypatch.setenv("AUTO_MIGRATE", "false"); get_settings.cache_clear()
    try:
        assert TestClient(create_app()).get("/api/v1/health").status_code != 503
        monkeypatch.setenv("ALLOW_CLOUD_DATABASE", "false"); get_settings.cache_clear()
        r = TestClient(create_app()).get("/login")
        assert r.status_code == 503 and "vercel-gateway" in r.text
    finally:
        monkeypatch.delenv("VERCEL"); monkeypatch.delenv("ALLOW_CLOUD_DATABASE", raising=False)
        monkeypatch.delenv("AUTO_MIGRATE", raising=False); get_settings.cache_clear()
