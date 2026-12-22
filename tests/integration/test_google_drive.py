"""Google Drive: conexión OAuth, documentos en Drive, traslado de los existentes y copias de seguridad.

Google se simula con un httpx.MockTransport (FakeGoogle): no hay llamadas reales a Internet."""
import json
import re
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import AppSetting, Client, Document, DocumentFile, DriveFile
from app.services.gdrive import client as gclient
from tests.conftest import Api, login
from tests.integration.test_api_documents import up
from tests.integration.test_api_modules import mk_client
from tests.unit.test_documents_core import pdf_bytes

FOLDER = "application/vnd.google-apps.folder"


class FakeGoogle:
    """Lo justo de OAuth y Drive v3 para la aplicación: archivos en memoria con carpetas, metadatos y contenido."""

    def __init__(self, email="dueno@gmail.com"):
        self.email = email
        self.files: dict[str, dict] = {}
        self.n = 0
        self.refresh_calls = 0

    def _id(self):
        self.n += 1
        return f"f{self.n}"

    def children(self, parent):
        return [f for f in self.files.values() if parent in f.get("parents", [])]

    def path_of(self, fid):
        parts = []
        while fid in self.files:
            parts.append(self.files[fid]["name"])
            parents = self.files[fid].get("parents") or []
            fid = parents[0] if parents else None
        return "/".join(reversed(parts))

    def _delete(self, fid):
        for child in self.children(fid):
            self._delete(child["id"])
        self.files.pop(fid, None)

    def handler(self, request: httpx.Request) -> httpx.Response:
        url, method = request.url, request.method
        if url.host == "oauth2.googleapis.com":
            if url.path == "/revoke":
                return httpx.Response(200)
            form = parse_qs(request.content.decode())
            if form["grant_type"][0] == "authorization_code":
                if form["code"][0] != "codigo-bueno":
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad code"})
                return httpx.Response(200, json={"access_token": "acc-1", "expires_in": 3600, "refresh_token": "ref-1"})
            self.refresh_calls += 1
            return httpx.Response(200, json={"access_token": f"acc-r{self.refresh_calls}", "expires_in": 3600})
        assert request.headers["authorization"].startswith("Bearer acc-")
        path = url.path
        if path == "/drive/v3/about":
            return httpx.Response(200, json={"user": {"emailAddress": self.email, "displayName": "Dueño"},
                                              "storageQuota": {"limit": str(15 * 2**30), "usage": "1024"}})
        if path == "/upload/drive/v3/files" and method == "POST":
            boundary = request.headers["content-type"].split("boundary=")[1]
            parts = request.content.split(f"--{boundary}".encode())
            meta = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n"))
            data = parts[2].split(b"\r\n\r\n", 1)[1][:-2]
            fid = self._id()
            self.files[fid] = {"id": fid, **meta, "data": data, "size": str(len(data)), "createdTime": f"2026-12-13T00:00:{self.n:02d}Z", "trashed": False}
            return httpx.Response(200, json={"id": fid, "name": meta["name"], "size": str(len(data))})
        if path == "/drive/v3/files" and method == "POST":
            meta = json.loads(request.content)
            fid = self._id()
            self.files[fid] = {"id": fid, **meta, "trashed": False, "createdTime": f"2026-12-13T00:00:{self.n:02d}Z"}
            return httpx.Response(200, json={"id": fid})
        if path == "/drive/v3/files" and method == "GET":
            q = url.params["q"]
            parent = re.search(r"'([^']+)' in parents", q).group(1)
            found = [f for f in self.children(parent) if not f.get("trashed")]
            if m := re.search(r"name = '((?:[^'\\]|\\.)*)'", q):
                found = [f for f in found if f["name"] == m.group(1).replace("\\'", "'")]
            if "mimeType = " in q:
                found = [f for f in found if f.get("mimeType") == FOLDER]
            if m := re.search(r"name contains '([^']+)'", q):
                found = [f for f in found if m.group(1) in f["name"]]
            out = [{k: v for k, v in f.items() if k != "data"} for f in found]
            return httpx.Response(200, json={"files": out})
        m = re.fullmatch(r"/drive/v3/files/([^/]+)", path)
        if m:
            fid = m.group(1)
            f = self.files.get(fid)
            if f is None:
                return httpx.Response(404, json={"error": {"code": 404, "message": "File not found", "errors": [{"reason": "notFound"}]}})
            if method == "DELETE":
                self._delete(fid)
                return httpx.Response(204)
            if method == "PATCH":
                f.update(json.loads(request.content))
                return httpx.Response(200, json={"id": fid})
            if url.params.get("alt") == "media":
                return httpx.Response(200, content=f["data"])
            return httpx.Response(200, json={k: v for k, v in f.items() if k != "data"})
        return httpx.Response(500, json={"error": {"message": f"Ruta no simulada: {method} {path}"}})


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(gclient, "transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(gclient, "_tokens", {})
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id-de-prueba.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secreto-de-prueba")
    monkeypatch.setenv("CRON_SECRET", "cron-secreto-de-prueba")
    monkeypatch.delenv("BACKUP_PASSPHRASE", raising=False)
    get_settings.cache_clear()
    yield fake
    monkeypatch.undo()
    get_settings.cache_clear()


def connect(api) -> httpx.Response:
    r = api.post("/drive/connect")
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["url"])
    params = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and params["scope"] == [gclient.SCOPE] and params["access_type"] == ["offline"]
    return api.c.get("/api/v1/drive/oauth/callback", params={"code": "codigo-bueno", "state": params["state"][0]}, follow_redirects=False)


