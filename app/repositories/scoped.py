"""Repositorio con alcance por cliente.

Toda consulta y toda escritura pasan por `client_id`. Un registro de otro cliente es indistinguible
de uno inexistente (devuelve None / NotFound), y `client_id` no se puede cambiar desde los datos recibidos.
"""
import uuid
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound

T = TypeVar("T")

PROTECTED_FIELDS = {"id", "client_id", "created_at", "archived_at"}


class CrossClientAccess(NotFound):
    """Se intentó operar sobre un registro de otro cliente. Se responde como 'no encontrado'."""


class ClientScopedRepository(Generic[T]):
    model: type[T]

    def __init__(self, db: Session, client_id: uuid.UUID):
        if client_id is None:
            raise ValueError("Se requiere client_id para acceder a datos de negocio.")
        self.db = db
        self.client_id = client_id

    # ------------------------------------------------------------ lectura
    def _select(self, include_archived: bool = False) -> Select:
        stmt = select(self.model).where(self.model.client_id == self.client_id)
        if not include_archived and hasattr(self.model, "archived_at"):
            stmt = stmt.where(self.model.archived_at.is_(None))
        return stmt

    def query(self, include_archived: bool = False) -> Select:
        """SELECT ya limitado al cliente; los servicios le añaden filtros propios."""
        return self._select(include_archived)

    def paginate(self, stmt: Select, *, order_by, limit: int = 25, offset: int = 0) -> tuple[list[T], int]:
        total = int(self.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
        order = order_by if isinstance(order_by, (list, tuple)) else [order_by]
        rows = self.db.scalars(stmt.order_by(*order).limit(max(1, min(limit, 200))).offset(max(0, offset)))
        return list(rows), total

    def get(self, obj_id: uuid.UUID, *, include_archived: bool = False) -> T | None:
        return self.db.scalar(self._select(include_archived).where(self.model.id == obj_id))

    def list(self, *, include_archived: bool = False, limit: int = 50, offset: int = 0, order_by=None) -> list[T]:
        stmt = self._select(include_archived)
        if order_by is not None:
            stmt = stmt.order_by(*order_by) if isinstance(order_by, (list, tuple)) else stmt.order_by(order_by)
        return list(self.db.scalars(stmt.limit(max(1, min(limit, 500))).offset(max(0, offset))))

    def count(self, *, include_archived: bool = False) -> int:
        stmt = select(func.count()).select_from(self._select(include_archived).subquery())
        return int(self.db.scalar(stmt) or 0)

    # ------------------------------------------------------------ escritura (sin commit)
    def _assert_owned(self, obj: T) -> None:
        if obj.client_id != self.client_id:
            raise CrossClientAccess("El registro no existe.")

    def add(self, data: dict[str, Any]) -> T:
        if "client_id" in data:
            raise ValueError("client_id lo asigna el repositorio; no puede venir en los datos.")
        obj = self.model(client_id=self.client_id, **data)
        self.db.add(obj)
        self.db.flush()
        return obj

    def update(self, obj: T, changes: dict[str, Any]) -> T:
        self._assert_owned(obj)
        forbidden = PROTECTED_FIELDS & changes.keys()
        if forbidden:
            raise ValueError(f"Campos no modificables: {', '.join(sorted(forbidden))}")
        columns = {c.key for c in self.model.__table__.columns}
        unknown = changes.keys() - columns
        if unknown:
            raise ValueError(f"Campos desconocidos: {', '.join(sorted(unknown))}")
        for key, value in changes.items():
            setattr(obj, key, value)
        self.db.flush()
        return obj

    def archive(self, obj: T) -> T:
        from app.models.mixins import utcnow

        self._assert_owned(obj)
        obj.archived_at = utcnow()
        self.db.flush()
        return obj

    def restore(self, obj: T) -> T:
        self._assert_owned(obj)
        obj.archived_at = None
        self.db.flush()
        return obj

    def delete(self, obj: T) -> None:
        """Borrado definitivo. Restringido: la base rechaza si otros registros dependen de este."""
        self._assert_owned(obj)
        self.db.delete(obj)
        self.db.flush()
