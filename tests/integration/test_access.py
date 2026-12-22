"""v1.9: roles personalizados, permisos, acceso por cliente y perfil propio."""
import io
import uuid

import pytest
from PIL import Image

from tests.integration.test_api_modules import SALE, mk_client
from tests.integration.test_roles import _person



@pytest.fixture
def two(api):
    return mk_client(api), mk_client(api, "Empresa B", "202020202")


def role(api, **over):
    body = {"name": "Asistente", "permissions": ["export"], "client_access": "none", "clients": {}, **over}
    r = api.post("/roles", json=body)
    assert r.status_code == 201, r.text
    return r.json()["key"]


def names(person):
    return [(c["legal_name"], c["access"]) for c in person.get("/clients").json()["items"]]


def test_custom_role_sees_reads_or_writes_each_client(api, make_client, two):
    a, b = two
    c = mk_client(api, "Empresa C", "303030303")
    key = role(api, clients={a: "read", b: "write"})
    person, uid = _person(api, make_client, "asistente@oficina.do", role=key)
    me = person.get("/auth/me").json()["user"]
    assert me["role"] == "custom" and me["role_name"] == "Asistente" and me["permissions"] == ["export"] and not me["view_only"]
    assert names(person) == [("Empresa A", "read"), ("Empresa B", "write")]
    # A: solo ver
    assert person.get("/transactions", client_id=a, type="sale").status_code == 200
    r = person.post("/transactions", json=SALE, client_id=a)
    assert r.status_code == 403 and "solo lectura" in r.json()["error"]["message"]
    # B: modificar, pero sin el permiso de eliminar
    tx = person.post("/transactions", json=SALE, client_id=b)
    assert tx.status_code == 201
    r = person.delete(f"/transactions/{tx.json()['item']['id']}", client_id=b)
    assert r.status_code == 403 and "Eliminar registros" in r.json()["error"]["message"]
    # C: no existe para esta persona, en ninguna ruta
    assert person.get(f"/clients/{c}").status_code == 404
    assert person.get("/dashboard", client_id=c).status_code == 404
    assert person.post("/transactions", json=SALE, client_id=c).status_code == 404
    assert person.delete(f"/clients/{c}").status_code == 404
    # Nada de la oficina
    for r in (person.post("/clients", json=dict(legal_name="X", rnc="404040404", tax_regime="x", phone="1")), person.put("/settings/tax", json={"itbis_default_rate": "18"}),
              person.post("/taxpayers", json={"rnc": "101541377", "name": "X"}), person.patch(f"/clients/{b}", json={"phone": "2"}), person.get("/users"),
              person.get("/roles"), person.put(f"/users/{uid}/clients", json={"clients": {c: "write"}}), person.post("/drive/disconnect")):
        assert r.status_code == 403, r.text


def test_one_person_gets_one_client_to_look_at_only(api, make_client, two):
    """El ejemplo de la petición: a cierto usuario, cierto cliente, solo para ver."""
    a, b = two
    person, uid = _person(api, make_client, "usuario@oficina.do")
    assert names(person) == [("Empresa A", "write"), ("Empresa B", "write")]
    r = api.put(f"/users/{uid}/clients", json={"clients": {a: "read", b: "none"}})
    assert r.status_code == 200 and r.json()["clients"] == {a: "read", b: "none"} and r.json()["role_default"] == "write"
    assert names(person) == [("Empresa A", "read")]                                              # vale de inmediato
    assert person.post("/transactions", json=SALE, client_id=a).status_code == 403
    assert person.patch(f"/clients/{a}", json={"phone": "2"}).status_code == 403
    assert person.get("/transactions", client_id=b, type="sale").status_code == 404
    # y al revés: una cuenta de solo lectura con un cliente que sí puede modificar
    ro, ro_id = _person(api, make_client, "lectura@oficina.do", role="readonly")
    api.put(f"/users/{ro_id}/clients", json={"clients": {b: "write"}})
    assert ro.post("/transactions", json=SALE, client_id=b).status_code == 201
    assert ro.post("/transactions", json=SALE, client_id=a).status_code == 403
    assert api.put(f"/users/{ro_id}/clients", json={"clients": {str(uuid.uuid4()): "read"}}).status_code == 422
    owner_id = next(u["id"] for u in api.get("/users").json()["items"] if u["role"] == "owner")
    assert api.put(f"/users/{owner_id}/clients", json={"clients": {a: "none"}}).status_code == 403