@pytest.fixture
def connected(api, google):
    r = connect(api)
    assert r.status_code == 303 and r.headers["location"] == "/?drive=connected#/configuracion"
    return google


# ------------------------------------------------------------------ conexión
def test_connect_stores_the_token_encrypted_and_creates_the_folder(api, connected, db):
    status = api.get("/drive/status").json()
    assert status["connected"] and status["email"] == "dueno@gmail.com" and status["folder_name"] == "PHR Consultas"
    assert status["quota"]["limit"] == 15 * 2**30 and status["redirect_uri"].endswith("/api/v1/drive/oauth/callback")
    stored = db.scalar(select(AppSetting).where(AppSetting.key == "google_drive")).value
    assert "ref-1" not in json.dumps(stored)                       # nunca en claro
    assert connected.files[stored["root_folder_id"]]["name"] == "PHR Consultas"


def test_callback_rejects_a_state_from_another_session(api, google, make_client, admin):
    r = api.post("/drive/connect")
    state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
    other = make_client()
    login(other)
    back = other.get("/api/v1/drive/oauth/callback", params={"code": "codigo-bueno", "state": state}, follow_redirects=False)
    assert back.status_code == 303 and "drive=error" in back.headers["location"]
    assert not api.get("/drive/status").json()["connected"]


