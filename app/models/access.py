"""Roles, acceso por cliente y foto de perfil (v1.9)."""
import uuid

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import JSONType, TimestampMixin

LEVEL_NONE = "none"     # no ve el cliente: para esa persona no existe
LEVEL_READ = "read"     # lo ve, sin cambiar nada
LEVEL_WRITE = "write"   # registra y edita
LEVELS = (LEVEL_NONE, LEVEL_READ, LEVEL_WRITE)
_LEVEL_CHECK = "level IN ('none','read','write')"


class AccessRole(TimestampMixin, Base):
    """Rol personalizado, o los cambios hechos a uno predeterminado (`system_key`). Un rol predeterminado sin fila
    usa los valores de `core/permissions.PRESETS`."""

    __tablename__ = "access_roles"
    __table_args__ = (
        UniqueConstraint("name", name="uq_access_roles_name"),
        UniqueConstraint("system_key", name="uq_access_roles_system_key"),
        CheckConstraint("client_access IN ('none','read','write')", name="client_access_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    system_key: Mapped[str | None] = mapped_column(String(20), nullable=True)
    permissions: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    client_access: Mapped[str] = mapped_column(String(10), nullable=False, default=LEVEL_NONE, server_default=LEVEL_NONE)   # clientes sin regla propia


class RoleClientAccess(Base):
    """Excepción de un rol para un cliente concreto."""

    __tablename__ = "role_client_access"
    __table_args__ = (CheckConstraint(_LEVEL_CHECK, name="level_valid"),)

    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("access_roles.id", ondelete="CASCADE"), primary_key=True)
    client_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False)


class UserClientAccess(Base):
    """Excepción de una persona para un cliente concreto: manda sobre lo que diga su rol."""

    __tablename__ = "user_client_access"
    __table_args__ = (CheckConstraint(_LEVEL_CHECK, name="level_valid"),)

    admin_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True)
    client_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False)


class UserAvatar(TimestampMixin, Base):
    """Foto de perfil (JPEG cuadrado pequeño). En su propia tabla para no cargarla al leer un usuario."""

    __tablename__ = "user_avatars"

    admin_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True)
    image: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
