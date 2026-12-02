"""Configuración de pruebas.

Por defecto usan SQLite temporal (cualquier equipo). Para probar contra PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://usuario:clave@localhost:5432/phr_test pytest
"""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="phr-tests-")
os.environ["APP_ENV"] = "test"
os.environ["APP_SECRET_KEY"] = "clave-solo-para-pruebas-" + "x" * 32
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["SESSION_COOKIE_SECURE"] = "false"
os.environ["STORAGE_ROOT"] = _tmp
os.environ["RATE_LIMIT_ENABLED"] = "false"  # la suite hace miles de peticiones desde una IP; los límites tienen sus propias pruebas
os.environ["STATUS_DIR"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ADMIN_EMAIL = "admin@phr.test"
ADMIN_PASSWORD = "contraseña-correcta-123"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    import app.models  # noqa: F401
    from app.core.database import Base, engine

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _clean_db():
    yield
    import shutil
    from pathlib import Path

    from app.core.database import Base, SessionLocal

    with SessionLocal() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()
    shutil.rmtree(Path(os.environ["STORAGE_ROOT"]) / "clients", ignore_errors=True)


@pytest.fixture
def admin():
    from app.core.database import SessionLocal
    from app.services import auth as auth_service

    with SessionLocal() as db:
        user = auth_service.create_admin(db, email=ADMIN_EMAIL, password=ADMIN_PASSWORD)
        return {"id": user.id, "email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}


@pytest.fixture
def make_client():
    """Fábrica de clientes HTTP: cada uno es un 'dispositivo' con su propia cookie."""
    from app.main import create_app

    app = create_app()
    clients = []

    def _make() -> TestClient:
        c = TestClient(app)
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.close()


@pytest.fixture
def client(make_client):
    return make_client()


def login(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD, **kwargs):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password}, **kwargs)


def csrf_headers(login_response) -> dict:
    return {"X-CSRF-Token": login_response.json()["csrf_token"]}


@pytest.fixture
def db():
    from app.core.database import SessionLocal

    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


class Api:
    """Cliente HTTP autenticado: agrega el token CSRF a las escrituras."""

    def __init__(self, client, csrf: str):
        self.c, self.h = client, {"X-CSRF-Token": csrf}

    def get(self, path, **params):
        return self.c.get(f"/api/v1{path}", params=params)

    def post(self, path, json=None, **params):
        return self.c.post(f"/api/v1{path}", json=json, params=params, headers=self.h)

    def patch(self, path, json=None, **params):
        return self.c.patch(f"/api/v1{path}", json=json, params=params, headers=self.h)

    def post_files(self, path, files, data=None, **params):
        return self.c.post(f"/api/v1{path}", files=files, data=data or {}, params=params, headers=self.h)

    def put(self, path, json=None, **params):
        return self.c.put(f"/api/v1{path}", json=json, params=params, headers=self.h)

    def delete(self, path, **params):
        return self.c.delete(f"/api/v1{path}", params=params, headers=self.h)


@pytest.fixture
def api(client, admin):
    response = login(client)
    return Api(client, response.json()["csrf_token"])
