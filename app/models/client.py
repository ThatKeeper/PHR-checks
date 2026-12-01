import uuid

from sqlalchemy import Boolean, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, TimestampMixin


class Client(TimestampMixin, ArchivableMixin, Base):
    """Empresa cuya contabilidad administra PHR. No es un usuario que inicia sesión."""

    __tablename__ = "clients"
    __table_args__ = (
        Index("ix_clients_rnc", "rnc"),
        Index("ix_clients_legal_name", "legal_name"),
        Index("ix_clients_is_active", "is_active"),
        # No pueden existir dos clientes ACTIVOS con el mismo RNC (archivar libera el RNC).
        Index(
            "uq_clients_rnc_active", "rnc", unique=True,
            postgresql_where=text("archived_at IS NULL"), sqlite_where=text("archived_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    rnc: Mapped[str] = mapped_column(String(20), nullable=False)
    tax_regime: Mapped[str] = mapped_column(String(50), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
