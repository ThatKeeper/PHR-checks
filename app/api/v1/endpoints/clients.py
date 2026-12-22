import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, actor_from, require_auth
from app.api.helpers import Page, reject_nulls
from app.core.database import get_db
from app.core.errors import NotFound
from app.core.permissions import CLIENTS_DELETE, CLIENTS_EDIT, access_of, can_access_client, check_client_write
from app.schemas.clients import ClientIn, ClientList, ClientOut, ClientUpdate
from app.services import clients as svc

router = APIRouter(prefix="/clients", tags=["clients"])


def _accessible(db: Session, auth: AuthContext, client_id: uuid.UUID, permission: str | None = None):
    """El cliente, si esta persona lo ve; con `permission`, además debe poder modificarlo y tener ese permiso."""
    client = svc.get_client(db, client_id)
    if not can_access_client(auth.access, client):
        raise NotFound("El cliente no existe.")
    if permission:
        check_client_write(auth.access, client.id, permission)
    return client


def _out(client, access) -> ClientOut:
    return ClientOut.model_validate(client).model_copy(update={"access": access.level(client.id)})


@router.get("", response_model=ClientList)
def list_clients(
    q: str | None = None, archived: bool = False, page: Page = Depends(),
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    items, total = svc.list_clients(db, auth.access, q=q, archived=archived, limit=page.limit, offset=page.offset)
    return ClientList(items=[_out(c, auth.access) for c in items], total=total)


@router.post("", response_model=ClientOut, status_code=201)
def create_client(payload: ClientIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    client = svc.create_client(db, actor_from(request, auth), payload.model_dump(), auth.access)
    return _out(client, access_of(db, auth.user))


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: uuid.UUID, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(_accessible(db, auth, client_id), auth.access)


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(
    client_id: uuid.UUID, payload: ClientUpdate, request: Request,
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    _accessible(db, auth, client_id, CLIENTS_EDIT)
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"email", "address"})
    return svc.update_client(db, actor_from(request, auth), client_id, changes, auth.access)


@router.post("/{client_id}/archive", response_model=ClientOut)
def archive_client(client_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    _accessible(db, auth, client_id, CLIENTS_DELETE)
    return svc.archive_client(db, actor_from(request, auth), client_id)


@router.post("/{client_id}/restore", response_model=ClientOut)
def restore_client(client_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    _accessible(db, auth, client_id, CLIENTS_DELETE)
    return svc.restore_client(db, actor_from(request, auth), client_id, auth.access)


@router.delete("/{client_id}", status_code=204)
def delete_client(
    client_id: uuid.UUID, request: Request,
    cascade: bool = Query(False, description="Eliminar también todos los registros del cliente"),
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db),
):
    _accessible(db, auth, client_id, CLIENTS_DELETE)
    svc.delete_client(db, actor_from(request, auth), client_id, cascade=cascade)
    return Response(status_code=204)
