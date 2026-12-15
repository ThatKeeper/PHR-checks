"""Registro con aprobación: la cuenta nueva no entra hasta que el propietario (o el aprobador configurado) la aprueba."""
import re

import pytest

from app.services import mailer
from tests.conftest import ADMIN_EMAIL, login

NEW = {"full_name": "Ana Pérez", "email": "ana@oficina.do", "password": "clave-de-ana-12345"}


@pytest.fixture
def outbox(monkeypatch):
    box = []
    monkeypatch.setattr(mailer, "outbox", box)
    monkeypatch.setenv("APP_PUBLIC_URL", "https://phr.ejemplo.do")
    from app.core.config import get_settings
    get_settings.cache_clear()
    yield box
    monkeypatch.undo(); get_settings.cache_clear()


def _token(msg) -> str:
    body = msg.get_body(("plain",)).get_content()
    return re.search(r"/aprobar\?t=([\w-]+)", body).group(1)


def test_full_flow_pending_then_approved_by_email_link(client, admin, outbox):
    r = client.post("/api/v1/auth/register", json=NEW)
    assert r.status_code == 202
    assert len(outbox) == 1 and outbox[0]["To"] == ADMIN_EMAIL           # por defecto, al propietario
    link_body = outbox[0].get_body(("plain",)).get_content()
    assert "https://phr.ejemplo.do/aprobar?t=" in link_body               # dirección pública, no la cabecera Host

    pending = login(client, NEW["email"], NEW["password"])
    assert pending.status_code == 403 and pending.json()["error"]["code"] == "account_pending"

    token = _token(outbox[0])
    info = client.post("/api/v1/auth/registrations/lookup", json={"token": token}).json()
    assert info["email"] == NEW["email"] and info["full_name"] == "Ana Pérez"
    d = client.post("/api/v1/auth/registrations/decide", json={"token": token, "approve": True})
    assert d.status_code == 200 and d.json()["status"] == "active"
    assert outbox[-1]["To"] == NEW["email"] and "aprobada" in outbox[-1]["Subject"]

    assert client.post("/api/v1/auth/registrations/decide", json={"token": token, "approve": False}).status_code == 404  # un solo uso
    ok = login(client, NEW["email"], NEW["password"])
    assert ok.status_code == 200 and ok.json()["user"]["role"] == "member"


def test_rejected_by_link_cannot_log_in(client, admin, outbox):
    client.post("/api/v1/auth/register", json=NEW)
    client.post("/api/v1/auth/registrations/decide", json={"token": _token(outbox[0]), "approve": False})
    r = login(client, NEW["email"], NEW["password"])
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_rejected"


def test_duplicate_email_gets_the_same_answer_and_no_email(client, admin, outbox):
    a = client.post("/api/v1/auth/register", json={**NEW, "email": ADMIN_EMAIL})
    assert a.status_code == 202 and a.json() == client.post("/api/v1/auth/register", json=NEW).json()
    assert len(outbox) == 1                                               # solo la solicitud real envía correo


def test_wrong_password_on_pending_account_is_a_normal_failure(client, admin, outbox):
    client.post("/api/v1/auth/register", json=NEW)
    r = login(client, NEW["email"], "otra-clave-cualquiera")
    assert r.status_code == 401                                           # no revela que la cuenta existe


