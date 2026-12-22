"""Archivo documental y escáner. Toda operación valida sesión, CSRF y el cliente activo; el archivo físico
solo se sirve a través de estas rutas (nunca desde un directorio público) y se verifica su pertenencia."""
import re
import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, ClientContext, actor_from, require_auth, require_client
from app.api.helpers import Page, check_period, get_or_404, jsonify, reject_nulls
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import NotFound, UnsupportedMedia, ValidationFailed
from app.core.permissions import EXPORT
from app.models import DocumentCategory
from app.repositories import DocumentRepository
from app.schemas.documents import CategoryIn, CategoryUpdate, DocumentUpdate, LinkTransaction, ScanData
from app.services import audit
from app.services.documents import pdf_tools, service
from app.services.documents.file_types import InvalidFile, clean_filename, slugify, split_ext, validate_content
from app.services.documents.storage import StorageError, get_storage
from app.services.scanner import export as exporter
from app.services.scanner.scan_to_pdf import build_pdf, thumbnail

router = APIRouter(prefix="/documents", tags=["documents"])
categories_router = APIRouter(prefix="/document-categories", tags=["documents"])
Kind = Literal["pdf", "image", "office"]
Status = Literal["pending", "classified", "needs_review"]
DataFormat = Literal["pdf", "docx", "xlsx", "csv", "json", "txt"]
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")      # PostgreSQL y Word no admiten caracteres de control


def _doc(db: Session, ctx: ClientContext, doc_id: uuid.UUID):
    return get_or_404(DocumentRepository(db, ctx.client_id), doc_id)


