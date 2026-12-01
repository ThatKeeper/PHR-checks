from datetime import datetime, timezone

from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB

# JSONB en PostgreSQL; JSON genérico en SQLite (solo pruebas).
JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite devuelve fechas sin zona; PostgreSQL con zona. Normaliza a UTC con zona."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# ---------------------------------------------------------------- mixins reutilizables (Fase 2)
import uuid  # noqa: E402

from sqlalchemy import DateTime, ForeignKey, Uuid, func  # noqa: E402
from sqlalchemy.orm import Mapped, declared_attr, mapped_column  # noqa: E402


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class ArchivableMixin:
    """Archivado lógico: el registro se conserva, solo deja de aparecer en listados activos."""

    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ClientScopedMixin:
    """Todo dato de negocio pertenece a un cliente contable (`client_id` obligatorio)."""

    @declared_attr
    def client_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(Uuid, ForeignKey("clients.id"), nullable=False)
