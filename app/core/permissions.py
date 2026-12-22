"""Autorización: qué puede hacer cada persona y con qué clientes. ÚNICO punto donde se decide.

Dos ejes independientes:
1. PERMISOS del rol (crear clientes, eliminar, exportar, ajustes de la oficina, usuarios…): `Access.can`.
2. NIVEL sobre cada cliente (no lo ve · solo ver · modificar): `Access.level`. Manda la excepción de la persona; si no
   hay, la del rol para ese cliente; si tampoco, el nivel general del rol.

El desarrollador (rol `owner`) siempre lo puede todo y no se puede limitar. Todo lo que no se reconozca se niega.
"""
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, false, select, true
from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.models.access import LEVEL_NONE, LEVEL_READ, LEVEL_WRITE, LEVELS, AccessRole, RoleClientAccess, UserClientAccess
from app.models.admin_user import ROLE_ADMIN, ROLE_CUSTOM, ROLE_MEMBER, ROLE_OWNER, ROLE_READONLY, AdminUser
from app.models.client import Client

CLIENTS_CREATE, CLIENTS_EDIT, CLIENTS_DELETE = "clients.create", "clients.edit", "clients.delete"
RECORDS_DELETE, EXPORT = "records.delete", "export"
DIRECTORY, OFFICE = "directory", "office"
USERS_MANAGE, USERS_APPROVE = "users.manage", "users.approve"

# (clave, nombre, explicación): el orden es el de la pantalla
PERMISSIONS = (
    (CLIENTS_CREATE, "Crear clientes", "Quien crea un cliente puede modificarlo."),
    (CLIENTS_EDIT, "Editar la ficha de los clientes", "Nombre, RNC, teléfono… de los clientes que puede modificar."),
    (CLIENTS_DELETE, "Archivar y eliminar clientes", "Solo los clientes que puede modificar."),
    (RECORDS_DELETE, "Eliminar registros", "Borrar ventas, compras, documentos, artículos… en los clientes que puede modificar."),
    (EXPORT, "Descargar y exportar", "PDF, Excel, formatos 606/607/608 y documentos. Sin esto solo se ven en pantalla."),
    (DIRECTORY, "Directorio de contribuyentes", "Agregar, corregir, importar y borrar contribuyentes."),
    (OFFICE, "Ajustes de la oficina", "Tasas de impuestos, categorías y reglas de documentos."),
    (USERS_APPROVE, "Aprobar solicitudes de acceso", "Decidir quién entra, con un rol que no supere el suyo."),
    (USERS_MANAGE, "Gestionar usuarios", "Activar, desactivar y cambiar el rol de quienes tienen menos permisos."),
)
ALL_PERMISSIONS = frozenset(key for key, _, _ in PERMISSIONS)

# Roles predeterminados: nombre, explicación, permisos y nivel general sobre los clientes.
PRESETS = {
    ROLE_ADMIN: ("Co-propietario", "Trabaja con toda la oficina y gestiona a los usuarios.", ALL_PERMISSIONS, LEVEL_WRITE),
    ROLE_MEMBER: ("Usuario normal", "Registra, edita, escanea y exporta.", ALL_PERMISSIONS - {USERS_MANAGE, USERS_APPROVE}, LEVEL_WRITE),
    ROLE_READONLY: ("Solo lectura", "Ve y descarga, sin cambiar nada.", frozenset({EXPORT}), LEVEL_READ),
}
OWNER_NAME = "Desarrollador"
_RANK = {level: i for i, level in enumerate(LEVELS)}


@dataclass(frozen=True)
class Access:
    role_name: str
    permissions: frozenset = frozenset()
    default: str = LEVEL_NONE
    clients: dict = field(default_factory=dict)      # client_id → nivel (excepciones del rol y de la persona ya combinadas)
    is_owner: bool = False

    def can(self, permission: str) -> bool:
        return self.is_owner or permission in self.permissions

    def level(self, client_id: uuid.UUID) -> str:
        return LEVEL_WRITE if self.is_owner else self.clients.get(client_id, self.default)

    def sees(self, client_id: uuid.UUID) -> bool:
        return self.level(client_id) != LEVEL_NONE

    def writes(self, client_id: uuid.UUID) -> bool:
        return self.level(client_id) == LEVEL_WRITE

    @property
    def view_only(self) -> bool:
        """No puede modificar ningún cliente ni nada de la oficina: es, en la práctica, una cuenta de solo lectura."""
        return not self.is_owner and not (self.permissions - {EXPORT}) and LEVEL_WRITE not in (self.default, *self.clients.values())

    def visible_filter(self) -> ColumnElement[bool]:
        """Condición SQL sobre `Client` con los clientes que esta persona ve."""
        if self.is_owner:
            return true()
        if self.default == LEVEL_NONE:
            seen = [cid for cid, level in self.clients.items() if level != LEVEL_NONE]
            return Client.id.in_(seen) if seen else false()
        hidden = [cid for cid, level in self.clients.items() if level == LEVEL_NONE]
        return Client.id.not_in(hidden) if hidden else true()

    def require(self, permission: str) -> None:
        if not self.can(permission):
            if self.view_only:
                raise Forbidden(READONLY_MESSAGE)
            label = next(name for key, name, _ in PERMISSIONS if key == permission)
            raise Forbidden(f"Tu rol ({self.role_name}) no tiene el permiso «{label}». Pídeselo al desarrollador.")

    def covers(self, other: "Access") -> bool:
        """¿`other` no supera en nada a este acceso? Evita que alguien dé a otra persona más de lo que él tiene."""
        if self.is_owner:
            return True
        if other.is_owner or not other.permissions <= self.permissions or _RANK[other.default] > _RANK[self.default]:
            return False
        return all(_RANK[other.level(cid)] <= _RANK[self.level(cid)] for cid in {*self.clients, *other.clients})


