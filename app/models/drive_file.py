"""Documentos guardados en Google Drive: la `storage_key` privada de siempre → el identificador del archivo en Drive.

Los documentos anteriores a conectar Drive siguen en su almacenamiento original (disco o base de datos) hasta que se
muevan desde Configuración; la tabla dice dónde está cada uno."""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import utcnow


class DriveFile(Base):
    __tablename__ = "drive_files"

    storage_key: Mapped[str] = mapped_column(String(300), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(200), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
