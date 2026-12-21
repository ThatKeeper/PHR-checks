"""Inventario conectado a compras y ventas (kardex), catálogo de cuentas, producción y abonos (v1.7)

Solo añade tablas y columnas opcionales o con valor por defecto, y amplía los decimales del costo unitario.

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

MONEY = sa.Numeric(14, 2)
QTY = sa.Numeric(14, 3)
COST = sa.Numeric(18, 6)


def _base(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name=f"fk_{table}_client_id_clients"),
    ]


def _fk(name: str, column: str, target: str):
    return sa.ForeignKeyConstraint(["client_id", column], [f"{target}.client_id", f"{target}.id"], name=name)


def _zero(name: str, type_):
    return sa.Column(name, type_, nullable=False, server_default=sa.text("0"))


def upgrade() -> None:
    with op.batch_alter_table("transactions") as batch:
        batch.add_column(sa.Column("concept", sa.String(300), nullable=True))
        batch.add_column(sa.Column("account_code", sa.String(20), nullable=True))
    with op.batch_alter_table("inventory_items") as batch:
        batch.alter_column("unit_cost", existing_type=MONEY, type_=COST, existing_nullable=False)
        batch.add_column(sa.Column("category", sa.String(20), nullable=False, server_default="merchandise"))
        batch.add_column(sa.Column("unit", sa.String(20), nullable=False, server_default="unidad"))
        batch.add_column(_zero("min_stock", QTY))
    for table in ("fixed_assets", "liabilities", "equity_entries"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("account_code", sa.String(20), nullable=True))

    op.create_table(
        "accounts", *_base("accounts"),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("group_key", sa.String(16), nullable=False),
        sa.Column("nature", sa.String(8), nullable=False),
        sa.Column("usage", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("client_id", "id", name="uq_accounts_client_id_id"),
        sa.UniqueConstraint("client_id", "code", name="uq_accounts_client_id_code"),
        sa.CheckConstraint("group_key IN ('asset','liability','equity','income','production','cost','expense')", name=op.f("ck_accounts_group_valid")),
        sa.CheckConstraint("nature IN ('debit','credit','both')", name=op.f("ck_accounts_nature_valid")),
    )
    op.create_table(
        "transaction_lines", *_base("transaction_lines"),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        _zero("position", sa.Integer()),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", QTY, nullable=False),
        sa.Column("unit_price", COST, nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        _fk("fk_transaction_lines_transaction", "transaction_id", "transactions"),
        _fk("fk_transaction_lines_item", "item_id", "inventory_items"),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_transaction_lines_quantity_positive")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_transaction_lines_unit_price_nonnegative")),
    )
    op.create_index("ix_transaction_lines_client_id_transaction_id", "transaction_lines", ["client_id", "transaction_id"])
    op.create_index("ix_transaction_lines_client_id_item_id", "transaction_lines", ["client_id", "item_id"])
    op.create_table(
        "production_orders", *_base("production_orders"),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("lot", sa.String(60), nullable=True),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", QTY, nullable=False),
        _zero("materials_cost", MONEY), _zero("labor_cost", MONEY), _zero("overhead_cost", MONEY),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.UniqueConstraint("client_id", "id", name="uq_production_orders_client_id_id"),
        _fk("fk_production_orders_item", "item_id", "inventory_items"),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_production_orders_quantity_positive")),
        sa.CheckConstraint("labor_cost >= 0", name=op.f("ck_production_orders_labor_nonnegative")),
        sa.CheckConstraint("overhead_cost >= 0", name=op.f("ck_production_orders_overhead_nonnegative")),
    )
    op.create_index("ix_production_orders_client_id_order_date", "production_orders", ["client_id", "order_date"])
    op.create_table(
        "inventory_movements", *_base("inventory_movements"),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("production_id", sa.Uuid(), nullable=True),
        sa.Column("movement_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("quantity", QTY, nullable=False),
        _zero("unit_cost", COST), _zero("total_cost", MONEY),
        sa.Column("notes", sa.String(300), nullable=True),
        _fk("fk_inventory_movements_item", "item_id", "inventory_items"),
        _fk("fk_inventory_movements_transaction", "transaction_id", "transactions"),
        _fk("fk_inventory_movements_production", "production_id", "production_orders"),
        sa.CheckConstraint("kind IN ('opening','purchase','sale','adjustment','waste','production_in','production_out')",
                           name=op.f("ck_inventory_movements_kind_valid")),
    )
    for name, column in (("item_id", "item_id"), ("date", "movement_date"), ("transaction_id", "transaction_id"), ("production_id", "production_id")):
        op.create_index(f"ix_inventory_movements_client_id_{name}", "inventory_movements", ["client_id", column])
    op.create_table(
        "settlements", *_base("settlements"),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("cash_movement_id", sa.Uuid(), nullable=True),
        sa.Column("settlement_date", sa.Date(), nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("notes", sa.String(300), nullable=True),
        _fk("fk_settlements_transaction", "transaction_id", "transactions"),
        _fk("fk_settlements_cash_movement", "cash_movement_id", "cash_movements"),
        sa.CheckConstraint("amount > 0", name=op.f("ck_settlements_amount_positive")),
    )
    op.create_index("ix_settlements_client_id_transaction_id", "settlements", ["client_id", "transaction_id"])


def downgrade() -> None:
    for table in ("settlements", "inventory_movements", "production_orders", "transaction_lines", "accounts"):
        op.drop_table(table)
    for table in ("equity_entries", "liabilities", "fixed_assets"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("account_code")
    with op.batch_alter_table("inventory_items") as batch:
        for column in ("min_stock", "unit", "category"):
            batch.drop_column(column)
        batch.alter_column("unit_cost", existing_type=COST, type_=MONEY, existing_nullable=False)
    with op.batch_alter_table("transactions") as batch:
        batch.drop_column("account_code")
        batch.drop_column("concept")
