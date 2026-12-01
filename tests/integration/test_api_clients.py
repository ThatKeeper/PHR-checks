from sqlalchemy import select

from app.models import AuditLog, Client, Transaction

CLIENT = dict(legal_name="Empresa Uno SRL", rnc="1-01-01010-1", tax_regime="Régimen que yo escriba", phone="809-555-0001")


def _create(api, **over):
    return api.post("/clients", json={**CLIENT, **over})


def test_create_normalizes_rnc_and_accepts_free_text_regime(api):
    r = _create(api)
    assert r.status_code == 201
    body = r.json()
    assert body["rnc"] == "101010101" and body["tax_regime"] == "Régimen que yo escriba"
    assert body["archived_at"] is None


def test_requires_session_and_csrf(client, admin, api):
    assert client.post("/api/v1/clients", json=CLIENT).status_code == 403  # sesión sin CSRF
    from fastapi.testclient import TestClient
    from app.main import create_app

    with TestClient(create_app()) as anon:
        assert anon.get("/api/v1/clients").status_code == 401


def test_rnc_must_be_unique_among_active_clients(api):
    first = _create(api).json()
    dup = _create(api, legal_name="Otra SRL", rnc="101010101")
    assert dup.status_code == 422
    err = dup.json()["error"]
    assert err["details"][0]["field"] == "rnc" and "Empresa Uno SRL" in err["details"][0]["message"]

    other = _create(api, legal_name="Dos SRL", rnc="202020202").json()
    clash = api.patch(f"/clients/{other['id']}", json={"rnc": "101010101"})
    assert clash.status_code == 422

    # Archivar libera el RNC; restaurar el original entonces choca con el nuevo
    assert api.post(f"/clients/{first['id']}/archive").status_code == 200
    reuse = _create(api, legal_name="Reemplazo SRL", rnc="101010101")
    assert reuse.status_code == 201
    assert api.post(f"/clients/{first['id']}/restore").status_code == 422


def test_rnc_format_is_validated(api):
    for bad in ("123", "ABCDEFGHI", "123456789012"):
        assert _create(api, rnc=bad).status_code == 422
    assert _create(api, rnc="00112345678").status_code == 201  # cédula de 11 dígitos


def test_list_search_and_archived_filter(api):
    a = _create(api).json()
    _create(api, legal_name="Beta SA", rnc="202020202")
    assert api.get("/clients").json()["total"] == 2
    assert [c["legal_name"] for c in api.get("/clients", q="beta").json()["items"]] == ["Beta SA"]
    assert [c["id"] for c in api.get("/clients", q="1010101").json()["items"]] == [a["id"]]
    api.post(f"/clients/{a['id']}/archive")
    assert api.get("/clients").json()["total"] == 1
    assert api.get("/clients", archived="true").json()["items"][0]["id"] == a["id"]


def test_patch_validations(api):
    c = _create(api).json()
    assert api.patch(f"/clients/{c['id']}", json={"legal_name": None}).status_code == 422
    assert api.patch(f"/clients/{c['id']}", json={"email": None, "phone": "809-000"}).json()["phone"] == "809-000"
    assert api.patch(f"/clients/{c['id']}", json={"campo_raro": 1}).status_code == 422


def test_delete_without_data_removes_client_and_audits(api, db):
    c = _create(api).json()
    assert api.delete(f"/clients/{c['id']}").status_code == 204
    assert api.get(f"/clients/{c['id']}").status_code == 404
    actions = {l.action for l in db.scalars(select(AuditLog).where(AuditLog.entity_type == "client"))}
    assert {"create", "delete"} <= actions


def test_delete_with_data_needs_confirmation_then_cascades(api, db):
    c = _create(api).json()
    tx = dict(type="sale", transaction_date="2026-01-10", third_party_name="X", taxable_amount="100.00")
    assert api.post("/transactions", json=tx, client_id=c["id"]).status_code == 201

    blocked = api.delete(f"/clients/{c['id']}")
    assert blocked.status_code == 409
    err = blocked.json()["error"]
    assert err["code"] == "client_has_data" and err["details"]["transactions"] == 1
    assert api.get(f"/clients/{c['id']}").status_code == 200  # sigue existiendo

    assert api.delete(f"/clients/{c['id']}", cascade="true").status_code == 204
    assert db.scalar(select(Client).where(Client.legal_name == CLIENT["legal_name"])) is None
    assert db.scalars(select(Transaction)).all() == []
    # La auditoría se conserva, desvinculada del cliente
    logs = db.scalars(select(AuditLog).where(AuditLog.entity_type == "transaction")).all()
    assert logs and all(l.client_id is None for l in logs)


def test_archived_client_data_is_kept(api, db):
    c = _create(api).json()
    api.post("/transactions", json=dict(type="sale", transaction_date="2026-01-10", third_party_name="X", taxable_amount="100"), client_id=c["id"])
    api.post(f"/clients/{c['id']}/archive")
    assert db.scalars(select(Transaction)).all()  # nada se borra al archivar
    assert api.get("/transactions", type="sale", client_id=c["id"]).status_code == 404  # cliente archivado no es activo
