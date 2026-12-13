"""Contenido de los documentos cuando no hay disco permanente (STORAGE_BACKEND=database, p. ej. en Vercel).

La clave es la misma `storage_key` privada que en disco: nunca se expone al navegador."""
from datetime import datetime

from sqlalchemy import DateTime, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import utcnow


class DocumentFile(Base):
    __tablename__ = "document_files"

    storage_key: Mapped[str] = mapped_column(String(300), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
