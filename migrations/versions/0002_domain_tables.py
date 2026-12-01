"""Fase 2: clientes, módulos contables, documentos y claves foráneas por cliente

Revision ID: 0002
Revises: 0001
"""
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
MONEY = sa.Numeric(14, 2)
ACTIVE = sa.text("archived_at IS NULL")


def _ts():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def _archived():
    return sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True)


def _client_id(table):
    """Columna client_id + FK nombrada igual que la convención de los modelos."""
    return [
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name=f"fk_{table}_client_id_clients"),
    ]


def _pk(table):
    return sa.PrimaryKeyConstraint("id", name=f"pk_{table}")


def _client_unique(table):
    return sa.UniqueConstraint("client_id", "id", name=f"uq_{table}_client_id_id")


def upgrade() -> None:
    # ------------------------------------------------------------ clients
    op.create_table(
        "clients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("legal_name", sa.String(200), nullable=False),
        sa.Column("rnc", sa.String(20), nullable=False),
        sa.Column("tax_regime", sa.String(50), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("address", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        _archived(),
        _pk("clients"),
    )
    op.create_index("ix_clients_rnc", "clients", ["rnc"])
    op.create_index("ix_clients_legal_name", "clients", ["legal_name"])
    op.create_index("ix_clients_is_active", "clients", ["is_active"])

    # ------------------------------------------------------------ transactions
    op.create_table(
        "transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("transactions"),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("ncf", sa.String(19), nullable=True),
        sa.Column("third_party_name", sa.String(200), nullable=False),
        sa.Column("third_party_rnc", sa.String(20), nullable=True),
        sa.Column("taxable_amount", MONEY, nullable=False),
        sa.Column("itbis_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("itbis_amount", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("exempt_amount", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("withheld_amount", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("total_amount", MONEY, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts(),
        _archived(),
        _pk("transactions"),
        _client_unique("transactions"),
        sa.CheckConstraint("type IN ('sale','purchase','expense')", name=op.f("ck_transactions_type_valid")),
        sa.CheckConstraint(
            "itbis_rate IS NULL OR (itbis_rate >= 0 AND itbis_rate <= 100)", name=op.f("ck_transactions_itbis_rate_range")
        ),
        sa.CheckConstraint("exempt_amount >= 0", name=op.f("ck_transactions_exempt_nonnegative")),
        sa.CheckConstraint("withheld_amount >= 0", name=op.f("ck_transactions_withheld_nonnegative")),
    )
    op.create_index("ix_transactions_client_id_type_date", "transactions", ["client_id", "type", "transaction_date"])
    op.create_index("ix_transactions_client_id_ncf", "transactions", ["client_id", "ncf"])

    # ------------------------------------------------------------ inventory_items
    op.create_table(
        "inventory_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("inventory_items"),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_cost", MONEY, nullable=False),
        sa.Column("sale_price", MONEY, nullable=False),
        *_ts(),
        _archived(),
        _pk("inventory_items"),
        _client_unique("inventory_items"),
        sa.CheckConstraint("quantity >= 0", name=op.f("ck_inventory_items_quantity_nonnegative")),
        sa.CheckConstraint("unit_cost >= 0", name=op.f("ck_inventory_items_unit_cost_nonnegative")),
        sa.CheckConstraint("sale_price >= 0", name=op.f("ck_inventory_items_sale_price_nonnegative")),
    )
    op.create_index("ix_inventory_items_client_id_code", "inventory_items", ["client_id", "code"])
    op.create_index(
        "uq_inventory_items_client_id_code_active", "inventory_items", ["client_id", "code"],
        unique=True, postgresql_where=ACTIVE, sqlite_where=ACTIVE,
    )

    # ------------------------------------------------------------ fixed_assets
    op.create_table(
        "fixed_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("fixed_assets"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("acquisition_date", sa.Date(), nullable=False),
        sa.Column("cost", MONEY, nullable=False),
        sa.Column("useful_life_years", sa.Numeric(8, 2), nullable=False),
        sa.Column("depreciation_method", sa.String(32), nullable=False, server_default="straight_line"),
        sa.Column("residual_value", MONEY, nullable=False, server_default=sa.text("0")),
        *_ts(),
        _archived(),
        _pk("fixed_assets"),
        _client_unique("fixed_assets"),
        sa.CheckConstraint("depreciation_method IN ('straight_line')", name=op.f("ck_fixed_assets_method_valid")),
        sa.CheckConstraint("cost >= 0", name=op.f("ck_fixed_assets_cost_nonnegative")),
        sa.CheckConstraint("useful_life_years > 0", name=op.f("ck_fixed_assets_useful_life_positive")),
        sa.CheckConstraint("residual_value >= 0 AND residual_value <= cost", name=op.f("ck_fixed_assets_residual_range")),
    )
    op.create_index("ix_fixed_assets_client_id_acquisition_date", "fixed_assets", ["client_id", "acquisition_date"])

    # ------------------------------------------------------------ liabilities / equity_entries
    for table in ("liabilities", "equity_entries"):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), nullable=False),
            *_client_id(table),
            sa.Column("concept", sa.String(200), nullable=False),
            sa.Column("amount", MONEY, nullable=False),
            sa.Column("effective_date", sa.Date(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            *_ts(),
            _archived(),
            _pk(table),
            _client_unique(table),
        )
        op.create_index(f"ix_{table}_client_id", table, ["client_id"])

    # ------------------------------------------------------------ document_categories
    categories = op.create_table(
        "document_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _pk("document_categories"),
        sa.UniqueConstraint("slug", name="uq_document_categories_slug"),
    )
    # Categorías iniciales definidas en el PRD §4.10 / BACKEND_SCHEMA §3.10.
    op.bulk_insert(
        categories,
        [
            {"id": uuid.uuid4(), "name": name, "slug": slug, "description": None, "is_active": True}
            for name, slug in (
                ("Facturas", "facturas"),
                ("Comprobantes", "comprobantes"),
                ("Contratos", "contratos"),
                ("Documentos legales", "documentos-legales"),
                ("Estados bancarios", "estados-bancarios"),
                ("Reportes", "reportes"),
                ("Cotizaciones", "cotizaciones"),
                ("Otros", "otros"),
            )
        ],
    )

    # ------------------------------------------------------------ documents
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("documents"),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("mime_type", sa.String(127), nullable=False),
        sa.Column("extension", sa.String(16), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("classification_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("classification_source", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _archived(),
        _pk("documents"),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
        _client_unique("documents"),
        sa.ForeignKeyConstraint(["category_id"], ["document_categories.id"], name="fk_documents_category_id_document_categories"),
        sa.CheckConstraint("size_bytes >= 0", name=op.f("ck_documents_size_nonnegative")),
        sa.CheckConstraint(
            "classification_status IN ('pending','classified','needs_review')", name=op.f("ck_documents_status_valid")
        ),
        sa.CheckConstraint(
            "classification_source IN ('manual','rule','ocr','model')", name=op.f("ck_documents_source_valid")
        ),
    )
    op.create_index("ix_documents_client_id_uploaded_at", "documents", ["client_id", "uploaded_at"])
    op.create_index("ix_documents_client_id_category_id", "documents", ["client_id", "category_id"])

    # ------------------------------------------------------------ document_transactions
    op.create_table(
        "document_transactions",
        *_client_id("document_transactions"),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("document_id", "transaction_id", name="pk_document_transactions"),
        sa.ForeignKeyConstraint(
            ["client_id", "document_id"], ["documents.client_id", "documents.id"], name="fk_document_transactions_document"
        ),
        sa.ForeignKeyConstraint(
            ["client_id", "transaction_id"], ["transactions.client_id", "transactions.id"],
            name="fk_document_transactions_transaction",
        ),
    )
    op.create_index(
        "ix_document_transactions_client_id_transaction_id", "document_transactions", ["client_id", "transaction_id"]
    )

    # ------------------------------------------------------------ cash_movements
    op.create_table(
        "cash_movements",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("cash_movements"),
        sa.Column("movement_date", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        *_ts(),
        _archived(),
        _pk("cash_movements"),
        _client_unique("cash_movements"),
        sa.ForeignKeyConstraint(
            ["client_id", "document_id"], ["documents.client_id", "documents.id"], name="fk_cash_movements_document"
        ),
        sa.CheckConstraint("direction IN ('inflow','outflow')", name=op.f("ck_cash_movements_direction_valid")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_cash_movements_amount_positive")),
    )
    op.create_index("ix_cash_movements_client_id_movement_date", "cash_movements", ["client_id", "movement_date"])

    # ------------------------------------------------------------ quotations (estructura provisional)
    op.create_table(
        "quotations",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("quotations"),
        sa.Column("quotation_number", sa.String(50), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("subtotal", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("tax_amount", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("total", MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts(),
        _archived(),
        _pk("quotations"),
        _client_unique("quotations"),
    )
    op.create_index(
        "uq_quotations_client_id_quotation_number_active", "quotations", ["client_id", "quotation_number"],
        unique=True, postgresql_where=ACTIVE, sqlite_where=ACTIVE,
    )

    op.create_table(
        "quotation_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_client_id("quotation_items"),
        sa.Column("quotation_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price", MONEY, nullable=False),
        sa.Column("line_total", MONEY, nullable=False),
        _pk("quotation_items"),
        sa.ForeignKeyConstraint(
            ["client_id", "quotation_id"], ["quotations.client_id", "quotations.id"],
            name="fk_quotation_items_quotation", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_quotation_items_client_id_quotation_id", "quotation_items", ["client_id", "quotation_id"])

    # ------------------------------------------------------------ app_settings
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", JSONType, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _pk("app_settings"),
        sa.UniqueConstraint("key", name="uq_app_settings_key"),
    )

    # ------------------------------------------------------------ audit_logs.client_id → clients
    with op.batch_alter_table("audit_logs") as batch:
        batch.create_foreign_key("fk_audit_logs_client_id_clients", "clients", ["client_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_constraint("fk_audit_logs_client_id_clients", type_="foreignkey")
    for table in (
        "app_settings", "quotation_items", "quotations", "cash_movements", "document_transactions", "documents",
        "document_categories", "equity_entries", "liabilities", "fixed_assets", "inventory_items", "transactions",
        "clients",
    ):
        op.drop_table(table)
