"""Datos propios de los formatos DGII: NCF anulados (608) y directorio de contribuyentes (RNC → nombre)."""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Index, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ClientScopedMixin, TimestampMixin, utcnow


class VoidedNcf(ClientScopedMixin, TimestampMixin, Base):
    """Comprobante emitido por el cliente y anulado (Formato 608)."""

    __tablename__ = "voided_ncfs"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_voided_ncfs_client_id_id"),
        UniqueConstraint("client_id", "ncf", name="uq_voided_ncfs_client_id_ncf"),
        Index("ix_voided_ncfs_client_id_date", "client_id", "voucher_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    ncf: Mapped[str] = mapped_column(String(19), nullable=False)
    voucher_date: Mapped[date] = mapped_column(Date, nullable=False)
    void_type: Mapped[str] = mapped_column(String(2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Taxpayer(Base):
    """Directorio compartido de contribuyentes (la hoja «BD» del control 606): RNC/cédula → nombre.

    Se alimenta a mano, al importar un Excel o el listado de RNC de la DGII, y solo con cada compra/venta guardada.
    No pertenece a un cliente: es una libreta de direcciones común de la oficina."""

    __tablename__ = "taxpayers"
    __table_args__ = (Index("ix_taxpayers_name", "name"),)

    rnc: Mapped[str] = mapped_column(String(11), primary_key=True)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")  # manual | app | excel | dgii
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now())