def test_preset_roles_can_be_changed_and_reset(api, make_client, two):
    a, _ = two
    person, _uid = _person(api, make_client, "usuario@oficina.do")
    r = api.put("/roles/member", json={"permissions": ["clients.create"], "client_access": "none", "clients": {a: "read"}, "name": "Otro nombre"})
    assert r.status_code == 200 and r.json()["name"] == "Usuario normal"                          # el nombre de un predeterminado no cambia
    assert names(person) == [("Empresa A", "read")]
    # Sin exportar: se ve en pantalla pero no se descarga
    assert person.get("/financial-statements", client_id=a).status_code == 200
    assert person.get("/financial-statements/pdf", client_id=a).status_code == 403
    assert person.get("/financial-statements/pdf", client_id=a, inline="true").status_code == 403
    assert person.post("/scanner/export", json={"format": "txt", "filename": "x", "fields": {}}, client_id=a).status_code == 403
    # Quien crea un cliente puede trabajar con él aunque su rol no vea los nuevos
    created = person.post("/clients", json=dict(legal_name="Propio", rnc="404040404", tax_regime="x", phone="1"))
    assert created.status_code == 201 and created.json()["access"] == "write"
    assert ("Propio", "write") in names(person)
    # El RNC de un cliente que no ve no revela su nombre
    dup = person.post("/clients", json=dict(legal_name="Otro", rnc="202020202", tax_regime="x", phone="1"))
    assert dup.status_code == 422 and "Empresa B" not in dup.text
    assert api.delete("/roles/member").status_code == 204
    assert len(names(person)) == 3


def test_documents_without_export_can_be_viewed_but_not_downloaded(api, make_client, two):
    a, _ = two
    img = io.BytesIO(); Image.new("RGB", (60, 60), "white").save(img, "PNG")
    doc = api.post_files("/documents", files=[("files", ("a.png", img.getvalue(), "image/png"))], client_id=a)
    if doc.status_code not in (200, 201):
        doc = api.post_files("/documents", files=[("file", ("a.png", img.getvalue(), "image/png"))], client_id=a)
    assert doc.status_code in (200, 201), doc.text
    doc_id = api.get("/documents", client_id=a).json()["items"][0]["id"]
    person, _uid = _person(api, make_client, "asistente@oficina.do", role=role(api, permissions=[], client_access="read"))
    assert person.get("/auth/me").json()["user"]["view_only"] is True
    assert person.get(f"/documents/{doc_id}/download", client_id=a, inline="true").status_code == 200
    assert person.get(f"/documents/{doc_id}/download", client_id=a).status_code == 403


def test_nobody_can_give_more_than_they_have(api, make_client, two):
    a, b = two
    limited = role(api, name="Encargada", permissions=["users.manage", "users.approve", "export"], client_access="none", clients={a: "write"})
    boss, _ = _person(api, make_client, "encargada@oficina.do", role=limited)
    small = role(api, name="Ayudante", permissions=["export"], clients={a: "read"})
    wide = role(api, name="Amplio", permissions=["export"], client_access="read")
    member, member_id = _person(api, make_client, "usuario@oficina.do")
    helper, helper_id = _person(api, make_client, "ayudante@oficina.do", role=small)
    assert [r["key"] for r in boss.get("/roles").json()["items"]] == [small]
    assert "clients" not in boss.get("/roles").json()                                             # no ve nombres de clientes ajenos
    for key in (wide, "member", "admin", limited):
        assert boss.put(f"/users/{helper_id}/role", json={"role": key}).status_code == 403
    assert boss.put(f"/users/{member_id}/role", json={"role": small}).status_code == 403          # tiene más acceso que ella
    assert boss.post(f"/users/{member_id}/deactivate").status_code == 403
    assert boss.post(f"/users/{helper_id}/deactivate").status_code == 200
    assert boss.put("/roles/member", json={"permissions": [], "client_access": "none"}).status_code == 403
    assert boss.post("/roles", json={"name": "Mío", "permissions": [], "client_access": "none"}).status_code == 403
    assert boss.delete(f"/roles/{small}").status_code == 403


