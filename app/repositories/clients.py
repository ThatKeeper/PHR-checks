import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.client import Client


class ClientRepository:
    """Los clientes no tienen `client_id`: son el ámbito. El acceso se autoriza en core/permissions."""

    def __init__(self, db: Session):
        self.db = db

    def get(self, client_id: uuid.UUID, *, include_archived: bool = False) -> Client | None:
        stmt = select(Client).where(Client.id == client_id)
        if not include_archived:
            stmt = stmt.where(Client.archived_at.is_(None))
        return self.db.scalar(stmt)

    def list(self, *, search: str | None = None, include_archived: bool = False, limit: int = 50, offset: int = 0):
        stmt = select(Client)
        if not include_archived:
            stmt = stmt.where(Client.archived_at.is_(None))
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(or_(Client.legal_name.ilike(like), Client.rnc.ilike(like)))
        stmt = stmt.order_by(Client.legal_name).limit(max(1, min(limit, 200))).offset(max(0, offset))
        return list(self.db.scalars(stmt))
