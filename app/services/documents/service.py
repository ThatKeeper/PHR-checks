"""Operaciones de documentos con base de datos: subida, listado, metadatos, vínculos y borrado."""
import hashlib
import logging
import uuid
from datetime import date, datetime, time, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, PayloadTooLarge, ValidationFailed
from app.models import AppSetting, Document, DocumentCategory, DocumentScan, DocumentTransaction, Transaction
from app.repositories import DocumentRepository
from app.services import audit
from app.services.documents import classification, pdf_tools
from app.services.documents.file_types import IMAGE_EXTENSIONS, InvalidFile, clean_filename, kind_of, split_ext, validate_content
from app.services.documents.storage import DocumentStorage
from app.services.records import Actor, RecordService

logger = logging.getLogger("phr.documents")
RULES_KEY = "document_rules"


# ------------------------------------------------------------------ categorías y reglas
def get_rules(db: Session) -> list[dict]:
    row = db.scalar(select(AppSetting).where(AppSetting.key == RULES_KEY))
    return row.value if row else classification.DEFAULT_RULES


def save_rules(db: Session, actor: Actor, rules: list[dict]) -> list[dict]:
    try:
        clean = classification.validate_rules(rules)
    except ValueError as exc:
        raise ValidationFailed("rules", str(exc)) from exc
    known = set(db.scalars(select(DocumentCategory.slug)))
    unknown = sorted({r["category"] for r in clean} - known)
    if unknown:
        raise ValidationFailed("rules", f"Categoría desconocida: {', '.join(unknown)}. Usa el identificador de una categoría existente.")
    before = get_rules(db)
    row = db.scalar(select(AppSetting).where(AppSetting.key == RULES_KEY))
    try:
        if row:
            row.value = clean
        else:
            db.add(AppSetting(key=RULES_KEY, value=clean))
        audit.record(db, action="update", entity_type="app_setting", entity_id=RULES_KEY, admin_user_id=actor.admin_user_id,
                     before={"rules": before}, after={"rules": clean}, ip_address=actor.ip_address)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return clean


def _category(db: Session, category_id: uuid.UUID) -> DocumentCategory:
    cat = db.get(DocumentCategory, category_id)
    if cat is None or not cat.is_active:
        raise ValidationFailed("category_id", "La categoría no existe o está desactivada.")
    return cat


def _category_by_slug(db: Session, slug: str | None) -> DocumentCategory | None:
    if not slug:
        return None
    cat = db.scalar(select(DocumentCategory).where(DocumentCategory.slug == slug, DocumentCategory.is_active.is_(True)))
    return cat


# ------------------------------------------------------------------ vistas
def kind_label(doc: Document) -> str:
    return kind_of(doc.extension)


def drive_links(db: Session, keys: list[str]) -> dict[str, str]:
    """Enlace «Abrir en Google Drive» de los documentos que están allí (la carpeta es de la cuenta conectada)."""
    from app.models.drive_file import DriveFile
    from app.services.gdrive.connection import file_url

    if not keys:
        return {}
    rows = db.execute(select(DriveFile.storage_key, DriveFile.file_id).where(DriveFile.storage_key.in_(keys))).all()
    return {k: file_url(f) for k, f in rows}


