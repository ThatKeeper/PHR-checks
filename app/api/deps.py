"""Dependencias de la API: origen, sesión actual y CSRF."""
from dataclasses import dataclass

import uuid

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import Forbidden, NotFound, Unauthorized
from app.core.permissions import Access, access_of, can_access_client, check_account_write, check_client_request, may_approve
from app.core.security import verify_csrf
from app.models.admin_user import AdminUser
from app.models.client import Client
from app.repositories.clients import ClientRepository
from app.services.records import Actor
from app.models.session import UserSession
from app.services import auth as auth_service

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class AuthContext:
    session: UserSession
    user: AdminUser
    access: Access

    @property
    def may_approve(self) -> bool:
        return may_approve(self.user, self.access)


def get_client_ip(request: Request) -> str | None:
    from app.core.config import get_settings
    from app.core.gateway import gateway_client_ip

    forwarded = gateway_client_ip(request)   # solo si la petición trae la clave de la pasarela
    if forwarded:
        return forwarded
    if get_settings().serverless:
        # En Vercel la conexión llega desde su proxy; Vercel reescribe X-Real-IP con la IP real (el navegador no la controla).
        real = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if real:
            return real
    return request.client.host if request.client else None


def verify_origin(request: Request) -> None:
    """En métodos que modifican datos, si el navegador envía Origin debe ser el de la aplicación."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is None:
        return  # la protección CSRF por token sigue aplicando en rutas autenticadas
    origin = origin.rstrip("/")
    host = request.headers.get("host", "")
    own_origins = {f"http://{host}", f"https://{host}"}
    from app.core.gateway import public_host

    gateway_host = public_host(request)
    if gateway_host:
        own_origins.add(f"https://{gateway_host}")
    if origin in get_settings().allowed_origins_list or origin in own_origins:
        return
    raise Forbidden("Origen no permitido.")


def get_current_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    token = request.cookies.get(get_settings().session_cookie_name)
    resolved = auth_service.resolve_session(db, token)
    if resolved is None:
        raise Unauthorized()
    return AuthContext(session=resolved[0], user=resolved[1], access=access_of(db, resolved[1]))


def _checked(request: Request, auth: AuthContext) -> AuthContext:
    if request.method not in SAFE_METHODS and not verify_csrf(auth.session.id, request.headers.get("x-csrf-token")):
        raise Forbidden("Token CSRF ausente o inválido.")
    return auth


def require_auth(request: Request, auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    """Rutas de la cuenta: sesión válida, token CSRF al modificar y el permiso que pida `permissions.ACCOUNT_WRITES`."""
    _checked(request, auth)
    if request.method not in SAFE_METHODS:
        check_account_write(auth.access, request.url.path)
    return auth


@dataclass
class ClientContext:
    client: Client
    auth: AuthContext

    @property
    def client_id(self) -> uuid.UUID:
        return self.client.id


def require_client(
    request: Request,
    client_id: uuid.UUID = Query(..., description="Cliente contable activo"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> ClientContext:
    """Resuelve el cliente activo VALIDANDO en el servidor que existe, no está archivado y que esta
    persona puede acceder, y si puede modificarlo cuando la petición cambia datos. Nunca se confía en el client_id del navegador por sí solo.
    Cliente inexistente, archivado o sin acceso responden igual (404) para no revelar su existencia."""
    _checked(request, auth)
    client = ClientRepository(db).get(client_id)
    if client is None or not can_access_client(auth.access, client):
        raise NotFound("El cliente no existe.")
    check_client_request(auth.access, client.id, method=request.method, path=request.url.path,
                         inline=request.query_params.get("inline", "").lower() in ("true", "1", "yes", "on", "t", "y"))
    return ClientContext(client=client, auth=auth)


def actor_from(request: Request, auth: AuthContext) -> Actor:
    return Actor(admin_user_id=auth.user.id, ip_address=get_client_ip(request))
