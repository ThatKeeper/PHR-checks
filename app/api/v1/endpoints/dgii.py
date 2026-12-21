"""Formatos DGII: catálogos, directorio de contribuyentes, comprobantes anulados (608) e importación desde Excel."""
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, ClientContext, actor_from, get_client_ip, require_auth, require_client
from app.api.helpers import Page, check_period, get_or_404, jsonify, record_service, reject_nulls
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import NotFound, ValidationFailed
from app.models import VoidedNcf
from app.repositories import VoidedNcfRepository
from app.schemas.common import In, Out
from app.services import taxpayers as taxpayer_svc
from app.services.accounting.money import date_filters
from app.services.documents.service import read_limited
from app.services.exports import dgii_catalogs as cat
from app.services.exports import dgii_import
from app.services.validators import blank_to_none, normalize_ncf

router = APIRouter(tags=["dgii"])


@router.get("/dgii/catalogs")
def catalogs(auth: AuthContext = Depends(require_auth)):
    return cat.catalogs_payload()


# ---------------------------------------------------------------- directorio de contribuyentes
class TaxpayerIn(In):
    rnc: str = Field(min_length=9, max_length=20)
    name: str = Field(min_length=1, max_length=250)


class TaxpayerUpdate(In):
    name: str = Field(min_length=1, max_length=250)


SOURCES = {"manual": "Escrito a mano", "app": "Aprendido de un registro", "excel": "Importado de Excel", "dgii": "Listado DGII"}


def _taxpayer(t) -> dict:
    return {"id": t.rnc, "rnc": t.rnc, "name": t.name, "source": t.source, "source_label": SOURCES.get(t.source, t.source),
            "updated_at": t.updated_at}


