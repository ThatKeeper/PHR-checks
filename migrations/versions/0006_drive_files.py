"""Documentos en Google Drive: storage_key → identificador del archivo en Drive

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drive_files",
        sa.Column("storage_key", sa.String(300), nullable=False),
        sa.Column("file_id", sa.String(200), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("storage_key", name="pk_drive_files"),
    )


def downgrade() -> None:
    op.drop_table("drive_files")
