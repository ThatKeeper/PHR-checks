"""Fase 6 — pruebas de seguridad contra la API real: autenticación, CSRF, origen, XSS, SQL injection y sesiones.
(Cargas maliciosas, path traversal y aislamiento entre clientes ya tienen su batería en tests/integration y tests/unit;
 aquí se añade la comprobación SISTEMÁTICA sobre todas las rutas.)"""
import re
import uuid

import pytest

from tests.conftest import login
from tests.integration.test_api_modules import SALE, mk_client

# Registro con aprobación: crear una solicitud no da acceso; consultar/decidir exige el token de un solo uso del correo.
PUBLIC = {("GET", "/api/v1/health"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/register"),
          ("POST", "/api/v1/auth/registrations/lookup"), ("POST", "/api/v1/auth/registrations/decide")}


def _api_routes():
    from app.main import create_app

    seen = []
    for route in create_app().routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/v1") or path in ("/api/v1/openapi.json",):
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if (method, path) not in PUBLIC:
                seen.append((method, path))
    return seen


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def test_route_inventory_is_not_empty():
    assert len(_api_routes()) > 50


def test_every_route_rejects_anonymous_requests(client):
    """Sin cookie de sesión ninguna ruta (salvo health y login) responde con datos: 401, nunca 200/404/422."""
    leaks = []
    for method, path in _api_routes():
        r = client.request(method, _concrete(path), params={"client_id": str(uuid.uuid4())})
        if r.status_code != 401:
            leaks.append((method, path, r.status_code))
    assert leaks == []


def test_every_mutating_route_rejects_missing_or_wrong_csrf(api):
    """Con sesión válida pero sin token CSRF (o con uno ajeno), toda escritura es 403."""
    failures = []
    for method, path in _api_routes():
        if method == "GET":
            continue
        for headers in ({}, {"X-CSRF-Token": "token-falso"}):
            r = api.c.request(method, _concrete(path), params={"client_id": str(uuid.uuid4())}, headers=headers, json={})
            if r.status_code != 403:
                failures.append((method, path, headers, r.status_code))
    assert failures == []


def test_foreign_origin_is_rejected_even_with_valid_session_and_csrf(api):
    r = api.c.post("/api/v1/clients", json=dict(legal_name="X", rnc="1", tax_regime="x", phone="1"),
                   headers={**api.h, "Origin": "https://sitio-malicioso.example"})
    assert r.status_code == 403


def test_same_origin_requests_are_accepted(api):
    r = api.c.post("/api/v1/clients", json=dict(legal_name="X SRL", rnc="303030303", tax_regime="x", phone="1"),
                   headers={**api.h, "Origin": "http://testserver"})
    assert r.status_code == 201


@pytest.mark.parametrize("payload", ["' OR '1'='1", "'; DROP TABLE clients; --", "%' UNION SELECT * FROM admin_users --", "\\", "%00", "😀" * 50])
def test_sql_injection_attempts_in_search_do_nothing(api, payload):
    cid = mk_client(api)
    api.post("/transactions", json=SALE, client_id=cid)
    assert api.get("/clients", q=payload).status_code == 200
    assert api.get("/transactions", client_id=cid, type="sale", q=payload).status_code in (200, 422)
    assert api.get("/transactions/search", client_id=cid, q=payload).status_code in (200, 422)
    assert api.get("/clients").json()["total"] == 1                              # nada se borró
    assert api.get("/transactions", client_id=cid, type="sale").json()["total"] == 1


def test_stored_script_is_returned_as_json_data_and_never_as_html(api):
    name = '<script>alert(1)</script>'
    r = api.post("/clients", json=dict(legal_name=name, rnc="404040404", tax_regime="x", phone="1"))
    assert r.status_code == 201
    listing = api.c.get("/api/v1/clients")
    assert listing.headers["content-type"].startswith("application/json") and name in listing.text
    assert listing.headers["x-content-type-options"] == "nosniff"


def test_csp_forbids_inline_scripts_and_framing(client):
    csp = client.get("/login").headers["content-security-policy"]
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    assert client.get("/login").headers["x-frame-options"] == "DENY"


def test_session_cookie_flags_and_logout_invalidates_it(client, admin):
    r = login(client)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    token = client.cookies.get("phr_session")
    assert token
    csrf = {"X-CSRF-Token": r.json()["csrf_token"]}
    assert client.post("/api/v1/auth/logout", headers=csrf).status_code == 204
    client.cookies.clear()
    client.cookies.set("phr_session", token)      # alguien reutiliza la cookie copiada
    assert client.get("/api/v1/auth/me").status_code == 401        # la cookie robada ya no sirve


def test_errors_do_not_leak_internals(api):
    for path in ("/clients/not-a-uuid", f"/transactions/{uuid.uuid4()}"):
        r = api.get(path, client_id=str(uuid.uuid4()))
        body = r.text.lower()
        assert r.status_code in (404, 405, 422) and "traceback" not in body and "sqlalchemy" not in body and "/app/" not in body


def test_static_files_cannot_read_outside_their_folder(client):
    for url in ("/static/../main.py", "/static/%2e%2e/main.py", "/static/..%2f..%2f.env", "/static/js/../../core/config.py"):
        assert client.get(url).status_code in (400, 404)