READONLY_MESSAGE = "Tu cuenta es de solo lectura: puedes ver, pero no crear, cambiar ni borrar datos."
CLIENT_READONLY_MESSAGE = "Tienes este cliente en modo de solo lectura: puedes ver sus datos, pero no cambiarlos."


def role_access(db: Session, role: AccessRole | None, key: str | None = None) -> Access:
    """Acceso que da un rol, sin las excepciones de ninguna persona. `key`: rol predeterminado sin cambios guardados."""
    if role is None:
        name, _, permissions, default = PRESETS[key]
        return Access(name, permissions, default)
    grants = dict(db.execute(select(RoleClientAccess.client_id, RoleClientAccess.level).where(RoleClientAccess.role_id == role.id)).all())
    return Access(role.name, ALL_PERMISSIONS & set(role.permissions or ()), role.client_access, grants)


def role_row(db: Session, user: AdminUser) -> AccessRole | None:
    if user.role == ROLE_CUSTOM:
        return db.get(AccessRole, user.custom_role_id) if user.custom_role_id else None
    return db.scalar(select(AccessRole).where(AccessRole.system_key == user.role))


def access_of(db: Session, user: AdminUser) -> Access:
    """Acceso efectivo de una persona. Se lee de la base en cada petición: un cambio de rol vale de inmediato."""
    if user.role == ROLE_OWNER:
        return Access(OWNER_NAME, ALL_PERMISSIONS, LEVEL_WRITE, is_owner=True)
    row = role_row(db, user)
    if row is None and user.role not in PRESETS:      # rol personalizado que ya no existe: sin acceso a nada
        return Access("Sin rol")
    base = role_access(db, row, user.role)
    own = dict(db.execute(select(UserClientAccess.client_id, UserClientAccess.level).where(UserClientAccess.admin_user_id == user.id)).all())
    return Access(base.role_name, base.permissions, base.default, {**base.clients, **own}) if own else base


def may_approve(user: AdminUser, access: Access) -> bool:
    """Por su rol, o porque se le dio ese permiso a esa persona. Una cuenta de solo lectura, nunca."""
    return access.can(USERS_APPROVE) or (bool(user.can_approve) and user.role != ROLE_READONLY)


def can_access_client(access: Access, client: Client) -> bool:
    return access.sees(client.id)


# ---------------------------------------------------------------- escrituras (POST/PUT/PATCH/DELETE)
SELF, OWNER, SERVICE = "self", "owner", "service"
_ID = r"[0-9a-fA-F-]{36}"
# Rutas de la CUENTA (sin cliente activo). `SELF`: su propia sesión y perfil, cualquier rol. `OWNER`: solo el desarrollador.
# `SERVICE`: lo comprueba el servicio (gestión de usuarios). Una ruta de cuenta que no esté aquí se niega.
ACCOUNT_WRITES = tuple((re.compile(rf"^/api/v1/{path}$"), rule) for path, rule in (
    (r"auth/(logout|logout-all|change-password|profile|avatar)", SELF),
    (rf"auth/sessions/{_ID}", SELF),
    (r"clients", CLIENTS_CREATE),
    (rf"clients/{_ID}", SERVICE),                       # editar o eliminar: además del permiso, nivel sobre ese cliente
    (rf"clients/{_ID}/(archive|restore)", SERVICE),
    (r"taxpayers(/.+)?", DIRECTORY),
    (r"settings/.+", OFFICE),
    (rf"document-categories(/{_ID})?", OFFICE),
    (r"users/.+", SERVICE),
    (r"roles(/.+)?", OWNER),
    (r"drive/.+", OWNER),
))
# Con cliente activo: operaciones del escáner que no guardan nada (leer texto, extraer datos, generar un archivo).
NO_SAVE_WRITES = re.compile(r"^/api/v1/scanner/(extract|export|pdf-text)$")
_DOWNLOADS = re.compile(r"/(pdf|download|data)$|^/api/v1/scanner/export$")
_INLINE = re.compile(r"^/api/v1/documents/")      # `inline=true`: abrir en pantalla; la ruta niega lo que no se pueda mostrar así


def account_rule(path: str) -> str | None:
    return next((rule for pattern, rule in ACCOUNT_WRITES if pattern.match(path)), None)


def check_account_write(access: Access, path: str) -> None:
    rule = account_rule(path)
    if rule == SELF or access.is_owner:
        return
    if rule in (None, OWNER):
        raise Forbidden(READONLY_MESSAGE if access.view_only else "Solo el desarrollador de la cuenta puede hacer esto.")
    if rule == SERVICE:
        if access.view_only:
            raise Forbidden(READONLY_MESSAGE)
        return
    access.require(rule)


def check_client_write(access: Access, client_id: uuid.UUID, permission: str | None = None) -> None:
    if not access.writes(client_id):
        raise Forbidden(READONLY_MESSAGE if access.view_only else CLIENT_READONLY_MESSAGE)
    if permission:
        access.require(permission)


def check_client_request(access: Access, client_id: uuid.UUID, *, method: str, path: str, inline: bool) -> None:
    """Regla común de TODAS las rutas con cliente activo."""
    if _DOWNLOADS.search(path) and not (inline and _INLINE.match(path)):
        access.require(EXPORT)
    if method in ("GET", "HEAD", "OPTIONS") or NO_SAVE_WRITES.match(path):
        return
    check_client_write(access, client_id, RECORDS_DELETE if method == "DELETE" else None)
