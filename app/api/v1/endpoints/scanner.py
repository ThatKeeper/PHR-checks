"""Escáner inteligente: el OCR corre en el navegador (las imágenes no salen hacia ningún servicio externo); aquí se
extraen los datos de la factura del texto reconocido, se lee el texto de los PDF y se generan los archivos."""
import base64
import datetime as dt
import re
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pydantic import Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import jsonify
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.schemas.common import In
from app.services import audit, stock
from app.services import taxpayers as taxpayer_svc
from app.services.documents.file_types import InvalidFile, clean_filename, validate_content
from app.services.documents.service import read_limited
from app.services.ledger import accounts
from app.services.ledger.suggest import classify
from app.services.scanner import export as exporter
from app.services.scanner.extract import MAX_TEXT, extract
from app.services.scanner.layout import rows_from_words

router = APIRouter(prefix="/scanner", tags=["scanner"])

MAX_PDF_TEXT_PAGES = 20
MAX_QR_PAGES = 3                 # páginas con texto de las que también se manda la imagen para buscar el QR del e-CF
MAX_IMAGES_BYTES = 3_000_000     # la respuesta completa debe caber en el límite de Vercel (4.5 MB)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(value: str) -> str:
    """Texto del OCR: sin caracteres de control (salvo saltos de línea y tabulaciones)."""
    return _CONTROL.sub("", value or "")


class ExtractIn(In):
    text: str = Field("", max_length=MAX_TEXT)
    alternates: list[Annotated[str, Field(max_length=MAX_TEXT)]] = Field(default_factory=list, max_length=3)   # otras lecturas del OCR
    qr: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=20)              # texto de los códigos QR

    @model_validator(mode="after")
    def _something(self):
        if not self.text and not self.qr:
            raise ValueError("No hay texto que analizar.")
        return self


def _suggest(db: Session, client_id, out: dict) -> dict:
    """Propone cómo registrar el documento: venta, compra o gasto, con la cuenta y la forma de pago habituales."""
    fields, items = out["fields"], out["items"]
    for item in items:
        found = stock.match_item(db, client_id, item["description"])
        item["item_id"] = found.id if found else None
        item["category"] = {"5.1.01": "raw_material", "5.1.02": "packaging"}.get(classify(item["description"])["account_code"], "merchandise")
    rnc = fields["rnc"]["value"]
    history = {t: accounts.party_defaults(db, client_id, t, rnc) for t in ("purchase", "expense")} if rnc else {}
    known = [t for t, h in history.items() if h["found"]]
    guess = classify(" ".join([fields["name"]["value"] or "", *(i["description"] for i in items)]))
    if out["direction"] == "sale":
        kind = "sale"
    elif any(i["item_id"] for i in items):      # lo que ya está en el inventario entra al inventario, aunque antes se anotara como gasto
        kind = "purchase"
    elif known:
        kind = max(known, key=lambda t: history[t]["transaction_date"])      # como se registró la última vez
    elif items and guess["purchase_class"] == "09":      # materia prima
        kind = "purchase"
    else:
        kind = "expense" if out["document_kind"] == "minor_expense" or not items or guess["account_code"] else "purchase"
    last = history.get(kind) or {}
    account = last.get("account_code") or (guess["account_code"] if kind == "expense" else None)
    try:
        account = accounts.validate_account(db, client_id, account)
    except ValidationFailed:
        account = None
    return {"type": kind, "account_code": account, "purchase_class": last.get("purchase_class") or (guess["purchase_class"] if kind == "expense" else None),
            "payment_method": fields["payment_method"]["value"] or last.get("payment_method"), "concept": last.get("concept"), "learned": bool(last.get("found"))}


@router.post("/extract")
def extract_fields(payload: ExtractIn, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Datos de la factura (RNC, NCF, fecha, montos) a partir del texto reconocido. No guarda nada."""
    def lookup(rnc: str):
        row = taxpayer_svc.get(db, rnc)
        return row.name if row else None

    out = extract(_clean_text(payload.text), client_rnc=ctx.client.rnc, lookup=lookup,
                  alternates=[_clean_text(t) for t in payload.alternates], qr=[_clean_text(q) for q in payload.qr])
    out["suggestion"] = _suggest(db, ctx.client_id, out)
    return jsonify(out)


def _page_jpeg(fitz, page, dpi: int, budget: int) -> bytes | None:
    """Página en gris, con la mayor resolución que quepa en lo que queda de la respuesta."""
    side = max(page.rect.width, page.rect.height) / 72
    while dpi >= 100:
        scale = min(dpi, 4000 / side) / 72      # una página gigante no puede agotar la memoria
        data = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False).tobytes("jpeg", jpg_quality=75)
        if len(data) <= budget:
            return data
        dpi = int(dpi * 0.75)
    return None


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
        pages, budget = [], MAX_IMAGES_BYTES
        for i in range(doc.page_count):
            page = doc.load_page(i)
            text = _clean_text(rows_from_words(page.get_text("words")))[:MAX_TEXT]
            has_text = len(text.strip()) >= 20
            entry = {"page": i + 1, **({"text": text} if has_text else {})}
            if not has_text or i < MAX_QR_PAGES:
                jpeg = _page_jpeg(fitz, page, 130 if has_text else 250, budget)
                if jpeg:
                    budget -= len(jpeg)
                    entry["qr_image" if has_text else "image"] = base64.b64encode(jpeg).decode()
                elif not has_text:
                    raise ValidationFailed("file", f"El PDF es demasiado pesado para leerlo completo: divídelo (se leyeron {i} páginas).")
            pages.append(entry)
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
