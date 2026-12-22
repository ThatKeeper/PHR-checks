"""Foto y datos leídos de cada documento escaneado, para mostrarlos en el archivo documental (v1.8)

Solo añade una tabla.

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "document_scans",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=False),
        sa.Column("fields", JSON, nullable=True),
        sa.Column("items", JSON, nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("document_id", name="pk_document_scans"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name="fk_document_scans_client_id_clients"),
        sa.ForeignKeyConstraint(["client_id", "document_id"], ["documents.client_id", "documents.id"], name="fk_document_scans_document"),
    )


def downgrade() -> None:
    op.drop_table("document_scans")
