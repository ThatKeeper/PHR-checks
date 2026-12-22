import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import utcnow


ROLE_OWNER = "owner"        # desarrollador: lo puede todo y nadie lo limita (Google Drive, roles, copias)
ROLE_ADMIN = "admin"        # co-propietario
ROLE_MEMBER = "member"      # usuario normal
ROLE_READONLY = "readonly"  # solo lectura
ROLE_CUSTOM = "custom"      # rol personalizado: el que indique `custom_role_id`
PRESET_ROLES = (ROLE_ADMIN, ROLE_MEMBER, ROLE_READONLY)   # lo que puede cada uno está en core/permissions.py
STATUS_ACTIVE = "active"
STATUS_PENDING = "pending"    # se registró y espera aprobación: no puede iniciar sesión
STATUS_REJECTED = "rejected"


class AdminUser(Base):
    """Usuario de la oficina (la tabla conserva su nombre histórico). Lo que ve y puede hacer sale de `core/permissions.access_of`."""

    __tablename__ = "admin_users"
    __table_args__ = (Index("ix_admin_users_approval_token_hash", "approval_token_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=ROLE_MEMBER, server_default=ROLE_MEMBER)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_ACTIVE, server_default=STATUS_ACTIVE)
    # Enlace de aprobación enviado por correo: solo se guarda el hash; caduca y se borra al decidir.
    approval_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approval_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    # Permiso delegable (v1.6): el propietario elige qué miembros pueden aprobar o rechazar solicitudes de acceso.
    can_approve: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    # Solo con role = "custom" (v1.9). Un rol en uso no se puede borrar.
    custom_role_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)

    @property
    def is_owner(self) -> bool:
        return self.role == ROLE_OWNER
