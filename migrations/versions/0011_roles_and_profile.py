"""Roles personalizados, acceso por cliente y foto de perfil (v1.9)

Solo añade tablas y una columna opcional: sin tocar nada, cada cuenta conserva el rol y el acceso que tenía.

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _timestamps() -> list[sa.Column]:
    return [sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()) for name in ("created_at", "updated_at")]


def upgrade() -> None:
    op.create_table(
        "access_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("system_key", sa.String(20), nullable=True),
        sa.Column("permissions", JSON, nullable=False),
        sa.Column("client_access", sa.String(10), nullable=False, server_default="none"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_access_roles"),
        sa.UniqueConstraint("name", name="uq_access_roles_name"),
        sa.UniqueConstraint("system_key", name="uq_access_roles_system_key"),
        sa.CheckConstraint("client_access IN ('none','read','write')", name="ck_access_roles_client_access_valid"),
    )
    for table, owner, target in (("role_client_access", "role_id", "access_roles"), ("user_client_access", "admin_user_id", "admin_users")):
        op.create_table(
            table,
            sa.Column(owner, sa.Uuid(), nullable=False),
            sa.Column("client_id", sa.Uuid(), nullable=False),
            sa.Column("level", sa.String(10), nullable=False),
            sa.PrimaryKeyConstraint(owner, "client_id", name=f"pk_{table}"),
            sa.ForeignKeyConstraint([owner], [f"{target}.id"], name=f"fk_{table}_{owner}_{target}", ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name=f"fk_{table}_client_id_clients", ondelete="CASCADE"),
            sa.CheckConstraint("level IN ('none','read','write')", name=f"ck_{table}_level_valid"),
        )
    op.create_table(
        "user_avatars",
        sa.Column("admin_user_id", sa.Uuid(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("admin_user_id", name="pk_user_avatars"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["admin_users.id"], name="fk_user_avatars_admin_user_id_admin_users", ondelete="CASCADE"),
    )
    op.add_column("admin_users", sa.Column("custom_role_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.execute("UPDATE admin_users SET role = 'readonly' WHERE role = 'custom'")   # la versión anterior no conoce «custom»
    op.drop_column("admin_users", "custom_role_id")
    for table in ("user_avatars", "user_client_access", "role_client_access", "access_roles"):
        op.drop_table(table)
