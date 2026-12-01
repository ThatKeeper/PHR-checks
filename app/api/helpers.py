"""Utilidades comunes de los endpoints."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.core.database import get_db
from app.core.errors import NotFound, ValidationFailed
from app.services.records import RecordService


class Page:
    """Parámetros de paginación (inyectable con Depends)."""

    def __init__(self, limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0)):
        self.limit, self.offset = limit, offset


def check_period(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise ValidationFailed("date_from", "La fecha inicial no puede ser posterior a la final.")


def record_service(db: Session, ctx: ClientContext, request: Request, repo_cls, entity_type: str) -> RecordService:
    return RecordService(db, repo_cls(db, ctx.client_id), entity_type=entity_type, actor=actor_from(request, ctx.auth))


def reject_nulls(changes: dict, nullable: set[str]) -> None:
    """En PATCH, un valor null solo se acepta en campos opcionales."""
    for key, value in changes.items():
        if value is None and key not in nullable:
            raise ValidationFailed(key, "Este campo no puede quedar vacío.")


def jsonify(value: Any) -> Any:
    """Decimal → texto (sin perder precisión) en respuestas armadas como diccionarios."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {k: jsonify(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonify(v) for v in value]
    return value


def get_or_404(repo, obj_id: uuid.UUID, *, include_archived: bool = False):
    obj = repo.get(obj_id, include_archived=include_archived)
    if obj is None:
        raise NotFound("El registro no existe.")
    return obj
