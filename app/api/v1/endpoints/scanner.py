"""Escáner inteligente: el OCR corre en el navegador (las imágenes no salen hacia ningún servicio externo); aquí se
extraen los datos de la factura del texto reconocido, se lee el texto de los PDF y se generan los archivos."""
import base64
import datetime as dt
import re
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import jsonify
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.schemas.common import In
from app.services import audit
from app.services import taxpayers as taxpayer_svc
from app.services.documents.file_types import InvalidFile, clean_filename, validate_content
from app.services.documents.service import read_limited
from app.services.scanner import export as exporter
from app.services.scanner.extract import MAX_TEXT, extract

router = APIRouter(prefix="/scanner", tags=["scanner"])

MAX_PDF_TEXT_PAGES = 20
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(value: str) -> str:
    """Texto del OCR: sin caracteres de control (salvo saltos de línea y tabulaciones)."""
    return _CONTROL.sub("", value or "")


class ExtractIn(In):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


@router.post("/extract")
def extract_fields(payload: ExtractIn, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Datos de la factura (RNC, NCF, fecha, montos) a partir del texto reconocido. No guarda nada."""
    def lookup(rnc: str):
        row = taxpayer_svc.get(db, rnc)
        return row.name if row else None

    return jsonify(extract(_clean_text(payload.text), client_rnc=ctx.client.rnc, lookup=lookup))


@router.post("/pdf-text")
def pdf_text(file: UploadFile = File(...), ctx: ClientContext = Depends(require_client)):
    """Texto de cada página de un PDF. Si una página no tiene texto (es una foto), se devuelve como imagen JPEG para
    que el navegador le pase el OCR. No se guarda nada."""
    from app.services.documents import pdf_tools

    settings = get_settings()
    data = read_limited(file.file, settings.max_upload_size)
    try:
        info = validate_content(clean_filename(file.filename), data)
        if info.kind != "pdf":
            raise InvalidFile("Solo se aceptan archivos PDF.")
        fitz = pdf_tools._fitz()
        doc = pdf_tools._open(data=data)
    except InvalidFile as exc:
        raise ValidationFailed("file", str(exc)) from exc
    try:
        if doc.page_count > MAX_PDF_TEXT_PAGES:
            raise ValidationFailed("file", f"El PDF tiene {doc.page_count} páginas; el máximo es {MAX_PDF_TEXT_PAGES}.")
        pages = []
        for i in range(doc.page_count):
            page = doc.load_page(i)
            text = _clean_text(page.get_text("text"))[:MAX_TEXT]
            if len(text.strip()) >= 20:
                pages.append({"page": i + 1, "text": text})
            else:
                jpeg = page.get_pixmap(matrix=fitz.Matrix(200 / 72, 200 / 72), alpha=False).tobytes("jpeg", jpg_quality=85)
                pages.append({"page": i + 1, "image": base64.b64encode(jpeg).decode()})
    finally:
        doc.close()
    return {"pages": pages}


class ScannedFields(In):
    name: str | None = Field(None, max_length=200)
    rnc: str | None = Field(None, max_length=20)
    ncf: str | None = Field(None, max_length=30)
    date: dt.date | None = None
    subtotal: Decimal | None = Field(None, max_digits=14, decimal_places=2, ge=0)
    itbis: Decimal | None = Field(None, max_digits=14, decimal_places=2, ge=0)
    tip: Decimal | None = Field(None, max_digits=14, decimal_places=2, ge=0)
    total: Decimal | None = Field(None, max_digits=14, decimal_places=2, ge=0)

    @field_validator("rnc")
    @classmethod
    def _rnc(cls, v):
        if v is None or not v.strip():
            return None
        digits = re.sub(r"[\s-]", "", v)
        if not digits.isdigit() or len(digits) not in (9, 11):
            raise ValueError("Debe tener 9 dígitos (RNC) u 11 (cédula).")
        return digits

    @field_validator("ncf")
    @classmethod
    def _ncf(cls, v):
        if v is None or not v.strip():
            return None
        value = re.sub(r"[\s-]", "", v).upper()
        if not re.fullmatch(r"[A-Z0-9]{11,19}", value):
            raise ValueError("El NCF debe tener entre 11 y 19 letras o números.")
        return value


class ExportIn(In):
    format: Literal["pdf", "docx", "xlsx", "csv", "json", "txt"]
    filename: str = Field(min_length=1, max_length=120)
    fields: ScannedFields
    text: str = Field("", max_length=MAX_TEXT)


@router.post("/export")
def export_scan(payload: ExportIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Genera el archivo con los datos leídos, en el formato elegido. Se arma en memoria y no se guarda."""
    name = clean_filename(payload.filename, default="Documento escaneado")
    name = name.rsplit(".", 1)[0] if "." in name else name
    fields = {k: (format(v, "f") if isinstance(v, Decimal) else v.isoformat() if isinstance(v, dt.date) else v)
              for k, v in payload.fields.model_dump().items()}
    content, media, ext = exporter.export(payload.format, name, fields, _clean_text(payload.text))
    audit.record(db, action="export", entity_type="scan_export", entity_id=payload.format, admin_user_id=ctx.auth.user.id,
                 client_id=ctx.client_id, after={"format": payload.format, "bytes": len(content)},
                 ip_address=actor_from(request, ctx.auth).ip_address)
    db.commit()
    safe = re.sub(r'[^\w .()-]', "_", name)[:100] or "documento"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'})
