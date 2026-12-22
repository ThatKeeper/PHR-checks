import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, LargeBinary, PrimaryKeyConstraint,
    String, Text, UniqueConstraint, Uuid, Boolean, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, JSONType, utcnow


class DocumentCategory(Base):
    """Categorías documentales (configuración global de la aplicación)."""

    __tablename__ = "document_categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Document(ClientScopedMixin, ArchivableMixin, Base):
    """Metadatos del documento. El binario vive en el almacenamiento privado (`storage_key`)."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_documents_client_id_id"),
        CheckConstraint("size_bytes >= 0", name="size_nonnegative"),
        CheckConstraint("classification_status IN ('pending','classified','needs_review')", name="status_valid"),
        CheckConstraint("classification_source IN ('manual','rule','ocr','model')", name="source_valid"),
        Index("ix_documents_client_id_uploaded_at", "client_id", "uploaded_at"),
        Index("ix_documents_client_id_category_id", "client_id", "category_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("document_categories.id"), nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(127), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    classification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    classification_source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default="manual"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class DocumentScan(ClientScopedMixin, Base):
    """Lo que el escáner sabe de un documento: la foto en miniatura (para el listado) y los datos leídos, tal como
    quedaron al guardar. `fields` es None si se guardó sin leer los datos. Va aparte de `documents` para que los
    listados y la auditoría no carguen la foto ni el texto."""

    __tablename__ = "document_scans"
    __table_args__ = (
        PrimaryKeyConstraint("document_id", name="pk_document_scans"),
        ForeignKeyConstraint(
            ["client_id", "document_id"], ["documents.client_id", "documents.id"], name="fk_document_scans_document",
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    fields: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    items: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)


class DocumentTransaction(ClientScopedMixin, Base):
    """Vínculo documento ↔ transacción. Las claves foráneas compuestas incluyen `client_id`,
    de modo que la base de datos rechaza vincular registros de clientes distintos."""

    __tablename__ = "document_transactions"
    __table_args__ = (
        PrimaryKeyConstraint("document_id", "transaction_id", name="pk_document_transactions"),
        ForeignKeyConstraint(
            ["client_id", "document_id"], ["documents.client_id", "documents.id"],
            name="fk_document_transactions_document",
        ),
        ForeignKeyConstraint(
            ["client_id", "transaction_id"], ["transactions.client_id", "transactions.id"],
            name="fk_document_transactions_transaction",
        ),
        Index("ix_document_transactions_client_id_transaction_id", "client_id", "transaction_id"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
