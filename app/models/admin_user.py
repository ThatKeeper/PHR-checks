import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import utcnow


ROLE_OWNER = "owner"      # quien instaló la app: aprueba cuentas y administra usuarios
ROLE_MEMBER = "member"    # persona de la oficina aprobada por el propietario: trabaja con los mismos clientes
STATUS_ACTIVE = "active"
STATUS_PENDING = "pending"    # se registró y espera aprobación: no puede iniciar sesión
STATUS_REJECTED = "rejected"


class AdminUser(Base):
    """Usuario de la oficina (la tabla conserva su nombre histórico). Todos los usuarios activos ven los mismos clientes."""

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

    @property
    def is_owner(self) -> bool:
        return self.role == ROLE_OWNER

    @property
    def may_approve(self) -> bool:
        """El propietario siempre puede aprobar; un miembro, solo si el propietario se lo permitió."""
        return self.is_owner or bool(self.can_approve)