@router.get("/taxpayers")
def list_taxpayers(q: str | None = None, page: Page = Depends(),
                   auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    items, total = taxpayer_svc.search_page(db, q, page.limit, page.offset)
    return jsonify({"items": [_taxpayer(t) for t in items], "total": total, "directory_size": taxpayer_svc.count(db)})


@router.get("/taxpayers/suggest")
def suggest_taxpayers(q: str = Query(min_length=1, max_length=100), auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Autocompletado mientras se escribe el RNC, la cédula o el nombre."""
    return {"items": [{"rnc": t.rnc, "name": t.name} for t in taxpayer_svc.suggest(db, q)]}


class TaxpayerBatch(In):
    rows: list[tuple[Annotated[str, Field(max_length=20)], Annotated[str, Field(max_length=300)]]] = Field(min_length=1, max_length=5000)


@router.post("/taxpayers/batch")
def import_taxpayer_batch(payload: TaxpayerBatch, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Un lote del listado de RNC de la DGII. El navegador abre el archivo y lo manda por partes: así cabe en el
    límite por petición de Vercel, que no admite el archivo completo."""
    return taxpayer_svc.bulk_upsert(db, payload.rows, "dgii")


@router.get("/taxpayers/{rnc}")
def get_taxpayer(rnc: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    row = taxpayer_svc.get(db, rnc)
    if row is None:
        raise NotFound("No está en el directorio.")
    return jsonify(_taxpayer(row))


@router.post("/taxpayers", status_code=201)
def create_taxpayer(payload: TaxpayerIn, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return jsonify({"item": _taxpayer(taxpayer_svc.save(db, payload.rnc, payload.name, "manual"))})


@router.patch("/taxpayers/{rnc}")
def save_taxpayer(rnc: str, payload: TaxpayerUpdate, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    if taxpayer_svc.get(db, rnc) is None:
        raise NotFound("No está en el directorio.")
    return jsonify({"item": _taxpayer(taxpayer_svc.save(db, rnc, payload.name, "manual"))})


@router.delete("/taxpayers/{rnc}", status_code=204)
def delete_taxpayer(rnc: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    if not taxpayer_svc.delete(db, rnc):
        raise NotFound("No está en el directorio.")
    return Response(status_code=204)


@router.post("/taxpayers/import")
def import_taxpayers(file: UploadFile = File(...), password: str | None = Form(None, max_length=256),
                     auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Listado oficial de RNC de la DGII (.zip o .txt) o la hoja «BD» de un control en Excel."""
    content = read_limited(file.file, get_settings().max_upload_size)
    name = (file.filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        wb = dgii_import.open_workbook(content, blank_to_none(password))
        try:
            rows = list(dgii_import._directory_rows(wb))
        finally:
            wb.close()
        if not rows:
            raise ValidationFailed("file", "El libro no tiene una hoja «BD» con RNC y nombres.")
        stats = taxpayer_svc.bulk_upsert(db, rows, "excel")
    elif name.endswith((".zip", ".txt", ".csv")):
        stats = taxpayer_svc.import_dgii_listing(db, content, name)
    else:
        raise ValidationFailed("file", "Sube el listado de RNC de la DGII (.zip/.txt) o un Excel con la hoja BD.")
    return {**stats, "total": taxpayer_svc.count(db)}


# ---------------------------------------------------------------- 608: comprobantes anulados
class VoidedIn(In):
    ncf: str = Field(min_length=11, max_length=30)
    voucher_date: date
    void_type: str = Field(pattern=r"^\d{2}$")
    notes: str | None = Field(None, max_length=1000)


class VoidedUpdate(In):
    ncf: str | None = Field(None, min_length=11, max_length=30)
    voucher_date: date | None = None
    void_type: str | None = Field(None, pattern=r"^\d{2}$")
    notes: str | None = Field(None, max_length=1000)


class VoidedOut(Out):
    id: uuid.UUID
    ncf: str
    voucher_date: date
    void_type: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


def _voided_fields(data: dict) -> dict:
    out = dict(data)
    if "ncf" in out and out["ncf"] is not None:
        out["ncf"] = normalize_ncf(out["ncf"])
    if out.get("void_type") is not None and out["void_type"] not in cat.VOID_TYPES:
        raise ValidationFailed("void_type", "Tipo de anulación no válido.")
    if "notes" in out:
        out["notes"] = blank_to_none(out["notes"])
    return out


def _save_voided(call):
    try:
        return call()
    except IntegrityError as exc:
        raise ValidationFailed("ncf", "Ese NCF ya está registrado como anulado.") from exc


@router.get("/voided-ncfs")
def list_voided(q: str | None = None, date_from: date | None = None, date_to: date | None = None,
                page: Page = Depends(), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    check_period(date_from, date_to)
    repo = VoidedNcfRepository(db, ctx.client_id)
    stmt = repo.query().where(*date_filters(VoidedNcf.voucher_date, date_from, date_to))
    if q and q.strip():
        stmt = stmt.where(or_(VoidedNcf.ncf.ilike(f"%{q.strip()}%"), VoidedNcf.notes.ilike(f"%{q.strip()}%")))
    items, total = repo.paginate(stmt, order_by=[VoidedNcf.voucher_date.desc(), VoidedNcf.ncf], limit=page.limit, offset=page.offset)
    return jsonify({"items": [VoidedOut.model_validate(i).model_dump() for i in items], "total": total})


@router.post("/voided-ncfs", status_code=201)
def create_voided(payload: VoidedIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    data = _voided_fields(payload.model_dump())
    obj = _save_voided(lambda: record_service(db, ctx, request, VoidedNcfRepository, "voided_ncf").create(data))
    return jsonify({"item": VoidedOut.model_validate(obj).model_dump()})


@router.patch("/voided-ncfs/{item_id}")
def update_voided(item_id: uuid.UUID, payload: VoidedUpdate, request: Request,
                  ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    get_or_404(VoidedNcfRepository(db, ctx.client_id), item_id)
    changes = _voided_fields(payload.model_dump(exclude_unset=True))
    reject_nulls(changes, {"notes"})
    obj = _save_voided(lambda: record_service(db, ctx, request, VoidedNcfRepository, "voided_ncf").update(item_id, changes))
    return jsonify({"item": VoidedOut.model_validate(obj).model_dump()})


@router.delete("/voided-ncfs/{item_id}", status_code=204)
def delete_voided(item_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    record_service(db, ctx, request, VoidedNcfRepository, "voided_ncf").delete(item_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- importación de controles en Excel
@router.post("/dgii/import")
def import_excel(
    request: Request, file: UploadFile = File(...), password: str | None = Form(None, max_length=256),
    kind: str | None = Form(None, max_length=3), dry_run: bool = Form(True), include_directory: bool = Form(True),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Vista previa (dry_run=true, no guarda) o importación definitiva de un control 606/607/608 en Excel.
    La contraseña solo se usa en memoria para abrir el archivo; no se guarda ni se registra."""
    if kind not in (None, "", "606", "607", "608"):
        raise ValidationFailed("kind", "Formato no válido.")
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise ValidationFailed("file", "Sube un libro de Excel .xlsx o .xlsm.")
    content = read_limited(file.file, get_settings().max_upload_size)
    result = dgii_import.import_workbook(
        db, client_id=ctx.client_id, content=content, password=blank_to_none(password), kind_hint=kind or None,
        dry_run=dry_run, actor_id=ctx.auth.user.id, ip=get_client_ip(request), include_directory=include_directory,
    )
    return jsonify(result)
