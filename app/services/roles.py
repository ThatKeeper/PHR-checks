"""Roles personalizados y predeterminados, y acceso de cada rol y persona a cada cliente. Los administra solo el
desarrollador; quien gestiona usuarios puede asignar los roles que no superen al suyo."""
import uuid
from collections import Counter

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.permissions import (
    ALL_PERMISSIONS, OWNER_NAME, PERMISSIONS, PRESETS, USERS_MANAGE, Access, access_of, role_access,
)
from app.models import AccessRole, AdminUser, Client, RoleClientAccess, UserClientAccess
from app.models.access import LEVELS
from app.models.admin_user import PRESET_ROLES, ROLE_CUSTOM, ROLE_OWNER
from app.services import audit
from app.services.records import Actor

MAX_ROLES = 50


def require_owner(access: Access) -> None:
    if not access.is_owner:
        raise Forbidden("Solo el desarrollador de la cuenta puede hacer esto.")


def _grants(db: Session, model, column, owner_id: uuid.UUID) -> dict[str, str]:
    return {str(cid): level for cid, level in db.execute(select(model.client_id, model.level).where(column == owner_id))}


def _custom(db: Session, key: str) -> AccessRole:
    try:
        role = db.get(AccessRole, uuid.UUID(key))
    except ValueError:
        role = None
    if role is None or role.system_key:
        raise NotFound("El rol no existe.")
    return role


def resolve(db: Session, key: str) -> tuple[str, uuid.UUID | None, Access]:
    """Clave del selector («admin», «member», «readonly» o el id de un rol) → (código, id del rol personalizado, acceso)."""
    if key in PRESET_ROLES:
        row = db.scalar(select(AccessRole).where(AccessRole.system_key == key))
        return key, None, role_access(db, row, key)
    try:
        role = _custom(db, key)
    except NotFound as exc:
        raise ValidationFailed("role", "Rol no válido.") from exc
    return ROLE_CUSTOM, role.id, role_access(db, role)


def key_of(user: AdminUser) -> str:
    return str(user.custom_role_id) if user.role == ROLE_CUSTOM else user.role


def names(db: Session) -> dict[str, str]:
    """Clave → nombre de todos los roles."""
    out = {ROLE_OWNER: OWNER_NAME, **{key: preset[0] for key, preset in PRESETS.items()}}
    out.update({str(r.id): r.name for r in db.scalars(select(AccessRole).where(AccessRole.system_key.is_(None)).order_by(AccessRole.name))})
    return out


def _view(db: Session, key: str, row: AccessRole | None, users: int) -> dict:
    access = role_access(db, row, key)
    return {
        "key": key, "system": key in PRESETS, "name": access.role_name, "description": PRESETS[key][1] if key in PRESETS else row.description,
        "permissions": [p for p, _, _ in PERMISSIONS if p in access.permissions], "client_access": access.default,
        "clients": {str(cid): level for cid, level in access.clients.items()}, "users": users,
    }


def list_roles(db: Session, viewer: Access) -> list[dict]:
    """El desarrollador ve la configuración completa; quien gestiona usuarios, solo los roles que puede asignar."""
    rows = list(db.scalars(select(AccessRole).order_by(AccessRole.name)))
    system = {r.system_key: r for r in rows if r.system_key}
    used = Counter(key_of(u) for u in db.scalars(select(AdminUser)))
    views = [(key, system.get(key)) for key in PRESET_ROLES] + [(str(r.id), r) for r in rows if not r.system_key]
    if viewer.is_owner:
        return [_view(db, key, row, used[key]) for key, row in views]
    out = []
    for key, row in views:
        access = role_access(db, row, key)
        if viewer.covers(access) and not access.can(USERS_MANAGE):
            out.append({"key": key, "system": key in PRESETS, "name": access.role_name})
    return out


def _clean(db: Session, data: dict, *, exclude: uuid.UUID | None, system: bool) -> dict:
    permissions = [p for p, _, _ in PERMISSIONS if p in set(data["permissions"])]
    unknown = set(data["permissions"]) - ALL_PERMISSIONS
    if unknown:
        raise ValidationFailed("permissions", "Hay un permiso que no existe.")
    out = {"permissions": permissions, "client_access": data["client_access"]}
    if system:
        return out
    name = " ".join((data.get("name") or "").split())
    if not 2 <= len(name) <= 60:
        raise ValidationFailed("name", "Escribe un nombre de 2 a 60 caracteres.")
    taken = {OWNER_NAME.lower(), *(p[0].lower() for p in PRESETS.values())}
    taken |= {n.lower() for n in db.scalars(select(AccessRole.name).where(AccessRole.id != exclude) if exclude else select(AccessRole.name))}
    if name.lower() in taken:
        raise ValidationFailed("name", "Ya existe un rol con ese nombre.")
    return {**out, "name": name, "description": (data.get("description") or "").strip() or None}


