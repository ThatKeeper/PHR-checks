import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Numeric, String, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin

_ACTIVE = text("archived_at IS NULL")

# Clases de inventario del catálogo de manufactura (cuentas 1.1.03 a 1.1.07) más la mercancía para reventa
INVENTORY_CATEGORIES = {
    "merchandise": "Mercancía para la venta", "raw_material": "Materia prima e insumos", "packaging": "Empaques y materiales",
    "in_process": "Producto en proceso", "finished": "Producto terminado", "in_transit": "Inventario en tránsito",
}


class InventoryItem(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    """El código es único por cliente entre artículos activos (un artículo archivado libera su código)."""

    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_inventory_items_client_id_id"),
        CheckConstraint("quantity >= 0", name="quantity_nonnegative"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_nonnegative"),
        CheckConstraint("sale_price >= 0", name="sale_price_nonnegative"),
        Index("ix_inventory_items_client_id_code", "client_id", "code"),
        Index(
            "uq_inventory_items_client_id_code_active", "client_id", "code",
            unique=True, postgresql_where=_ACTIVE, sqlite_where=_ACTIVE,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    # Costo promedio ponderado; con 6 decimales para no perder valor en insumos de centavos (etiquetas, gramos…)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="merchandise", server_default="merchandise")
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="unidad", server_default="unidad")
    min_stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0, server_default=text("0"))
