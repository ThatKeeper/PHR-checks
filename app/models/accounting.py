"""Catálogo de cuentas, líneas de factura, kardex de inventario y abonos de cuentas por cobrar y pagar (v1.7)."""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint, Uuid, text, true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ClientScopedMixin, TimestampMixin

ACCOUNT_GROUPS = ("asset", "liability", "equity", "income", "production", "cost", "expense")
ACCOUNT_NATURES = ("debit", "credit", "both")
MOVEMENT_KINDS = ("opening", "purchase", "sale", "adjustment", "waste", "production_in", "production_out")


class Account(ClientScopedMixin, TimestampMixin, Base):
    """Cuenta del catálogo de un cliente. El nivel y la cuenta madre se derivan del código (1.1.02 → 1.1)."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_accounts_client_id_id"),
        UniqueConstraint("client_id", "code", name="uq_accounts_client_id_code"),
        CheckConstraint("group_key IN ('asset','liability','equity','income','production','cost','expense')", name="group_valid"),
        CheckConstraint("nature IN ('debit','credit','both')", name="nature_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    group_key: Mapped[str] = mapped_column(String(16), nullable=False)
    nature: Mapped[str] = mapped_column(String(8), nullable=False)
    usage: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())


class TransactionLine(ClientScopedMixin, TimestampMixin, Base):
    """Artículo o servicio de una venta, compra o gasto. Con `item_id` mueve el inventario."""

    __tablename__ = "transaction_lines"
    __table_args__ = (
        ForeignKeyConstraint(["client_id", "transaction_id"], ["transactions.client_id", "transactions.id"],
                             name="fk_transaction_lines_transaction"),
        ForeignKeyConstraint(["client_id", "item_id"], ["inventory_items.client_id", "inventory_items.id"],
                             name="fk_transaction_lines_item"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_nonnegative"),
        Index("ix_transaction_lines_client_id_transaction_id", "client_id", "transaction_id"),
        Index("ix_transaction_lines_client_id_item_id", "client_id", "item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)      # cantidad × precio, sin ITBIS


class ProductionOrder(ClientScopedMixin, TimestampMixin, Base):
    """Lote producido: consume materiales al costo promedio y da entrada al producto terminado."""

    __tablename__ = "production_orders"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_production_orders_client_id_id"),
        ForeignKeyConstraint(["client_id", "item_id"], ["inventory_items.client_id", "inventory_items.id"],
                             name="fk_production_orders_item"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("labor_cost >= 0", name="labor_nonnegative"),
        CheckConstraint("overhead_cost >= 0", name="overhead_nonnegative"),
        Index("ix_production_orders_client_id_order_date", "client_id", "order_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    lot: Mapped[str | None] = mapped_column(String(60), nullable=True)
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    materials_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    labor_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    overhead_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class InventoryMovement(ClientScopedMixin, TimestampMixin, Base):
    """Kardex. `quantity` y `total_cost` llevan signo: positivos entran, negativos salen."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        ForeignKeyConstraint(["client_id", "item_id"], ["inventory_items.client_id", "inventory_items.id"],
                             name="fk_inventory_movements_item"),
        ForeignKeyConstraint(["client_id", "transaction_id"], ["transactions.client_id", "transactions.id"],
                             name="fk_inventory_movements_transaction"),
        ForeignKeyConstraint(["client_id", "production_id"], ["production_orders.client_id", "production_orders.id"],
                             name="fk_inventory_movements_production"),
        CheckConstraint("kind IN ('opening','purchase','sale','adjustment','waste','production_in','production_out')", name="kind_valid"),
        Index("ix_inventory_movements_client_id_item_id", "client_id", "item_id"),
        Index("ix_inventory_movements_client_id_date", "client_id", "movement_date"),
        Index("ix_inventory_movements_client_id_transaction_id", "client_id", "transaction_id"),
        Index("ix_inventory_movements_client_id_production_id", "client_id", "production_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    production_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    movement_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=0, server_default=text("0"))
    total_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)


class Settlement(ClientScopedMixin, TimestampMixin, Base):
    """Cobro de una venta a crédito o pago de una compra o gasto a crédito."""

    __tablename__ = "settlements"
    __table_args__ = (
        ForeignKeyConstraint(["client_id", "transaction_id"], ["transactions.client_id", "transactions.id"],
                             name="fk_settlements_transaction"),
        ForeignKeyConstraint(["client_id", "cash_movement_id"], ["cash_movements.client_id", "cash_movements.id"],
                             name="fk_settlements_cash_movement"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_settlements_client_id_transaction_id", "client_id", "transaction_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    cash_movement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    settlement_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