# ------------------------------------------------------------------ listado y alta
@router.get("")
def list_documents(
    q: str | None = None, category_id: uuid.UUID | None = None, kind: Kind | None = None, status: Status | None = None,
    unlinked: bool = False, date_from: date | None = None, date_to: date | None = None, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    check_period(date_from, date_to)
    return jsonify(service.list_documents(db, ctx.client_id, q=q, category_id=category_id, kind=kind, status=status,
                                          unlinked=unlinked, date_from=date_from, date_to=date_to, limit=page.limit, offset=page.offset))


@router.get("/storage")
def storage_status(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Dónde se guardarán los archivos subidos: la interfaz avisa ANTES de que alguien escanee si falta Drive."""
    from app.services.gdrive import connection

    connected = connection.drive_for(db) is not None
    required = get_settings().files_require_drive
    return {"drive_connected": connected, "drive_required": required, "can_upload": connected or not required}


@router.post("", status_code=201)
def upload_document(
    request: Request, file: UploadFile = File(...), category_id: uuid.UUID | None = Form(None),
    document_date: date | None = Form(None), notes: str | None = Form(None, max_length=2000),
    transaction_id: uuid.UUID | None = Form(None), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    data = service.read_limited(file.file, get_settings().max_upload_size)
    doc, warnings = service.create_document(
        db, get_storage(), actor_from(request, ctx.auth), ctx.client_id, filename=file.filename or "documento", data=data,
        category_id=category_id, document_date=document_date, notes=notes, transaction_id=transaction_id)
    return jsonify({"item": service.document_view(db, doc), "warnings": warnings})


def _scan_data(raw: str | None) -> dict:
    """Lo leído por el escáner (JSON en un campo del formulario). Sin datos, solo se guarda la foto."""
    if not raw:
        return {}
    try:
        data = ScanData.model_validate_json(raw)
    except ValidationError as exc:
        raise ValidationFailed("scan_data", "Los datos leídos no son válidos. Vuelve a leer el documento.") from exc

    def clean(value):
        return _CONTROL.sub("", value) if isinstance(value, str) else value

    return {"fields": {k: clean(v) or None for k, v in data.fields.model_dump().items()},
            "items": [{k: clean(v) for k, v in i.model_dump().items()} for i in data.items], "text": clean(data.text)}


@router.post("/scan", status_code=201)
def scan_to_pdf(
    request: Request, pages: list[UploadFile] = File(...), name: str | None = Form(None, max_length=200),
    category_id: uuid.UUID | None = Form(None), document_date: date | None = Form(None), notes: str | None = Form(None, max_length=2000),
    transaction_id: uuid.UUID | None = Form(None), scan_data: str | None = Form(None, max_length=900_000),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Une las páginas recibidas (en el orden enviado) en un PDF. Acepta imágenes y PDF (cada PDF aporta sus páginas).
    `scan_data` son los datos leídos: se guardan con la foto de la primera página para verlos en el archivo documental."""
    read = _scan_data(scan_data)
    settings = get_settings()
    images: list[bytes] = []
    for upload in pages:
        data = service.read_limited(upload.file, settings.max_upload_size)
        try:
            info = validate_content(clean_filename(upload.filename), data)
            if info.kind == "pdf":
                images.extend(pdf_tools.pdf_to_jpegs(data, settings.max_scan_pages))
            elif info.kind == "image":
                images.append(data)
            else:
                raise InvalidFile("Solo se pueden escanear imágenes y PDF.")
        except InvalidFile as exc:
            raise ValidationFailed("pages", f"«{clean_filename(upload.filename)}»: {exc}") from exc
        if len(images) > settings.max_scan_pages:
            raise ValidationFailed("pages", f"Máximo {settings.max_scan_pages} páginas por escaneo.")
    try:
        pdf = build_pdf(images)
        photo = thumbnail(images[0])
    except InvalidFile as exc:
        raise ValidationFailed("pages", str(exc)) from exc
    title = clean_filename(name, default=f"Escaneo {datetime.now():%Y-%m-%d %H%M}")
    stem, ext = split_ext(title)
    filename = title if ext == "pdf" else f"{title}.pdf"
    doc, warnings = service.create_document(
        db, get_storage(), actor_from(request, ctx.auth), ctx.client_id, filename=filename, data=pdf, category_id=category_id,
        document_date=document_date, notes=notes, transaction_id=transaction_id, origin="scan", extra_audit={"pages": len(images)},
        scan={"thumbnail": photo, **read})
    view = service.document_view(db, doc)
    view["pages"] = len(images)
    return jsonify({"item": view, "warnings": warnings})


# ------------------------------------------------------------------ detalle, metadatos, borrado
@router.get("/{doc_id}")
def get_document(doc_id: uuid.UUID, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return jsonify(service.document_view(db, _doc(db, ctx, doc_id)))


@router.patch("/{doc_id}")
def update_document(doc_id: uuid.UUID, payload: DocumentUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"category_id", "document_date", "notes"})
    doc = service.update_document(db, actor_from(request, ctx.auth), ctx.client_id, doc_id, changes)
    return jsonify(service.document_view(db, doc))


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    service.delete_document(db, get_storage(), actor_from(request, ctx.auth), ctx.client_id, doc_id)
    return Response(status_code=204)


@router.post("/{doc_id}/transactions", status_code=201)
def link_transaction(doc_id: uuid.UUID, payload: LinkTransaction, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    service.link_transaction(db, actor_from(request, ctx.auth), ctx.client_id, doc_id, payload.transaction_id)
    return jsonify(service.document_view(db, _doc(db, ctx, doc_id)))


@router.delete("/{doc_id}/transactions/{transaction_id}", status_code=204)
def unlink_transaction(doc_id: uuid.UUID, transaction_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    service.unlink_transaction(db, actor_from(request, ctx.auth), ctx.client_id, doc_id, transaction_id)
    return Response(status_code=204)


# ------------------------------------------------------------------ descarga y vista previa
def _file_bytes(doc) -> bytes:
    try:
        return get_storage().read(doc.storage_key)
    except StorageError as exc:
        raise NotFound("El archivo no está disponible.") from exc
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise NotFound("El archivo no está disponible en el almacenamiento.") from exc


def _disposition(kind: str, filename: str) -> str:
    # Mismo formato que FileResponse de Starlette: ASCII si se puede; si no, filename*=utf-8''…
    from urllib.parse import quote

    quoted = quote(filename)
    return f'{kind}; filename*=utf-8\'\'{quoted}' if quoted != filename else f'{kind}; filename="{filename}"'


@router.get("/{doc_id}/download")
def download_document(
    doc_id: uuid.UUID, request: Request, inline: bool = False,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Descarga (o apertura en el navegador con `inline=true`, solo PDF e imágenes)."""
    doc = _doc(db, ctx, doc_id)
    data = _file_bytes(doc)
    can_inline = inline and doc.extension in ("pdf", "jpg", "png", "webp")
    if not can_inline:
        ctx.auth.access.require(EXPORT)
    audit.record(db, action="download", entity_type="document", entity_id=str(doc.id), admin_user_id=ctx.auth.user.id,
                 client_id=ctx.client_id, after={"inline": bool(can_inline)}, ip_address=actor_from(request, ctx.auth).ip_address)
    db.commit()
    return Response(data, media_type=doc.mime_type,
                    headers={"Content-Disposition": _disposition("inline" if can_inline else "attachment", doc.original_filename)})


@router.get("/{doc_id}/preview")
def preview_document(
    doc_id: uuid.UUID, page: int = Query(1, ge=1), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Vista previa como imagen: PDF → PNG de la página pedida (cabecera X-Total-Pages); imagen → el propio archivo.
    Se renderiza en el servidor para que funcione igual en móvil y sin depender del visor PDF del navegador."""
    doc = _doc(db, ctx, doc_id)
    if doc.extension not in ("pdf", "jpg", "png", "webp"):
        raise UnsupportedMedia("Este tipo de archivo no tiene vista previa. Descárgalo para abrirlo.")
    data = _file_bytes(doc)
    if doc.extension != "pdf":
        return Response(data, media_type=doc.mime_type, headers={"X-Total-Pages": "1", "Content-Disposition": "inline"})
    try:
        png, total = pdf_tools.render_page_png(data, page - 1)
    except InvalidFile as exc:
        raise ValidationFailed("page", str(exc)) from exc
    return Response(png, media_type="image/png", headers={"X-Total-Pages": str(total), "Content-Disposition": "inline"})


@router.get("/{doc_id}/thumbnail")
def scan_thumbnail(doc_id: uuid.UUID, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Foto en miniatura de un documento escaneado. Sale de la base de datos: no hay que bajar el archivo de Drive."""
    return Response(service.get_scan(db, ctx.client_id, _doc(db, ctx, doc_id).id).thumbnail, media_type="image/jpeg")


@router.get("/{doc_id}/data")
def scan_data_document(
    doc_id: uuid.UUID, request: Request, format: DataFormat = "pdf", inline: bool = False,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Documento con los datos leídos por el escáner, en el formato elegido (`inline=true` lo abre en el navegador: solo PDF)."""
    doc = _doc(db, ctx, doc_id)
    if not (inline and format == "pdf"):
        ctx.auth.access.require(EXPORT)
    scan = service.get_scan(db, ctx.client_id, doc.id)
    if scan.fields is None:
        raise NotFound("Este documento se guardó sin leer sus datos.")
    name = f"Datos de {split_ext(doc.original_filename)[0]}"
    content, media, ext = exporter.export(format, name, scan.fields, scan.text or "", scan.items or [])
    audit.record(db, action="export", entity_type="document", entity_id=str(doc.id), admin_user_id=ctx.auth.user.id,
                 client_id=ctx.client_id, after={"scan_data": format}, ip_address=actor_from(request, ctx.auth).ip_address)
    db.commit()
    return Response(content, media_type=media,
                    headers={"Content-Disposition": _disposition("inline" if inline and format == "pdf" else "attachment", f"{name}.{ext}")})


# ------------------------------------------------------------------ categorías documentales
def _category_dict(c: DocumentCategory) -> dict:
    return {"id": c.id, "name": c.name, "slug": c.slug, "description": c.description, "is_active": c.is_active}


@categories_router.get("")
def list_categories(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return jsonify({"items": [_category_dict(c) for c in db.scalars(select(DocumentCategory).order_by(DocumentCategory.name))]})


@categories_router.post("", status_code=201)
def create_category(payload: CategoryIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    slug = slugify(payload.name)
    if not slug:
        raise ValidationFailed("name", "El nombre debe contener letras o números.")
    if db.scalar(select(DocumentCategory).where(DocumentCategory.slug == slug)):
        raise ValidationFailed("name", "Ya existe una categoría con ese nombre.")
    cat = DocumentCategory(name=payload.name, slug=slug, description=(payload.description or None))
    db.add(cat)
    db.flush()
    audit.record(db, action="create", entity_type="document_category", entity_id=str(cat.id), admin_user_id=auth.user.id,
                 after=_category_dict(cat), ip_address=actor_from(request, auth).ip_address)
    db.commit()
    return jsonify(_category_dict(cat))


@categories_router.patch("/{category_id}")
def update_category(category_id: uuid.UUID, payload: CategoryUpdate, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    cat = db.get(DocumentCategory, category_id)
    if cat is None:
        raise NotFound("La categoría no existe.")
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"description"})
    before = _category_dict(cat)
    if "name" in changes:  # el slug (y por tanto las reglas y rutas) no cambia al renombrar
        cat.name = changes["name"]
    if "description" in changes:
        cat.description = changes["description"] or None
    if "is_active" in changes:
        cat.is_active = changes["is_active"]
    audit.record(db, action="update", entity_type="document_category", entity_id=str(cat.id), admin_user_id=auth.user.id,
                 before=before, after=_category_dict(cat), ip_address=actor_from(request, auth).ip_address)
    db.commit()
    return jsonify(_category_dict(cat))
