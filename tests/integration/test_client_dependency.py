"""require_client: el servidor valida el cliente; el client_id del navegador no basta."""
import uuid

from fastapi import Depends
from fastapi.testclient import TestClient

from app.api.deps import ClientContext, require_client
from app.core.permissions import Access, can_access_client
from app.models.mixins import utcnow
from tests import factories as f
from tests.conftest import login


def _app():
    from app.main import create_app

    app = create_app()

    @app.get("/_test/ctx")
    def ctx(context: ClientContext = Depends(require_client)):
        return {"id": str(context.client_id), "name": context.client.legal_name}

    return app


def test_client_context_rules(db, admin):
    active = f.make_client(db, "Activa SRL", "1")
    archived = f.make_client(db, "Archivada SRL", "2")
    archived.archived_at = utcnow()
    db.commit()

    with TestClient(_app()) as c:
        assert c.get("/_test/ctx", params={"client_id": str(active.id)}).status_code == 401  # sin sesión
        login(c)
        ok = c.get("/_test/ctx", params={"client_id": str(active.id)})
        assert ok.status_code == 200 and ok.json()["name"] == "Activa SRL"
        assert c.get("/_test/ctx", params={"client_id": str(uuid.uuid4())}).status_code == 404
        assert c.get("/_test/ctx", params={"client_id": str(archived.id)}).status_code == 404
        assert c.get("/_test/ctx").status_code == 422  # falta client_id
        assert c.get("/_test/ctx", params={"client_id": "no-es-uuid"}).status_code == 422


def test_permission_hook_follows_the_level(db):
    client = f.make_client(db)
    assert can_access_client(Access("x", default="read"), client) and not Access("x", default="read").writes(client.id)
    assert not can_access_client(Access("x", default="write", clients={client.id: "none"}), client)
    assert not can_access_client(Access("Sin rol"), client)
    db.rollback()
