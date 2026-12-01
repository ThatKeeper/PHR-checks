"""Cotizaciones.

ESTRUCTURA PROVISIONAL: la documentación fuente solo menciona la pestaña. Estos campos siguen la
propuesta de BACKEND_SCHEMA §3.12 y deben confirmarse contra la aplicación original antes de migrar datos.
No se inventan estados ni reglas: `status` es texto libre hasta que se definan.
"""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin

_ACTIVE = text("archived_at IS NULL")


class Quotation(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    __tablename__ = "quotations"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_quotations_client_id_id"),
        Index(
            "uq_quotations_client_id_quotation_number_active", "client_id", "quotation_number",
            unique=True, postgresql_where=_ACTIVE, sqlite_where=_ACTIVE,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quotation_number: Mapped[str] = mapped_column(String(50), nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", server_default="draft")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class QuotationItem(ClientScopedMixin, Base):
    __tablename__ = "quotation_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "quotation_id"], ["quotations.client_id", "quotations.id"],
            name="fk_quotation_items_quotation", ondelete="CASCADE",
        ),
        Index("ix_quotation_items_client_id_quotation_id", "client_id", "quotation_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quotation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
