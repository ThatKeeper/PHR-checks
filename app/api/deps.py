"""Dependencias de la API: origen, sesión actual y CSRF."""
import re
from dataclasses import dataclass

import uuid

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import Forbidden, NotFound, Unauthorized
from app.core.permissions import can_access_client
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
    return AuthContext(session=resolved[0], user=resolved[1])


# Lo único que una cuenta de SOLO LECTURA puede hacer con POST/PUT/PATCH/DELETE: su propia sesión y contraseña, y
# las operaciones del escáner que no guardan nada (leer texto, extraer datos, generar un archivo para descargar).
READONLY_ALLOWED_WRITES = (
    re.compile(r"^/api/v1/auth/(logout|logout-all|change-password)$"),
    re.compile(r"^/api/v1/auth/sessions/[0-9a-fA-F-]{36}$"),
    re.compile(r"^/api/v1/scanner/(extract|export|pdf-text)$"),
)


def require_auth(request: Request, auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    """Exige sesión válida y, en métodos que modifican datos, el token CSRF en X-CSRF-Token.
    Una cuenta de solo lectura no puede modificar nada (se comprueba aquí, en el servidor, para TODA la API)."""
    if request.method not in SAFE_METHODS and not verify_csrf(
        auth.session.id, request.headers.get("x-csrf-token")
    ):
        raise Forbidden("Token CSRF ausente o inválido.")
    if (request.method not in SAFE_METHODS and auth.user.is_readonly
            and not any(p.match(request.url.path) for p in READONLY_ALLOWED_WRITES)):
        raise Forbidden("Tu cuenta es de solo lectura: puedes ver y descargar, pero no crear, cambiar ni borrar datos.")
    return auth


@dataclass
class ClientContext:
    client: Client
    auth: AuthContext

    @property
    def client_id(self) -> uuid.UUID:
        return self.client.id


def require_client(
    client_id: uuid.UUID = Query(..., description="Cliente contable activo"),
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> ClientContext:
    """Resuelve el cliente activo VALIDANDO en el servidor que existe, no está archivado y que el
    administrador puede acceder. Nunca se confía en el client_id del navegador por sí solo.
    Cliente inexistente, archivado o sin acceso responden igual (404) para no revelar su existencia."""
    client = ClientRepository(db).get(client_id)
    if client is None or not can_access_client(auth.user, client):
        raise NotFound("El cliente no existe.")
    return ClientContext(client=client, auth=auth)


def actor_from(request: Request, auth: AuthContext) -> Actor:
    return Actor(admin_user_id=auth.user.id, ip_address=get_client_ip(request))
