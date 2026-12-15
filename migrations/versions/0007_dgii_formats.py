"""Formatos DGII 606/607/608 completos, directorio de contribuyentes y permiso para aprobar usuarios (v1.6)

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

CODES = ("purchase_class", "income_type", "payment_method", "isr_withholding_type")
AMOUNTS = (
    "services_amount", "itbis_withheld", "itbis_proportional", "itbis_to_cost", "itbis_perceived", "isr_withheld",
    "isr_perceived", "selective_tax", "other_taxes", "legal_tip", "paid_cash", "paid_bank", "paid_card", "paid_credit",
    "paid_gift", "paid_barter", "paid_other",
)


def upgrade() -> None:
    with op.batch_alter_table("transactions") as batch:
        for name in CODES:
            batch.add_column(sa.Column(name, sa.String(2), nullable=True))
        batch.add_column(sa.Column("modified_ncf", sa.String(19), nullable=True))
        batch.add_column(sa.Column("payment_date", sa.Date(), nullable=True))
        for name in AMOUNTS:
            batch.add_column(sa.Column(name, sa.Numeric(14, 2), nullable=False, server_default=sa.text("0")))

    op.create_table(
        "voided_ncfs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("ncf", sa.String(19), nullable=False),
        sa.Column("voucher_date", sa.Date(), nullable=False),
        sa.Column("void_type", sa.String(2), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name="fk_voided_ncfs_client_id_clients"),
        sa.PrimaryKeyConstraint("id", name="pk_voided_ncfs"),
        sa.UniqueConstraint("client_id", "id", name="uq_voided_ncfs_client_id_id"),
        sa.UniqueConstraint("client_id", "ncf", name="uq_voided_ncfs_client_id_ncf"),
    )
    op.create_index("ix_voided_ncfs_client_id_date", "voided_ncfs", ["client_id", "voucher_date"])

    op.create_table(
        "taxpayers",
        sa.Column("rnc", sa.String(11), nullable=False),
        sa.Column("name", sa.String(250), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("rnc", name="pk_taxpayers"),
    )
    op.create_index("ix_taxpayers_name", "taxpayers", ["name"])

    with op.batch_alter_table("admin_users") as batch:
        batch.add_column(sa.Column("can_approve", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("admin_users") as batch:
        batch.drop_column("can_approve")
    op.drop_index("ix_taxpayers_name", table_name="taxpayers")
    op.drop_table("taxpayers")
    op.drop_index("ix_voided_ncfs_client_id_date", table_name="voided_ncfs")
    op.drop_table("voided_ncfs")
    with op.batch_alter_table("transactions") as batch:
        for name in (*AMOUNTS, "payment_date", "modified_ncf", *CODES):
            batch.drop_column(name)
