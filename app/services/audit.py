"""Registro de auditoría. El llamador hace commit junto con su operación."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog

VALID_ACTIONS = {"create", "update", "archive", "delete", "login", "logout", "export", "download", "import"}
_SENSITIVE = ("password", "token", "secret", "hash")


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: ("[omitido]" if any(s in str(k).lower() for s in _SENSITIVE) else _scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_scrub(v) for v in value]
    return _jsonable(value)  # UUID, fechas e importes se guardan como texto: la columna es JSON


def record(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    admin_user_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    before: dict | None = None,
    after: dict | None = None,
    ip_address: str | None = None,
) -> None:
    if action not in VALID_ACTIONS:
        raise ValueError(f"Acción de auditoría no válida: {action}")
    db.add(
        AuditLog(
            admin_user_id=admin_user_id,
            client_id=client_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            before_data=_scrub(before) if before else None,
            after_data=_scrub(after) if after else None,
            ip_address=ip_address,
        )
    )


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)  # los importes se guardan como texto para no perder precisión
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def snapshot(obj: Any) -> dict:
    """Foto de las columnas de un registro, segura para JSON y sin campos sensibles."""
    data = {col.key: _jsonable(getattr(obj, col.key)) for col in obj.__table__.columns}
    return _scrub(data)
