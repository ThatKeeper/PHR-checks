import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Index, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin


class Liability(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    __tablename__ = "liabilities"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_liabilities_client_id_id"),
        Index("ix_liabilities_client_id", "client_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    concept: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)


class EquityEntry(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    __tablename__ = "equity_entries"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_equity_entries_client_id_id"),
        Index("ix_equity_entries_client_id", "client_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    concept: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
