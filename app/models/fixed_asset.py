import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, Index, Numeric, String, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin


class FixedAsset(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    """Activo fijo. La depreciación acumulada se DERIVA (no se guarda) para no duplicar saldos."""

    __tablename__ = "fixed_assets"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_fixed_assets_client_id_id"),
        CheckConstraint("depreciation_method IN ('straight_line')", name="method_valid"),
        CheckConstraint("cost >= 0", name="cost_nonnegative"),
        CheckConstraint("useful_life_years > 0", name="useful_life_positive"),
        CheckConstraint("residual_value >= 0 AND residual_value <= cost", name="residual_range"),
        Index("ix_fixed_assets_client_id_acquisition_date", "client_id", "acquisition_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    useful_life_years: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    depreciation_method: Mapped[str] = mapped_column(
        String(32), nullable=False, default="straight_line", server_default="straight_line"
    )
    residual_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