def test_callback_rejects_a_tampered_state_and_a_cancelled_consent(api, google):
    r = api.c.get("/api/v1/drive/oauth/callback", params={"code": "codigo-bueno", "state": "abc.def"}, follow_redirects=False)
    assert "drive=error" in r.headers["location"]
    r = api.c.get("/api/v1/drive/oauth/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert "drive=cancelled" in r.headers["location"]


def test_only_the_owner_can_configure_drive(api, connected, make_client, db):
    from app.core.security import hash_password
    from app.models import AdminUser

    db.add(AdminUser(email="miembro@phr.test", password_hash=hash_password("clave-de-miembro-123"), role="member", status="active", is_active=True))
    db.commit()
    member_client = make_client()
    m = Api(member_client, login(member_client, "miembro@phr.test", "clave-de-miembro-123").json()["csrf_token"])
    assert m.post("/drive/connect").status_code == 403
    assert m.post("/drive/backups").status_code == 403
    assert m.post("/drive/disconnect").status_code == 403
    status = m.get("/drive/status").json()
    assert status["connected"] and "quota" not in status and "redirect_uri" not in status


# ------------------------------------------------------------------ documentos
def test_new_documents_go_to_drive_in_readable_folders(api, connected, db):
    cid = mk_client(api)
    r = up(api, cid, name="factura enero.pdf")
    assert r.status_code == 201, r.text
    item = r.json()["item"]
    assert item["drive_url"].startswith("https://drive.google.com/file/d/")
    doc = db.get(Document, uuid.UUID(item["id"]))
    key = doc.storage_key
    mapped = db.get(DriveFile, key)
    client = db.get(Client, uuid.UUID(cid))
    path = connected.path_of(mapped.file_id)
    assert path.startswith(f"PHR Consultas/Clientes/{client.legal_name} ({client.rnc})/") and path.endswith("/factura enero.pdf")
    assert db.scalar(select(func.count()).select_from(DocumentFile)) == 0      # nada en la base de datos
    dl = api.get(f"/documents/{item['id']}/download", client_id=cid)
    assert dl.status_code == 200 and dl.content == connected.files[mapped.file_id]["data"]
    listed = api.get("/documents", client_id=cid).json()["items"][0]
    assert listed["drive_url"] == item["drive_url"]

    assert api.delete(f"/documents/{item['id']}", client_id=cid).status_code == 204
    assert mapped.file_id not in connected.files
    db.expire_all()
    assert db.get(DriveFile, key) is None


def test_existing_documents_are_moved_to_drive(api, google, db):
    cid = mk_client(api)
    item = up(api, cid).json()["item"]                         # antes de conectar: en el disco del servidor
    assert item["drive_url"] is None
    r = connect(api)
    assert "drive=connected" in r.headers["location"]
    assert api.get("/drive/status").json()["pending_documents"] == 1
    moved = api.post("/drive/migrate").json()
    assert moved == {"moved": 1, "missing": 0, "remaining": 0}
    from app.services.documents.storage import get_base_storage

    doc = db.get(Document, uuid.UUID(item["id"]))
    assert not get_base_storage().exists(doc.storage_key)       # se liberó el espacio original
    dl = api.get(f"/documents/{item['id']}/download", client_id=cid)
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF")


def test_documents_in_drive_need_the_connection(api, connected):
    cid = mk_client(api)
    item = up(api, cid).json()["item"]
    assert api.post("/drive/disconnect").status_code == 204
    r = api.get(f"/documents/{item['id']}/download", client_id=cid)
    assert r.status_code == 503 and "Google Drive" in r.json()["error"]["message"]
    up_again = up(api, cid, name="otro.pdf", data=pdf_bytes(pages=2))
    assert up_again.status_code == 201 and up_again.json()["item"]["drive_url"] is None   # sin Drive: almacenamiento propio


def test_rename_folder_and_full_drive(api, connected, db):
    assert api.put("/drive/folder", json={"folder_name": "Contabilidad 2027"}).json()["folder_name"] == "Contabilidad 2027"
    root = db.scalar(select(AppSetting).where(AppSetting.key == "google_drive")).value["root_folder_id"]
    assert connected.files[root]["name"] == "Contabilidad 2027"


# ------------------------------------------------------------------ copias de seguridad
def test_backup_restore_round_trip_keeps_the_drive_connection(api, connected, make_client):
    cid = mk_client(api)
    made = api.post("/drive/backups")
    assert made.status_code == 201, made.text
    info = made.json()
    assert info["ok"] and not info["encrypted"] and info["name"].startswith("phr-copia-")
    assert connected.path_of(info["file_id"]).startswith("PHR Consultas/Copias de seguridad/")
    listed = api.get("/drive/backups").json()["items"]
    assert [b["id"] for b in listed] == [info["file_id"]]

    # Cambios después de la copia: un cliente nuevo y el original renombrado
    api.patch(f"/clients/{cid}", json={"legal_name": "Nombre cambiado SRL"})
    mk_client(api, name="Cliente posterior SRL", rnc="130000099")
    assert api.post(f"/drive/backups/{info['file_id']}/restore", json={"confirm": "no"}).status_code == 422
    r = api.post(f"/drive/backups/{info['file_id']}/restore", json={"confirm": "RESTAURAR"})
    assert r.status_code == 200, r.text

    again = make_client()                                           # la restauración cierra las sesiones
    fresh = Api(again, login(again).json()["csrf_token"])
    names = [c["legal_name"] for c in fresh.get("/clients").json()["items"]]
    assert "Cliente posterior SRL" not in names and "Nombre cambiado SRL" not in names
    assert fresh.get("/drive/status").json()["connected"]           # la conexión con Drive se conserva


def test_backups_are_encrypted_with_the_passphrase_and_pruned(api, connected, monkeypatch):
    monkeypatch.setenv("BACKUP_PASSPHRASE", "una frase larga para las copias")
    monkeypatch.setenv("BACKUP_KEEP", "2")
    get_settings.cache_clear()
    ids = [api.post("/drive/backups").json()["file_id"] for _ in range(3)]
    data = connected.files[ids[-1]]["data"]
    assert data.startswith(b"PHRBK1") and b"legal_name" not in data
    assert ids[0] not in connected.files and len(api.get("/drive/backups").json()["items"]) == 2
    dl = api.get(f"/drive/backups/{ids[-1]}/download")
    assert dl.status_code == 200 and dl.content == data

    from app.services.gdrive import backup
    assert backup.unpack(data)["format"] == "phr-contable-backup"
    monkeypatch.setenv("BACKUP_PASSPHRASE", "otra frase distinta")
    get_settings.cache_clear()
    r = api.post(f"/drive/backups/{ids[-1]}/restore", json={"confirm": "RESTAURAR"})
    assert r.status_code == 422 and "no coincide" in r.json()["error"]["details"][0]["message"]


def test_backup_download_only_serves_backups(api, connected):
    cid = mk_client(api)
    item = up(api, cid).json()["item"]
    file_id = item["drive_url"].split("/d/")[1].split("/")[0]
    assert api.get(f"/drive/backups/{file_id}/download").status_code == 404


def test_cron_needs_the_secret_and_records_the_backup(api, connected, client):
    assert client.get("/api/v1/drive/backup/cron").status_code == 401
    assert client.get("/api/v1/drive/backup/cron", headers={"Authorization": "Bearer otra"}).status_code == 401
    r = client.get("/api/v1/drive/backup/cron", headers={"Authorization": "Bearer cron-secreto-de-prueba"})
    assert r.status_code == 200 and r.json()["origin"] == "cron"
    status = api.get("/drive/status").json()
    assert status["last_backup"]["ok"] and status["cron_configured"]
    system = api.get("/settings/system").json()
    assert system["backup"]["state"] == "ok" and "Google Drive" in system["backup"]["message"]


def test_status_without_google_credentials(api):
    status = api.get("/drive/status").json()
    assert status == {**status, "configured": False, "connected": False}
    assert api.post("/drive/connect").status_code == 503


def test_backup_from_the_previous_version_restores_into_v16(api, db):
    """Las copias de la v1.5 (revisión 0006, p. ej. las hechas en Vercel/Neon) entran en la v1.6 (0007)."""
    from app.models import Transaction
    from app.services.gdrive import backup

    assert backup.revision_compatible("0006", "0007") and not backup.revision_compatible("0007", "0006")
    assert not backup.revision_compatible("0005", "0007") and backup.revision_compatible("0008", "0009") and backup.revision_compatible("0010", "0011")
    cid = api.post("/clients", json=dict(legal_name="Vieja SRL", rnc="404040404", tax_regime="x", phone="809")).json()["id"]
    api.post("/transactions", json=dict(type="expense", transaction_date="2026-02-10", ncf="B0100000001",
                                        third_party_name="P", taxable_amount="100.00"), client_id=cid)
    payload = backup.dump(db)
    block = payload["tables"]["transactions"]          # simula una copia sin las columnas nuevas de la v1.6
    keep = [i for i, c in enumerate(block["columns"]) if c not in ("purchase_class", "services_amount", "legal_tip")]
    block["columns"] = [block["columns"][i] for i in keep]
    block["rows"] = [[row[i] for i in keep] for row in block["rows"]]
    for name in ("taxpayers", "voided_ncfs"):
        payload["tables"].pop(name, None)
    payload["revision"] = "0006"
    backup.restore(db, payload, actor_id=None, ip=None)
    tx = db.query(Transaction).one()
    assert tx.purchase_class is None and tx.services_amount == 0 and tx.legal_tip == 0 and tx.ncf == "B0100000001"


def test_without_drive_files_never_go_to_the_cloud_database(api, db, monkeypatch):
    """v1.6: en Vercel (almacenamiento = base de datos) un archivo sin Drive conectado se rechaza; no ocupa la base."""
    cid = mk_client(api)
    monkeypatch.setenv("FILES_REQUIRE_DRIVE", "true"); get_settings.cache_clear()
    try:
        status = api.get("/documents/storage").json()
        assert status == {"drive_connected": False, "drive_required": True, "can_upload": False}
        r = up(api, cid, name="factura.pdf")
        assert r.status_code == 409 and r.json()["error"]["code"] == "drive_required"
        assert db.scalar(select(func.count()).select_from(Document)) == 0
        assert db.scalar(select(func.count()).select_from(DocumentFile)) == 0
    finally:
        monkeypatch.delenv("FILES_REQUIRE_DRIVE"); get_settings.cache_clear()


def test_files_require_drive_is_automatic_on_vercel(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("FILES_REQUIRE_DRIVE", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert Settings(app_secret_key="x" * 40, database_url="sqlite://").files_require_drive is True
    monkeypatch.delenv("VERCEL")
    assert Settings(app_secret_key="x" * 40, database_url="sqlite://").files_require_drive is False