def _set_grants(db: Session, model, owner_column: str, owner_id: uuid.UUID, clients: dict[uuid.UUID, str]) -> None:
    if any(level not in LEVELS for level in clients.values()):
        raise ValidationFailed("clients", "Nivel de acceso no válido.")
    found = set(db.scalars(select(Client.id).where(Client.id.in_(list(clients))))) if clients else set()
    if set(clients) - found:
        raise ValidationFailed("clients", "Uno de los clientes ya no existe. Recarga la página.")
    db.execute(delete(model).where(getattr(model, owner_column) == owner_id))
    db.add_all([model(**{owner_column: owner_id}, client_id=cid, level=level) for cid, level in clients.items()])


def _commit(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def save_role(db: Session, viewer: Access, actor: Actor, key: str | None, data: dict) -> dict:
    """Crea (key=None) o guarda un rol. De uno predeterminado cambian los permisos y los clientes, no el nombre."""
    require_owner(viewer)
    system = key in PRESET_ROLES
    if system:
        role = db.scalar(select(AccessRole).where(AccessRole.system_key == key))
    elif key:
        role = _custom(db, key)
    else:
        role = None
        if (db.scalar(select(func.count()).select_from(AccessRole).where(AccessRole.system_key.is_(None))) or 0) >= MAX_ROLES:
            raise ValidationFailed("name", f"Se admiten hasta {MAX_ROLES} roles personalizados.")
    values = _clean(db, data, exclude=role.id if role else None, system=system)
    before = _view(db, key or str(role.id), role, 0) if (role or system) else None
    if role is None:
        role = AccessRole(**values, **({"system_key": key, "name": PRESETS[key][0]} if system else {}))
        db.add(role)
    else:
        for field, value in values.items():
            setattr(role, field, value)
    try:
        db.flush()
        _set_grants(db, RoleClientAccess, "role_id", role.id, data["clients"])
        db.flush()
        view = _view(db, key if system else str(role.id), role, 0)
        audit.record(db, action="update" if before else "create", entity_type="access_role", entity_id=str(role.id),
                     admin_user_id=actor.admin_user_id, before=before, after=view, ip_address=actor.ip_address)
    except Exception:
        db.rollback()
        raise
    _commit(db)
    return view


def delete_role(db: Session, viewer: Access, actor: Actor, key: str) -> None:
    """Borra un rol personalizado sin usuarios. En uno predeterminado, vuelve a sus valores de fábrica."""
    require_owner(viewer)
    role = db.scalar(select(AccessRole).where(AccessRole.system_key == key)) if key in PRESET_ROLES else _custom(db, key)
    if role is None:
        return
    in_use = db.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.custom_role_id == role.id)) or 0
    if in_use:
        raise Conflict(f"{in_use} {'persona tiene' if in_use == 1 else 'personas tienen'} este rol. Asígnales otro antes de eliminarlo.", code="role_in_use")
    before = _view(db, key, role, 0)
    db.execute(delete(RoleClientAccess).where(RoleClientAccess.role_id == role.id))
    db.delete(role)
    audit.record(db, action="delete", entity_type="access_role", entity_id=str(role.id), admin_user_id=actor.admin_user_id,
                 before=before, ip_address=actor.ip_address)
    _commit(db)


# ---------------------------------------------------------------- acceso de una persona a cada cliente
def _person(db: Session, user_id: uuid.UUID) -> AdminUser:
    user = db.get(AdminUser, user_id)
    if user is None:
        raise NotFound("El usuario no existe.")
    if user.is_owner:
        raise Forbidden("El desarrollador siempre tiene acceso a todos los clientes.")
    return user


def user_clients(db: Session, viewer: Access, user_id: uuid.UUID) -> dict:
    """Excepciones de la persona y lo que le daría su rol en cada cliente (para mostrar «Según su rol: …»)."""
    require_owner(viewer)
    user = _person(db, user_id)
    own = _grants(db, UserClientAccess, UserClientAccess.admin_user_id, user.id)
    code = key_of(user)
    try:
        by_role = resolve(db, code)[2]
    except ValidationFailed:
        by_role = access_of(db, user)
    return {"clients": own, "role_name": by_role.role_name, "role_default": by_role.default,
            "role_clients": {str(cid): level for cid, level in by_role.clients.items()}}


def save_user_clients(db: Session, viewer: Access, actor: Actor, user_id: uuid.UUID, clients: dict[uuid.UUID, str]) -> dict:
    require_owner(viewer)
    user = _person(db, user_id)
    before = _grants(db, UserClientAccess, UserClientAccess.admin_user_id, user.id)
    try:
        _set_grants(db, UserClientAccess, "admin_user_id", user.id, clients)
        audit.record(db, action="update", entity_type="user_client_access", entity_id=str(user.id), admin_user_id=actor.admin_user_id,
                     before={"clients": before}, after={"clients": {str(c): level for c, level in clients.items()}, "email": user.email},
                     ip_address=actor.ip_address)
    except Exception:
        db.rollback()
        raise
    _commit(db)
    return user_clients(db, viewer, user_id)


def client_choices(db: Session) -> list[dict]:
    rows = db.scalars(select(Client).order_by(Client.archived_at.is_not(None), Client.legal_name))
    return [{"id": c.id, "legal_name": c.legal_name, "rnc": c.rnc, "archived": c.archived_at is not None} for c in rows]
