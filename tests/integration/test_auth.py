from datetime import timedelta

from sqlalchemy import select, update

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, csrf_headers, login

API = "/api/v1"


# ------------------------------------------------------------------ login
def test_login_ok_sets_secure_cookie_attributes(client, admin):
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == ADMIN_EMAIL
    assert body["csrf_token"]
    cookie = r.headers["set-cookie"].lower()
    assert "phr_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_login_is_case_insensitive_on_email(client, admin):
    assert login(client, email=ADMIN_EMAIL.upper()).status_code == 200


def test_wrong_user_and_wrong_password_are_indistinguishable(client, admin):
    a = login(client, email="nadie@phr.test", password="loquesea-12345")
    b = login(client, password="incorrecta-12345")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert a.json()["error"]["code"] == "invalid_credentials"


def test_inactive_user_cannot_login(client, admin):
    from app.core.database import SessionLocal
    from app.models import AdminUser

    with SessionLocal() as db:
        db.execute(update(AdminUser).values(is_active=False))
        db.commit()
    assert login(client).status_code == 401


def test_lockout_after_five_failures_even_with_correct_password(client, admin):
    for _ in range(5):
        assert login(client, password="incorrecta-12345").status_code == 401
    r = login(client)  # contraseña correcta, pero ya bloqueado
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0
    assert r.json()["error"]["code"] == "too_many_attempts"


def test_successful_login_clears_failures(client, admin):
    for _ in range(4):
        login(client, password="incorrecta-12345")
    assert login(client).status_code == 200
    for _ in range(4):
        login(client, password="incorrecta-12345")
    assert login(client).status_code == 200


def test_validation_error_never_echoes_password(client):
    r = client.post(f"{API}/auth/login", json={"password": "VALOR-SECRETO-XYZ"})
    assert r.status_code == 422
    assert "VALOR-SECRETO-XYZ" not in r.text


def test_login_rejects_foreign_origin(client, admin):
    r = login(client, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


# ------------------------------------------------------------------ rutas privadas
def test_private_api_requires_session(client, admin):
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/sessions").status_code == 401


def test_me_returns_user_without_secrets(client, admin):
    login(client)
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 200
    assert r.json()["user"]["email"] == ADMIN_EMAIL
    assert "password" not in r.text.lower()
    assert "hash" not in r.text.lower()


def test_pages_redirect_according_to_session(client, admin):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/login").status_code == 200
    login(client)
    assert client.get("/", follow_redirects=False).status_code == 200
    assert client.get("/login", follow_redirects=False).status_code == 303


def test_token_is_stored_hashed(client, admin):
    from app.core.database import SessionLocal
    from app.models import UserSession

    login(client)
    raw = client.cookies.get("phr_session")
    with SessionLocal() as db:
        stored = db.scalars(select(UserSession.session_token_hash)).all()
    assert raw and raw not in stored and len(stored) == 1 and len(stored[0]) == 64


# ------------------------------------------------------------------ CSRF y logout
def test_mutations_require_csrf_token(client, admin):
    r = login(client)
    assert client.post(f"{API}/auth/logout").status_code == 403
    assert client.get(f"{API}/auth/me").status_code == 200  # sigue vigente
    assert client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": "falso"}).status_code == 403
    assert client.post(f"{API}/auth/logout", headers=csrf_headers(r)).status_code == 204
    assert client.get(f"{API}/auth/me").status_code == 401


# ------------------------------------------------------------------ varios dispositivos
def test_two_devices_have_independent_sessions(make_client, admin):
    pc, phone = make_client(), make_client()
    r_pc = login(pc, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120 Safari/537"})
    login(phone, headers={"User-Agent": "Mozilla/5.0 (iPhone) Safari/604"})

    sessions = pc.get(f"{API}/auth/sessions").json()
    assert len(sessions) == 2
    assert sum(s["is_current"] for s in sessions) == 1
    assert {s["device_label"] for s in sessions} == {"Chrome en Windows", "Safari en iPhone"}

    # El PC cierra la sesión del móvil
    phone_id = next(s["id"] for s in sessions if not s["is_current"])
    assert pc.delete(f"{API}/auth/sessions/{phone_id}", headers=csrf_headers(r_pc)).status_code == 204
    assert phone.get(f"{API}/auth/me").status_code == 401
    assert pc.get(f"{API}/auth/me").status_code == 200


def test_logout_one_device_keeps_the_other(make_client, admin):
    a, b = make_client(), make_client()
    ra = login(a)
    login(b)
    assert a.post(f"{API}/auth/logout", headers=csrf_headers(ra)).status_code == 204
    assert b.get(f"{API}/auth/me").status_code == 200


def test_logout_all_closes_every_session(make_client, admin):
    a, b = make_client(), make_client()
    ra = login(a)
    login(b)
    assert a.post(f"{API}/auth/logout-all", headers=csrf_headers(ra)).status_code == 204
    assert a.get(f"{API}/auth/me").status_code == 401
    assert b.get(f"{API}/auth/me").status_code == 401


def test_cannot_revoke_unknown_session(client, admin):
    import uuid

    r = login(client)
    res = client.delete(f"{API}/auth/sessions/{uuid.uuid4()}", headers=csrf_headers(r))
    assert res.status_code == 404


# ------------------------------------------------------------------ expiración
def test_idle_session_expires_after_three_hours(client, admin):
    from app.core.database import SessionLocal
    from app.models import UserSession
    from app.models.mixins import utcnow

    login(client)
    with SessionLocal() as db:
        db.execute(update(UserSession).values(last_seen_at=utcnow() - timedelta(hours=2, minutes=50)))
        db.commit()
    assert client.get(f"{API}/auth/me").status_code == 200  # 2h50 < 3h: sigue vigente

    with SessionLocal() as db:
        db.execute(update(UserSession).values(last_seen_at=utcnow() - timedelta(hours=3, minutes=1)))
        db.commit()
    assert client.get(f"{API}/auth/me").status_code == 401


def test_absolute_expiry(client, admin):
    from app.core.database import SessionLocal
    from app.models import UserSession
    from app.models.mixins import utcnow

    login(client)
    with SessionLocal() as db:
        db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert client.get(f"{API}/auth/me").status_code == 401


# ------------------------------------------------------------------ auditoría y cabeceras
def test_login_and_logout_are_audited_without_secrets(client, admin):
    from app.core.database import SessionLocal
    from app.models import AuditLog

    r = login(client)
    login(client, password="incorrecta-12345")
    client.post(f"{API}/auth/logout", headers=csrf_headers(r))
    with SessionLocal() as db:
        logs = db.scalars(select(AuditLog)).all()
    actions = [l.action for l in logs if l.entity_type in ("session", "admin_user")]
    assert actions.count("login") >= 2 and "logout" in actions
    dump = " ".join(str(l.after_data) for l in logs)
    assert ADMIN_PASSWORD not in dump


def test_security_headers_and_health(client):
    r = client.get("/login")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    h = client.get(f"{API}/health")
    assert h.status_code == 200 and h.json() == {"status": "ok", "database": "ok"}


def test_unknown_api_route_uses_error_format(client):
    r = client.get(f"{API}/no-existe")
    assert r.status_code == 404
    assert "error" in r.json()