def scan_views(db: Session, client_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Datos leídos de los documentos escaneados (sin la foto ni el texto, que pesan y se piden aparte)."""
    if not ids:
        return {}
    rows = db.execute(select(DocumentScan.document_id, DocumentScan.fields, DocumentScan.items).where(
        DocumentScan.client_id == client_id, DocumentScan.document_id.in_(ids))).all()
    return {r.document_id: {"fields": r.fields, "items": r.items or []} for r in rows}


def get_scan(db: Session, client_id: uuid.UUID, doc_id: uuid.UUID) -> DocumentScan:
    scan = db.scalar(select(DocumentScan).where(DocumentScan.document_id == doc_id, DocumentScan.client_id == client_id))
    if scan is None:
        raise NotFound("Este documento no se guardó desde el escáner.")
    return scan


def document_view(db: Session, doc: Document, *, with_links: bool = True) -> dict:
    category = db.get(DocumentCategory, doc.category_id) if doc.category_id else None
    view = {
        "id": doc.id, "original_filename": doc.original_filename, "mime_type": doc.mime_type, "extension": doc.extension,
        "kind": kind_label(doc), "previewable": kind_label(doc) in ("pdf", "image"), "size_bytes": doc.size_bytes,
        "sha256": doc.sha256, "document_date": doc.document_date, "notes": doc.notes, "uploaded_at": doc.uploaded_at,
        "category_id": doc.category_id, "category_name": category.name if category else None,
        "classification_status": doc.classification_status, "classification_source": doc.classification_source,
    }  # storage_key NO se expone nunca
    view["drive_url"] = drive_links(db, [doc.storage_key]).get(doc.storage_key)
    if with_links:
        view["scan"] = scan_views(db, doc.client_id, [doc.id]).get(doc.id)
        rows = db.execute(
            select(Transaction).join(DocumentTransaction, (DocumentTransaction.transaction_id == Transaction.id)
                                     & (DocumentTransaction.client_id == Transaction.client_id))
            .where(DocumentTransaction.document_id == doc.id, DocumentTransaction.client_id == doc.client_id)
            .order_by(Transaction.transaction_date.desc())
        ).scalars().all()
        view["transactions"] = [{"id": t.id, "type": t.type, "ncf": t.ncf, "third_party_name": t.third_party_name,
                                 "transaction_date": t.transaction_date, "total_amount": t.total_amount} for t in rows]
    return view


def list_documents(
    db: Session, client_id: uuid.UUID, *, q, category_id, kind, status, unlinked, date_from, date_to, limit, offset,
) -> dict:
    repo = DocumentRepository(db, client_id)
    filters = []
    if q and q.strip():
        filters.append(Document.original_filename.ilike(f"%{q.strip()}%"))
    if category_id:
        filters.append(Document.category_id == category_id)
    if kind == "pdf":
        filters.append(Document.extension == "pdf")
    elif kind == "image":
        filters.append(Document.extension.in_(IMAGE_EXTENSIONS))
    elif kind == "office":
        filters.append(Document.extension.in_(("docx", "xlsx")))
    if status:
        filters.append(Document.classification_status == status)
    if unlinked:
        filters.append(~select(DocumentTransaction.document_id).where(DocumentTransaction.document_id == Document.id).exists())
    if date_from:
        filters.append(Document.uploaded_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        filters.append(Document.uploaded_at <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))
    stmt = repo.query().where(*filters)
    items, total = repo.paginate(stmt, order_by=[Document.uploaded_at.desc()], limit=limit, offset=offset)
    matching = stmt.order_by(None).subquery()
    size = db.scalar(select(func.coalesce(func.sum(matching.c.size_bytes), 0))) or 0
    scans = scan_views(db, client_id, [d.id for d in items])
    return {"items": [{**document_view(db, d, with_links=False), "scan": scans.get(d.id)} for d in items], "total": total,
            "totals": {"count": total, "size_bytes": int(size)},
            "categories": [{"id": c.id, "name": c.name} for c in db.scalars(
                select(DocumentCategory).where(DocumentCategory.is_active.is_(True)).order_by(DocumentCategory.name))]}


# ------------------------------------------------------------------ crear
def read_limited(fileobj, limit: int) -> bytes:
    data = fileobj.read(limit + 1)
    if len(data) > limit:
        mb = limit // (1024 * 1024)
        raise PayloadTooLarge(f"El archivo supera el límite de {mb} MB.")
    return data


def _check_transaction(db: Session, client_id: uuid.UUID, transaction_id: uuid.UUID) -> Transaction:
    tx = db.scalar(select(Transaction).where(Transaction.id == transaction_id, Transaction.client_id == client_id))
    if tx is None:
        raise ValidationFailed("transaction_id", "La transacción no existe en este cliente.")
    return tx


def create_document(
    db: Session, storage: DocumentStorage, actor: Actor, client_id: uuid.UUID, *, filename: str, data: bytes,
    category_id: uuid.UUID | None = None, document_date: date | None = None, notes: str | None = None,
    transaction_id: uuid.UUID | None = None, origin: str = "upload", extra_audit: dict | None = None,
    scan: dict | None = None,
) -> tuple[Document, list[dict]]:
    filename = clean_filename(filename)
    if len(data) > get_settings().max_upload_size:
        raise PayloadTooLarge(f"El archivo supera el límite de {get_settings().max_upload_size // (1024 * 1024)} MB.")
    try:
        info = validate_content(filename, data)
        if info.kind == "pdf":
            pdf_tools.page_count(data)
    except InvalidFile as exc:
        raise ValidationFailed("file", str(exc)) from exc

    category = _category(db, category_id) if category_id else None
    status, source = ("classified", "manual") if category else ("pending", "manual")
    if category is None:  # sugerencia por reglas: queda "por revisar", nunca "clasificado"
        suggested = _category_by_slug(db, classification.suggest_category(filename, info.extension, get_rules(db)))
        if suggested:
            category, status, source = suggested, "needs_review", "rule"
    if transaction_id:
        _check_transaction(db, client_id, transaction_id)

    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.scalar(DocumentRepository(db, client_id).query().where(Document.sha256 == digest).limit(1))
    doc_id = uuid.uuid4()
    key = storage.make_key(client_id=client_id, doc_id=doc_id, extension=info.extension, category_slug=category.slug if category else None)
    storage.save(key, data, filename=filename, mime=info.mime)
    try:
        doc = Document(
            id=doc_id, client_id=client_id, category_id=category.id if category else None, original_filename=filename,
            storage_key=key, mime_type=info.mime, extension=info.extension, size_bytes=len(data), sha256=digest,
            document_date=document_date, notes=(notes or "").strip() or None,
            classification_status=status, classification_source=source,
        )
        db.add(doc)
        db.flush()
        if scan:      # foto y datos leídos por el escáner
            db.add(DocumentScan(client_id=client_id, document_id=doc_id, **scan))
        if transaction_id:
            db.add(DocumentTransaction(client_id=client_id, document_id=doc_id, transaction_id=transaction_id))
        audit.record(db, action="create", entity_type="document", entity_id=str(doc_id), admin_user_id=actor.admin_user_id,
                     client_id=client_id, after={**audit.snapshot(doc), "origin": origin, **(extra_audit or {})}, ip_address=actor.ip_address)
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)  # no dejar archivos huérfanos si falla la base de datos
        raise
    warnings = []
    if duplicate:
        warnings.append({"code": "duplicate_file", "existing_id": duplicate.id,
                         "message": f"Ya existe un documento idéntico en este cliente: «{duplicate.original_filename}»."})
    return doc, warnings


# ------------------------------------------------------------------ editar, vincular, borrar
def update_document(db: Session, actor: Actor, client_id: uuid.UUID, doc_id: uuid.UUID, changes: dict) -> Document:
    repo = DocumentRepository(db, client_id)
    doc = repo.get(doc_id)
    if doc is None:
        raise NotFound("El documento no existe.")
    out = dict(changes)
    if "original_filename" in out:
        new = clean_filename(out["original_filename"])
        stem, ext = split_ext(new)
        out["original_filename"] = new if ext == doc.extension else f"{new}.{doc.extension}"  # la extensión no cambia
    if "category_id" in out:
        if out["category_id"] is None:
            out.update(classification_status="pending", classification_source="manual")
        else:
            _category(db, out["category_id"])
            out.update(classification_status="classified", classification_source="manual")  # confirmación humana
    if "notes" in out:
        out["notes"] = (out["notes"] or "").strip() or None
    return RecordService(db, repo, entity_type="document", actor=actor).update(doc_id, out)


def link_transaction(db: Session, actor: Actor, client_id: uuid.UUID, doc_id: uuid.UUID, transaction_id: uuid.UUID) -> None:
    doc = DocumentRepository(db, client_id).get(doc_id)
    if doc is None:
        raise NotFound("El documento no existe.")
    _check_transaction(db, client_id, transaction_id)
    exists = db.scalar(select(DocumentTransaction).where(
        DocumentTransaction.document_id == doc_id, DocumentTransaction.transaction_id == transaction_id))
    if exists:
        raise Conflict("El documento ya está vinculado a esa transacción.")
    try:
        db.add(DocumentTransaction(client_id=client_id, document_id=doc_id, transaction_id=transaction_id))
        audit.record(db, action="update", entity_type="document", entity_id=str(doc_id), admin_user_id=actor.admin_user_id,
                     client_id=client_id, after={"linked_transaction": str(transaction_id)}, ip_address=actor.ip_address)
        db.commit()
    except Exception:
        db.rollback()
        raise


def unlink_transaction(db: Session, actor: Actor, client_id: uuid.UUID, doc_id: uuid.UUID, transaction_id: uuid.UUID) -> None:
    result = db.execute(delete(DocumentTransaction).where(
        DocumentTransaction.client_id == client_id, DocumentTransaction.document_id == doc_id,
        DocumentTransaction.transaction_id == transaction_id))
    if not result.rowcount:
        db.rollback()
        raise NotFound("El vínculo no existe.")
    audit.record(db, action="update", entity_type="document", entity_id=str(doc_id), admin_user_id=actor.admin_user_id,
                 client_id=client_id, after={"unlinked_transaction": str(transaction_id)}, ip_address=actor.ip_address)
    db.commit()


def delete_document(db: Session, storage: DocumentStorage, actor: Actor, client_id: uuid.UUID, doc_id: uuid.UUID) -> None:
    """Borra el registro y sus vínculos, y DESPUÉS el archivo (si la base falla, el archivo se conserva)."""
    repo = DocumentRepository(db, client_id)
    doc = repo.get(doc_id, include_archived=True)
    if doc is None:
        raise NotFound("El documento no existe.")
    key = doc.storage_key

    def remove_children(d: Document) -> None:
        for model in (DocumentTransaction, DocumentScan):
            db.execute(delete(model).where(model.client_id == client_id, model.document_id == d.id))

    RecordService(db, repo, entity_type="document", actor=actor).delete(doc_id, hook=remove_children)
    storage.delete(key)
