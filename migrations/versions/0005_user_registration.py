"""Registro de usuarios con aprobación: rol, estado y enlace de aprobación

Los usuarios que ya existían pasan a ser propietarios (era la cuenta única del administrador).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("admin_users") as batch:
        batch.add_column(sa.Column("full_name", sa.String(150), nullable=True))
        batch.add_column(sa.Column("role", sa.String(20), nullable=False, server_default="member"))
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="active"))
        batch.add_column(sa.Column("approval_token_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("approval_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("decided_by_id", sa.Uuid(), nullable=True))
    op.create_index("ix_admin_users_approval_token_hash", "admin_users", ["approval_token_hash"])
    op.execute("UPDATE admin_users SET role = 'owner'")


def downgrade() -> None:
    op.drop_index("ix_admin_users_approval_token_hash", table_name="admin_users")
    with op.batch_alter_table("admin_users") as batch:
        for col in ("decided_by_id", "decided_at", "approval_expires_at", "approval_token_hash", "status", "role", "full_name"):
            batch.drop_column(col)
