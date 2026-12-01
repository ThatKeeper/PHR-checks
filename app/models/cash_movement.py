import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKeyConstraint, Index, Numeric, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin


class CashMovement(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    """Movimiento REAL de caja. El importe es positivo; el signo lo da `direction`."""

    __tablename__ = "cash_movements"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_cash_movements_client_id_id"),
        CheckConstraint("direction IN ('inflow','outflow')", name="direction_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        ForeignKeyConstraint(
            ["client_id", "document_id"], ["documents.client_id", "documents.id"],
            name="fk_cash_movements_document",
        ),
        Index("ix_cash_movements_client_id_movement_date", "client_id", "movement_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    movement_date: Mapped[date] = mapped_column(Date, nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
