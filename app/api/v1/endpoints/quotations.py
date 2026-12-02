"""Cotizaciones (estructura PROVISIONAL, ver app/models/quotation.py)."""
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import Page, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.models import Quotation, QuotationItem
from app.repositories import QuotationRepository
from app.schemas.modules import QuotationIn, QuotationItemIn, QuotationOut, QuotationUpdate
from app.services import audit
from app.services.accounting.money import ZERO, q2
from app.services.exports.pdf import quotation_pdf

router = APIRouter(prefix="/quotations", tags=["quotations"])


def _out(db: Session, quotation: Quotation) -> dict:
    items = db.scalars(select(QuotationItem).where(
        QuotationItem.client_id == quotation.client_id, QuotationItem.quotation_id == quotation.id
    ).order_by(QuotationItem.position))
    data = QuotationOut.model_validate(quotation).model_dump(mode="json")
    data["items"] = [
        {"id": str(i.id), "description": i.description, "quantity": str(i.quantity),
         "unit_price": str(i.unit_price), "line_total": str(i.line_total)} for i in items
    ]
    return data


def _ensure_unique_number(db: Session, client_id, number: str, exclude_id=None) -> None:
    stmt = QuotationRepository(db, client_id).query().where(Quotation.quotation_number == number)
    if exclude_id:
        stmt = stmt.where(Quotation.id != exclude_id)
    if db.scalar(stmt.limit(1)):
        raise ValidationFailed("quotation_number", "Ya existe una cotización activa con este número.")


def _lines(items: list[QuotationItemIn]) -> list[dict]:
    return [{"position": n, "description": i.description, "quantity": i.quantity, "unit_price": i.unit_price,
             "line_total": q2(i.quantity * i.unit_price)} for n, i in enumerate(items)]


def _replace_items(db: Session, client_id, lines: list[dict]):
    def hook(quotation: Quotation) -> None:
        db.execute(delete(QuotationItem).where(QuotationItem.client_id == client_id, QuotationItem.quotation_id == quotation.id))
        for line in lines:
            db.add(QuotationItem(client_id=client_id, quotation_id=quotation.id, **line))
    return hook


@router.get("")
def list_quotations(
    q: str | None = None, archived: bool = False, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    repo = QuotationRepository(db, ctx.client_id)
    stmt = repo.query(include_archived=archived)
    if archived:
        stmt = stmt.where(Quotation.archived_at.is_not(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Quotation.quotation_number.ilike(like), Quotation.status.ilike(like)))
    items, total = repo.paginate(stmt, order_by=[Quotation.issue_date.desc(), Quotation.created_at.desc()], limit=page.limit, offset=page.offset)
    return jsonify({"items": [QuotationOut.model_validate(i).model_dump(mode="json") for i in items], "total": total})


@router.get("/{quotation_id}")
def get_quotation(quotation_id: uuid.UUID, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return _out(db, get_or_404(QuotationRepository(db, ctx.client_id), quotation_id, include_archived=True))


@router.get("/{quotation_id}/pdf")
def download_quotation_pdf(quotation_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """PDF de una cotización (estructura PROVISIONAL). Consulta con el cliente activo: una cotización de otro cliente es 404."""
    quotation = get_or_404(QuotationRepository(db, ctx.client_id), quotation_id, include_archived=True)
    content = quotation_pdf({"legal_name": ctx.client.legal_name, "rnc": ctx.client.rnc}, _out(db, quotation))
    audit.record(db, action="export", entity_type="quotation_pdf", entity_id=str(quotation.id), admin_user_id=ctx.auth.user.id,
                 client_id=ctx.client_id, after={"quotation_number": quotation.quotation_number, "bytes": len(content)},
                 ip_address=actor_from(request, ctx.auth).ip_address)
    db.commit()
    safe = "".join(c for c in quotation.quotation_number if c.isalnum() or c in "-_") or "cotizacion"
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="Cotizacion_{safe}.pdf"'})


@router.post("", status_code=201)
def create_quotation(payload: QuotationIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    _ensure_unique_number(db, ctx.client_id, payload.quotation_number)
    lines = _lines(payload.items)
    subtotal = sum((l["line_total"] for l in lines), ZERO)
    data = payload.model_dump(exclude={"items"})
    data.update(subtotal=subtotal, total=subtotal + payload.tax_amount)
    quotation = record_service(db, ctx, request, QuotationRepository, "quotation").create(
        data, hook=_replace_items(db, ctx.client_id, lines))
    return _out(db, quotation)


@router.patch("/{quotation_id}")
def update_quotation(quotation_id: uuid.UUID, payload: QuotationUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    current = get_or_404(QuotationRepository(db, ctx.client_id), quotation_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"items"})
    reject_nulls(changes, {"valid_until", "notes"})
    if "quotation_number" in changes:
        _ensure_unique_number(db, ctx.client_id, changes["quotation_number"], exclude_id=current.id)
    valid_until = changes.get("valid_until", current.valid_until)
    if valid_until and valid_until < changes.get("issue_date", current.issue_date):
        raise ValidationFailed("valid_until", "La fecha de validez no puede ser anterior a la de emisión.")

    lines, hook = None, None
    subtotal = current.subtotal
    if payload.items is not None:
        lines = _lines(payload.items)
        subtotal = sum((l["line_total"] for l in lines), ZERO)
        hook = _replace_items(db, ctx.client_id, lines)
    changes.update(subtotal=subtotal, total=subtotal + changes.get("tax_amount", current.tax_amount))
    quotation = record_service(db, ctx, request, QuotationRepository, "quotation").update(quotation_id, changes, hook=hook)
    return _out(db, quotation)


@router.post("/{quotation_id}/archive")
def archive_quotation(quotation_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return _out(db, record_service(db, ctx, request, QuotationRepository, "quotation").archive(quotation_id))


@router.post("/{quotation_id}/restore")
def restore_quotation(quotation_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    current = get_or_404(QuotationRepository(db, ctx.client_id), quotation_id, include_archived=True)
    _ensure_unique_number(db, ctx.client_id, current.quotation_number, exclude_id=current.id)
    return _out(db, record_service(db, ctx, request, QuotationRepository, "quotation").restore(quotation_id))


@router.delete("/{quotation_id}", status_code=204)
def delete_quotation(quotation_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    record_service(db, ctx, request, QuotationRepository, "quotation").delete(quotation_id)
    return Response(status_code=204)
