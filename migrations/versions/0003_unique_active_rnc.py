"""Fase 3: un solo cliente activo por RNC y orden de líneas en cotizaciones

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ACTIVE = sa.text("archived_at IS NULL")


def upgrade() -> None:
    op.add_column("quotation_items", sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")))
    # Si ya existieran RNC repetidos entre clientes activos, esta migración falla a propósito:
    # hay que resolverlos manualmente (archivar o corregir) en lugar de elegir uno por el usuario.
    op.create_index("uq_clients_rnc_active", "clients", ["rnc"], unique=True, postgresql_where=ACTIVE, sqlite_where=ACTIVE)


def downgrade() -> None:
    with op.batch_alter_table("quotation_items") as batch:
        batch.drop_column("position")
    op.drop_index("uq_clients_rnc_active", table_name="clients")