def test_validation_and_rate_limit(client, admin, outbox):
    bad = client.post("/api/v1/auth/register", json={**NEW, "password": "corta"})
    assert bad.status_code == 422 and bad.json()["error"]["details"][0]["field"] == "password"
    codes = [client.post("/api/v1/auth/register", json={**NEW, "email": f"p{i}@x.do"}).status_code for i in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429


def test_owner_manages_settings_users_and_approver_email(api, client, admin, outbox):
    s = api.put("/users/registration-settings", json={"enabled": True, "approver_email": "socio@oficina.do"})
    assert s.status_code == 200 and s.json()["effective_approver_email"] == "socio@oficina.do"
    client.post("/api/v1/auth/register", json=NEW)
    assert outbox[-1]["To"] == "socio@oficina.do"                         # el correo configurado recibe la solicitud

    users = api.get("/users").json()["items"]
    ana = next(u for u in users if u["email"] == NEW["email"])
    assert ana["status"] == "pending" and users[0]["email"] == NEW["email"]   # las pendientes primero
    assert api.post(f"/users/{ana['id']}/approve").json()["status"] == "active"
    assert api.post(f"/users/{ana['id']}/deactivate").json()["is_active"] is False
    assert login(client, NEW["email"], NEW["password"]).status_code == 401
    owner_id = next(u["id"] for u in users if u["role"] == "owner")
    assert api.post(f"/users/{owner_id}/deactivate").status_code == 403

    api.put("/users/registration-settings", json={"enabled": False, "approver_email": None})
    assert client.post("/api/v1/auth/register", json={**NEW, "email": "otro@x.do"}).status_code == 403


def test_members_cannot_manage_users(make_client, admin, api, outbox):
    anon = make_client()
    anon.post("/api/v1/auth/register", json=NEW)
    anon.post("/api/v1/auth/registrations/decide", json={"token": _token(outbox[0]), "approve": True})
    member = make_client()
    r = login(member, NEW["email"], NEW["password"])
    h = {"X-CSRF-Token": r.json()["csrf_token"]}
    assert member.get("/api/v1/users").status_code == 403
    assert member.put("/api/v1/users/registration-settings", json={"enabled": True}, headers=h).status_code == 403
    assert member.get("/api/v1/clients").status_code == 200               # pero trabaja con los clientes de la oficina


def test_mail_failure_does_not_block_the_request(client, admin, monkeypatch):
    monkeypatch.setattr(mailer, "outbox", None)                            # sin SMTP configurado: no se envía nada
    assert client.post("/api/v1/auth/register", json=NEW).status_code == 202


def test_bad_or_expired_tokens(client, admin):
    assert client.post("/api/v1/auth/registrations/lookup", json={"token": "x" * 43}).status_code == 404


def test_owner_delegates_approval_to_chosen_members(make_client, admin, api, outbox):
    """v1.6: el propietario elige qué miembros pueden aprobar; esos miembros ven y deciden solo las solicitudes."""
    anon = make_client()
    anon.post("/api/v1/auth/register", json=NEW)
    anon.post("/api/v1/auth/registrations/decide", json={"token": _token(outbox[0]), "approve": True})
    member = make_client()
    r = login(member, NEW["email"], NEW["password"])
    assert r.json()["user"]["can_approve"] is False
    h = {"X-CSRF-Token": r.json()["csrf_token"]}
    member_id = next(u["id"] for u in api.get("/users").json()["items"] if u["email"] == NEW["email"])

    assert member.put(f"/api/v1/users/{member_id}/approver", json={"can_approve": True}, headers=h).status_code == 403  # no se lo da a sí mismo
    assert api.put(f"/users/{member_id}/approver", json={"can_approve": True}).json()["can_approve"] is True
    owner_id = next(u["id"] for u in api.get("/users").json()["items"] if u["role"] == "owner")
    assert api.put(f"/users/{owner_id}/approver", json={"can_approve": False}).status_code == 403

    third = {"full_name": "Tercera Persona", "email": "tercera@ejemplo.com", "password": "clave-larga-de-tercera-1"}
    anon.post("/api/v1/auth/register", json=third)
    listing = member.get("/api/v1/users").json()
    assert listing["can_manage"] is False and [u["email"] for u in listing["items"]] == [third["email"]]   # solo pendientes
    pending_id = listing["items"][0]["id"]
    assert member.post(f"/api/v1/users/{pending_id}/approve", headers=h).status_code == 200
    assert member.post(f"/api/v1/users/{owner_id}/deactivate", headers=h).status_code == 403             # no administra cuentas
    assert member.put("/api/v1/users/registration-settings", json={"enabled": False}, headers=h).status_code == 403

    api.put(f"/users/{member_id}/approver", json={"can_approve": False})
    assert member.get("/api/v1/users").status_code == 403


def test_sole_owner_switch_keeps_the_previous_owner_as_member(admin, db):
    from app.models import AdminUser
    from app.services import auth as auth_service
    from app.services import registration

    auth_service.ensure_owner(db, email="phrconsultas@gmail.com", password="clave-de-la-oficina-123")
    assert registration.make_sole_owner(db, email="phrconsultas@gmail.com") == [ADMIN_EMAIL]
    db.expire_all()
    roles = {u.email: (u.role, u.is_active) for u in db.query(AdminUser)}
    assert roles == {"phrconsultas@gmail.com": ("owner", True), ADMIN_EMAIL: ("member", True)}
    with pytest.raises(ValueError):
        registration.make_sole_owner(db, email="nadie@ejemplo.com")
