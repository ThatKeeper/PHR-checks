import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, Index, Numeric, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin

TRANSACTION_TYPES = ("sale", "purchase", "expense")


class Transaction(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    """Ventas, compras y gastos en una sola tabla (`type`).

    No se imponen restricciones de signo a los importes base (pueden existir notas de crédito).
    El NCF NO es único a nivel de base de datos: la detección de duplicados es una validación de servicio.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_transactions_client_id_id"),
        CheckConstraint("type IN ('sale','purchase','expense')", name="type_valid"),
        CheckConstraint("itbis_rate IS NULL OR (itbis_rate >= 0 AND itbis_rate <= 100)", name="itbis_rate_range"),
        CheckConstraint("exempt_amount >= 0", name="exempt_nonnegative"),
        CheckConstraint("withheld_amount >= 0", name="withheld_nonnegative"),
        Index("ix_transactions_client_id_type_date", "client_id", "type", "transaction_date"),
        Index("ix_transactions_client_id_ncf", "client_id", "ncf"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    ncf: Mapped[str | None] = mapped_column(String(19), nullable=True)
    third_party_name: Mapped[str] = mapped_column(String(200), nullable=False)
    third_party_rnc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    itbis_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    itbis_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    exempt_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    withheld_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
