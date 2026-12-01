"""Operaciones auditadas sobre registros de un cliente (crear, editar, archivar, eliminar).

Cada operación y su registro de auditoría se confirman en UNA sola transacción: si la auditoría
falla, el cambio se revierte. Los módulos de la Fase 3 usan esta clase en lugar de tocar el repositorio.
"""
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Generic, TypeVar

from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.repositories.scoped import ClientScopedRepository
from app.services import audit

T = TypeVar("T")


@dataclass(frozen=True)
class Actor:
    admin_user_id: uuid.UUID
    ip_address: str | None = None


class RecordService(Generic[T]):
    def __init__(self, db: Session, repo: ClientScopedRepository[T], *, entity_type: str, actor: Actor):
        self.db = db
        self.repo = repo
        self.entity_type = entity_type
        self.actor = actor

    def _audit(self, action: str, obj: T, before: dict | None, after: dict | None) -> None:
        audit.record(
            self.db,
            action=action,
            entity_type=self.entity_type,
            entity_id=str(obj.id),
            admin_user_id=self.actor.admin_user_id,
            client_id=self.repo.client_id,
            before=before,
            after=after,
            ip_address=self.actor.ip_address,
        )

    def _require(self, obj_id: uuid.UUID, include_archived: bool = False) -> T:
        obj = self.repo.get(obj_id, include_archived=include_archived)
        if obj is None:
            raise NotFound("El registro no existe.")
        return obj

    def _commit(self) -> None:
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def create(self, data: dict[str, Any], hook: Callable[[T], None] | None = None) -> T:
        """`hook(obj)` corre dentro de la misma transacción (p. ej. para crear líneas hijas)."""
        try:
            obj = self.repo.add(data)
            if hook:
                hook(obj)
            self._audit("create", obj, None, audit.snapshot(obj))
        except Exception:
            self.db.rollback()
            raise
        self._commit()
        return obj

    def update(self, obj_id: uuid.UUID, changes: dict[str, Any], hook: Callable[[T], None] | None = None) -> T:
        try:
            obj = self._require(obj_id)
            before = audit.snapshot(obj)
            self.repo.update(obj, changes)
            if hook:
                hook(obj)
            self._audit("update", obj, before, audit.snapshot(obj))
        except Exception:
            self.db.rollback()
            raise
        self._commit()
        return obj

    def archive(self, obj_id: uuid.UUID) -> T:
        try:
            obj = self._require(obj_id)
            before = audit.snapshot(obj)
            self.repo.archive(obj)
            self._audit("archive", obj, before, audit.snapshot(obj))
        except Exception:
            self.db.rollback()
            raise
        self._commit()
        return obj

    def restore(self, obj_id: uuid.UUID) -> T:
        try:
            obj = self._require(obj_id, include_archived=True)
            before = audit.snapshot(obj)
            self.repo.restore(obj)
            self._audit("update", obj, before, audit.snapshot(obj))
        except Exception:
            self.db.rollback()
            raise
        self._commit()
        return obj

    def delete(self, obj_id: uuid.UUID, hook: Callable[[T], None] | None = None) -> None:
        """Borrado definitivo (acción 'delete'), con confirmación en la interfaz."""
        try:
            obj = self._require(obj_id, include_archived=True)
            if hook:
                hook(obj)
            before = audit.snapshot(obj)
            self._audit("delete", obj, before, None)
            self.repo.delete(obj)
        except Exception:
            self.db.rollback()
            raise
        self._commit()
