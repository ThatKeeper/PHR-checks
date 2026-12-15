"""Roles de la oficina (v1.6): propietario, administrador, usuario y solo lectura."""
import re
import uuid

import pytest

from app.api.deps import READONLY_ALLOWED_WRITES
from tests.conftest import Api, login
from tests.integration.test_api_modules import SALE, mk_client

PASSWORD = "clave-larga-de-prueba-123"


def _person(api, make_client, email, role=None):
    """Crea una cuenta por el registro, la aprueba el propietario (con el rol pedido) y devuelve (Api, id)."""
    anon = make_client()
    assert anon.post("/api/v1/auth/register", json={"full_name": email.split("@")[0], "email": email, "password": PASSWORD}).status_code == 202
    uid = next(u["id"] for u in api.get("/users").json()["items"] if u["email"] == email)
    body = {"role": role} if role else None
    r = api.post(f"/users/{uid}/approve", json=body)
    assert r.status_code == 200, r.text
    c = make_client()
    res = login(c, email, PASSWORD)
    assert res.status_code == 200
    return Api(c, res.json()["csrf_token"]), uid


def test_readonly_sees_everything_but_cannot_change_anything(api, make_client):
    cid = mk_client(api)
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    ro, ro_id = _person(api, make_client, "lectura@oficina.do", role="readonly")
    assert ro.get("/auth/me").json()["user"]["role"] == "readonly"
    # Ve y descarga
    assert ro.get("/transactions", client_id=cid, type="sale").json()["total"] == 1
    assert ro.get("/taxes/607/check", client_id=cid).status_code == 200
    assert ro.get("/financial-statements/pdf", client_id=cid).status_code == 200
    # No escribe nada
    blocked = [
        ro.post("/transactions", json=SALE, client_id=cid),
        ro.patch(f"/transactions/{tx['id']}", json={"notes": "x"}, client_id=cid),
        ro.delete(f"/transactions/{tx['id']}", client_id=cid),
        ro.post("/clients", json=dict(legal_name="X", rnc="202020202", tax_regime="x", phone="1")),
        ro.post("/taxpayers", json={"rnc": "101541377", "name": "X"}),
        ro.put("/settings/tax", json={"itbis_default_rate": "18"}),
        ro.post("/voided-ncfs", json={"ncf": "B0100000001", "voucher_date": "2026-01-01", "void_type": "01"}, client_id=cid),
    ]
    for r in blocked:
        assert r.status_code == 403 and "solo lectura" in r.json()["error"]["message"], r.text
    # Su propia sesión y el escáner (no guarda nada) sí
    assert ro.post("/scanner/extract", json={"text": "NCF B0100000001"}, client_id=cid).status_code == 200
    assert ro.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "otra-clave-larga-456"}).status_code == 200


def test_readonly_allowlist_is_minimal():
    """Toda excepción a «solo lectura» debe ser explícita: sesión propia y escáner sin guardado."""
    allowed = {p.pattern for p in READONLY_ALLOWED_WRITES}
    assert allowed == {r"^/api/v1/auth/(logout|logout-all|change-password)$", r"^/api/v1/auth/sessions/[0-9a-fA-F-]{36}$",
                       r"^/api/v1/scanner/(extract|export|pdf-text)$"}


def test_admin_manages_users_but_not_the_owner_or_other_admins(api, make_client):
    admin, admin_id = _person(api, make_client, "admin@oficina.do", role="admin")
    other_admin, other_admin_id = _person(api, make_client, "admin2@oficina.do", role="admin")
    member, member_id = _person(api, make_client, "usuario@oficina.do")
    owner_id = next(u["id"] for u in api.get("/users").json()["items"] if u["role"] == "owner")

    listing = admin.get("/users").json()
    assert listing["can_manage"] is True and len(listing["items"]) == 4
    assert admin.put(f"/users/{member_id}/role", json={"role": "readonly"}).json()["role"] == "readonly"
    assert admin.put(f"/users/{member_id}/role", json={"role": "member"}).status_code == 200
    assert admin.put(f"/users/{member_id}/role", json={"role": "admin"}).status_code == 403      # solo el propietario
    assert admin.put(f"/users/{other_admin_id}/role", json={"role": "member"}).status_code == 403
    assert admin.put(f"/users/{owner_id}/role", json={"role": "member"}).status_code == 403
    assert admin.put(f"/users/{admin_id}/role", json={"role": "member"}).status_code == 403       # ni a sí mismo
    assert admin.put(f"/users/{member_id}/role", json={"role": "owner"}).status_code == 422
    assert admin.post(f"/users/{member_id}/deactivate").status_code == 200
    assert admin.post(f"/users/{owner_id}/deactivate").status_code == 403
    assert admin.post(f"/users/{other_admin_id}/deactivate").status_code == 403
    assert admin.put("/users/registration-settings", json={"enabled": True}).status_code == 200
    # El propietario sí nombra y quita administradores
    assert api.put(f"/users/{other_admin_id}/role", json={"role": "member"}).json()["role"] == "member"
    # Un usuario normal no gestiona a nadie
    assert member.get("/users").status_code in (401, 403)   # desactivado: su sesión ya no vale


def test_role_change_applies_immediately_and_approval_permission_follows_the_role(api, make_client):
    cid = mk_client(api)
    member, member_id = _person(api, make_client, "usuario@oficina.do")
    assert member.post("/transactions", json=SALE, client_id=cid).status_code == 201
    api.put(f"/users/{member_id}/approver", json={"can_approve": True})
    api.put(f"/users/{member_id}/role", json={"role": "readonly"})
    assert member.post("/transactions", json={**SALE, "ncf": "B0100000009"}, client_id=cid).status_code == 403   # sin volver a entrar
    u = next(x for x in api.get("/users").json()["items"] if x["id"] == member_id)
    assert u["role"] == "readonly" and u["can_approve"] is False
    assert api.put(f"/users/{member_id}/approver", json={"can_approve": True}).status_code == 403
    assert api.put(f"/users/{uuid.uuid4()}/role", json={"role": "member"}).status_code == 404


def test_only_the_owner_approves_as_admin(api, make_client):
    admin, _ = _person(api, make_client, "admin@oficina.do", role="admin")
    anon = make_client()
    anon.post("/api/v1/auth/register", json={"full_name": "Nuevo", "email": "nuevo@oficina.do", "password": PASSWORD})
    uid = next(u["id"] for u in admin.get("/users").json()["items"] if u["email"] == "nuevo@oficina.do")
    assert admin.post(f"/users/{uid}/approve", json={"role": "admin"}).status_code == 403
    assert admin.post(f"/users/{uid}/approve", json={"role": "readonly"}).json()["role"] == "readonly"