def test_role_validation_use_and_deletion(api, make_client, two):
    a, _ = two
    key = role(api, clients={a: "read"})
    assert api.post("/roles", json={"name": "asistente", "permissions": []}).status_code == 422
    assert api.post("/roles", json={"name": "Desarrollador", "permissions": []}).status_code == 422
    assert api.post("/roles", json={"name": "Raro", "permissions": ["todo"]}).status_code == 422
    assert api.post("/roles", json={"name": "Raro", "client_access": "admin"}).status_code == 422
    person, uid = _person(api, make_client, "persona@oficina.do", role=key)
    assert next(r for r in api.get("/roles").json()["items"] if r["key"] == key)["users"] == 1
    assert api.delete(f"/roles/{key}").json()["error"]["code"] == "role_in_use"
    assert api.put(f"/users/{uid}/role", json={"role": "readonly"}).json()["role_name"] == "Solo lectura"
    assert api.delete(f"/roles/{key}").status_code == 204
    assert api.put(f"/users/{uid}/role", json={"role": key}).status_code == 422


def test_access_rules_do_not_count_as_client_data_and_go_with_it(api, db, two):
    from app.models import RoleClientAccess

    a, _ = two
    role(api, clients={a: "read"})
    assert api.delete(f"/clients/{a}").status_code == 204                                         # sin pedir «borrar también sus registros»
    assert db.query(RoleClientAccess).count() == 0


def test_roles_survive_backup_and_restore(api, db, make_client, two):
    from app.services.gdrive import backup

    a, _ = two
    key = role(api, clients={a: "read"})
    _person(api, make_client, "persona@oficina.do", role=key)
    api.c.put("/api/v1/auth/avatar", files={"file": ("yo.png", _png(), "image/png")}, headers=api.h)
    import json
    payload = json.loads(json.dumps(backup.dump(db), default=str))
    backup.restore(db, payload, actor_id=None, ip=None)
    from app.models import AdminUser, RoleClientAccess, UserAvatar
    assert db.query(RoleClientAccess).one().level == "read" and db.query(UserAvatar).one().image[:2] == b"\xff\xd8"
    assert str(db.query(AdminUser).filter_by(role="custom").one().custom_role_id) == key


# ---------------------------------------------------------------- perfil
def _png(size=(900, 500)):
    out = io.BytesIO()
    Image.new("RGBA", size, (200, 30, 30, 255)).save(out, "PNG")
    return out.getvalue()


def test_everyone_changes_their_own_name_and_photo(api, make_client):
    ro, uid = _person(api, make_client, "lectura@oficina.do", role="readonly")
    assert ro.patch("/auth/profile", json={"full_name": "  Ana   María "}).json()["full_name"] == "Ana María"
    assert ro.patch("/auth/profile", json={"full_name": " x "}).status_code == 422
    assert ro.patch("/auth/profile", json={"full_name": "Ana", "role": "owner"}).status_code == 422
    r = ro.c.put("/api/v1/auth/avatar", files={"file": ("yo.png", _png(), "image/png")}, headers=ro.h)
    version = r.json()["avatar_version"]
    assert r.status_code == 200 and version
    photo = ro.get(f"/users/{uid}/avatar")
    assert photo.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(photo.content)).size == (256, 256)
    row = next(u for u in api.get("/users").json()["items"] if u["id"] == uid)
    assert row["full_name"] == "Ana María" and row["avatar_version"] == version
    assert ro.c.put("/api/v1/auth/avatar", files={"file": ("x.png", b"<svg onload=alert(1)>", "image/png")}, headers=ro.h).status_code == 422
    assert ro.c.put("/api/v1/auth/avatar", files={"file": ("yo.png", _png(), "image/png")}).status_code == 403   # sin CSRF
    other, _ = _person(api, make_client, "otra@oficina.do")
    assert other.get(f"/users/{uid}/avatar").status_code == 403
    assert ro.delete("/auth/avatar").json()["avatar_version"] is None and ro.get(f"/users/{uid}/avatar").status_code == 404
