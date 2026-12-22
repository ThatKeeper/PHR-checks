"""Clientes contables: RNC único entre activos, archivado y eliminación (con cascada confirmada)."""
import uuid

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.database import Base
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.permissions import Access
from app.models import AuditLog, Client, UserClientAccess
from app.models.access import LEVEL_WRITE
from app.models.mixins import utcnow
from app.services import audit
from app.services.records import Actor
from app.services.validators import blank_to_none, normalize_rnc

_SKIP_TABLES = {"audit_logs", "clients"}
_ACCESS_TABLES = {"role_client_access", "user_client_access"}   # quién ve al cliente: se borra con él, pero no son datos suyos


def _ensure_unique_rnc(db: Session, rnc: str, exclude_id: uuid.UUID | None = None, access: Access | None = None) -> None:
    stmt = select(Client).where(Client.rnc == rnc, Client.archived_at.is_(None))
    if exclude_id:
        stmt = stmt.where(Client.id != exclude_id)
    other = db.scalar(stmt)
    if other:
        if access and not access.sees(other.id):      # no se revela el nombre de un cliente que esta persona no ve
            raise ValidationFailed("rnc", "Ya existe un cliente activo con este RNC.")
        raise ValidationFailed("rnc", f"Ya existe un cliente activo con este RNC: {other.legal_name}.")


def _clean(data: dict) -> dict:
    out = dict(data)
    if "rnc" in out:
        out["rnc"] = normalize_rnc(out["rnc"])
    for key in ("email", "address"):
        if key in out:
            out[key] = blank_to_none(out[key])
    return out


def _commit(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def _log(db, actor, action, client, before, after):
    audit.record(
        db, action=action, entity_type="client", entity_id=str(client.id), admin_user_id=actor.admin_user_id,
        client_id=client.id, before=before, after=after, ip_address=actor.ip_address,
    )


def get_client(db: Session, client_id: uuid.UUID) -> Client:
    client = db.get(Client, client_id)
    if client is None:
        raise NotFound("El cliente no existe.")
    return client


def create_client(db: Session, actor: Actor, data: dict, access: Access | None = None) -> Client:
    data = _clean(data)
    _ensure_unique_rnc(db, data["rnc"], access=access)
    client = Client(**data)
    try:
        db.add(client)
        db.flush()
        if access and not access.writes(client.id):      # quien lo crea puede trabajar con él aunque su rol no vea clientes nuevos
            db.add(UserClientAccess(admin_user_id=actor.admin_user_id, client_id=client.id, level=LEVEL_WRITE))
        _log(db, actor, "create", client, None, audit.snapshot(client))
    except Exception:
        db.rollback()
        raise
    _commit(db)
    return client


def update_client(db: Session, actor: Actor, client_id: uuid.UUID, changes: dict, access: Access | None = None) -> Client:
    client = get_client(db, client_id)
    changes = _clean(changes)
    if "rnc" in changes and client.archived_at is None:
        _ensure_unique_rnc(db, changes["rnc"], exclude_id=client.id, access=access)
    before = audit.snapshot(client)
    try:
        for key, value in changes.items():
            setattr(client, key, value)
        db.flush()
        _log(db, actor, "update", client, before, audit.snapshot(client))
    except Exception:
        db.rollback()
        raise
    _commit(db)
    return client


def archive_client(db: Session, actor: Actor, client_id: uuid.UUID) -> Client:
    """Archivar conserva todos sus datos y documentos; solo deja de aparecer en listados activos."""
    client = get_client(db, client_id)
    before = audit.snapshot(client)
    client.archived_at = utcnow()
    _log(db, actor, "archive", client, before, audit.snapshot(client))
    _commit(db)
    return client


def restore_client(db: Session, actor: Actor, client_id: uuid.UUID, access: Access | None = None) -> Client:
    client = get_client(db, client_id)
    _ensure_unique_rnc(db, client.rnc, exclude_id=client.id, access=access)
    before = audit.snapshot(client)
    client.archived_at = None
    _log(db, actor, "update", client, before, audit.snapshot(client))
    _commit(db)
    return client


def client_usage(db: Session, client_id: uuid.UUID) -> dict[str, int]:
    usage: dict[str, int] = {}
    for table in Base.metadata.sorted_tables:
        if table.name in _SKIP_TABLES | _ACCESS_TABLES or "client_id" not in table.c:
            continue
        count = db.scalar(select(func.count()).select_from(table).where(table.c.client_id == client_id)) or 0
        if count:
            usage[table.name] = int(count)
    return usage


def delete_client(db: Session, actor: Actor, client_id: uuid.UUID, *, cascade: bool) -> None:
    """Borrado definitivo. Sin `cascade`, falla si el cliente tiene datos (la interfaz pide confirmación
    y reintenta con cascade=true). Incluye documentos y archivos."""
    client = get_client(db, client_id)
    usage = client_usage(db, client.id)
    if usage and not cascade:
        raise Conflict(
            "Este cliente tiene registros asociados. Si lo eliminas, se borrarán también de forma definitiva.",
            code="client_has_data", details=usage,
        )
    before = audit.snapshot(client)
    try:
        for table in reversed(Base.metadata.sorted_tables):  # hijos antes que padres
            if table.name in _SKIP_TABLES or "client_id" not in table.c:
                continue
            db.execute(delete(table).where(table.c.client_id == client.id))
        # La auditoría se conserva, desvinculada del cliente (su foto queda en before_data).
        db.execute(update(AuditLog).where(AuditLog.client_id == client.id).values(client_id=None))
        db.delete(client)
        db.flush()
        audit.record(
            db, action="delete", entity_type="client", entity_id=str(client_id), admin_user_id=actor.admin_user_id,
            before=before, after={"deleted_records": usage}, ip_address=actor.ip_address,
        )
    except Exception:
        db.rollback()
        raise
    _commit(db)
    # Los archivos se borran DESPUÉS de confirmar la base de datos: si esta falla, no se pierde ningún archivo.
    from app.services.documents.storage import get_storage

    get_storage().delete_client_tree(client_id)


def list_clients(db: Session, access: Access, *, q: str | None, archived: bool, limit: int, offset: int) -> tuple[list[Client], int]:
    stmt = select(Client).where(access.visible_filter(), Client.archived_at.is_not(None) if archived else Client.archived_at.is_(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Client.legal_name.ilike(like), Client.rnc.ilike(like), Client.phone.ilike(like)))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(Client.legal_name).limit(limit).offset(offset))
    return list(rows), total
