import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, actor_from, require_auth
from app.api.helpers import Page, reject_nulls
from app.core.database import get_db
from app.core.errors import NotFound
from app.core.permissions import can_access_client
from app.schemas.clients import ClientIn, ClientList, ClientOut, ClientUpdate
from app.services import clients as svc

router = APIRouter(prefix="/clients", tags=["clients"])


def _accessible(db: Session, auth: AuthContext, client_id: uuid.UUID):
    client = svc.get_client(db, client_id)
    if not can_access_client(auth.user, client):
        raise NotFound("El cliente no existe.")
    return client


@router.get("", response_model=ClientList)
def list_clients(
    q: str | None = None, archived: bool = False, page: Page = Depends(),
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    items, total = svc.list_clients(db, q=q, archived=archived, limit=page.limit, offset=page.offset)
    return ClientList(items=[ClientOut.model_validate(c) for c in items], total=total)


@router.post("", response_model=ClientOut, status_code=201)
def create_client(payload: ClientIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return svc.create_client(db, actor_from(request, auth), payload.model_dump())


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: uuid.UUID, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _accessible(db, auth, client_id)


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(
    client_id: uuid.UUID, payload: ClientUpdate, request: Request,
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    _accessible(db, auth, client_id)
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"email", "address"})
    return svc.update_client(db, actor_from(request, auth), client_id, changes)


@router.post("/{client_id}/archive", response_model=ClientOut)
def archive_client(client_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    _accessible(db, auth, client_id)
    return svc.archive_client(db, actor_from(request, auth), client_id)


@router.post("/{client_id}/restore", response_model=ClientOut)
def restore_client(client_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    _accessible(db, auth, client_id)
    return svc.restore_client(db, actor_from(request, auth), client_id)


@router.delete("/{client_id}", status_code=204)
def delete_client(
    client_id: uuid.UUID, request: Request,
    cascade: bool = Query(False, description="Eliminar también todos los registros del cliente"),
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    _accessible(db, auth, client_id)
    svc.delete_client(db, actor_from(request, auth), client_id, cascade=cascade)
    return Response(status_code=204)
