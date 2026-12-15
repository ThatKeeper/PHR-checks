import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import Page, check_period, get_or_404, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.repositories import TransactionRepository
from app.schemas.common import Warning_
from app.schemas.transactions import (
    TransactionIn, TransactionList, TransactionOut, TransactionSaved, TransactionTotals, TransactionUpdate, TxType,
)
from app.services import transactions as svc
from app.services.settings import get_tax_settings
from app.services.taxpayers import learn_taxpayer

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("/search")
def search_transactions(
    q: str | None = None, limit: int = Query(20, ge=1, le=50),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Búsqueda entre ventas, compras y gastos (para vincular documentos)."""
    from sqlalchemy import or_

    from app.api.helpers import jsonify
    from app.models import Transaction

    stmt = TransactionRepository(db, ctx.client_id).query()
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transaction.ncf.ilike(like), Transaction.third_party_name.ilike(like), Transaction.third_party_rnc.ilike(like)))
    rows = db.scalars(stmt.order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc()).limit(limit)).all()
    return jsonify({"items": [{"id": t.id, "type": t.type, "ncf": t.ncf, "third_party_name": t.third_party_name,
                               "transaction_date": t.transaction_date, "total_amount": t.total_amount} for t in rows]})


def _warnings(db, client_id, *, type_, ncf, rnc, exclude_id=None) -> list[Warning_]:
    dup = svc.find_duplicate_ncf(db, client_id, type_=type_, ncf=ncf, third_party_rnc=rnc, exclude_id=exclude_id)
    if not dup:
        return []
    return [Warning_(code="duplicate_ncf", existing_id=dup.id,
                     message=f"Ya existe un registro con el NCF {ncf} ({dup.third_party_name}, {dup.transaction_date:%d/%m/%Y}). Verifica que no esté duplicado.")]


@router.get("", response_model=TransactionList)
def list_transactions(
    type_: TxType = Query(..., alias="type"), q: str | None = None, date_from: date | None = None,
    date_to: date | None = None, page: Page = Depends(), ctx: ClientContext = Depends(require_client),
    db: Session = Depends(get_db),
):
    check_period(date_from, date_to)
    data = svc.list_transactions(db, ctx.client_id, type_=type_, q=q, date_from=date_from, date_to=date_to,
                                 limit=page.limit, offset=page.offset)
    return TransactionList(
        items=[TransactionOut.model_validate(t) for t in data["items"]], total=data["total"],
        totals=TransactionTotals(**data["totals"]),
    )


@router.post("", response_model=TransactionSaved, status_code=201)
def create_transaction(
    payload: TransactionIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    data = svc.normalize_fields(payload.model_dump(), creating=True)
    stored = svc.build_stored_fields(data=data, default_rate=get_tax_settings(db)["itbis_default_rate"])
    warnings = _warnings(db, ctx.client_id, type_=stored["type"], ncf=stored["ncf"], rnc=stored["third_party_rnc"])
    tx = record_service(db, ctx, request, TransactionRepository, "transaction").create(stored)
    learn_taxpayer(db, tx.third_party_rnc, tx.third_party_name)
    return TransactionSaved(item=TransactionOut.model_validate(tx), warnings=warnings)


@router.patch("/{transaction_id}", response_model=TransactionSaved)
def update_transaction(
    transaction_id: uuid.UUID, payload: TransactionUpdate, request: Request,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    current = get_or_404(TransactionRepository(db, ctx.client_id), transaction_id)
    changes = svc.normalize_fields(payload.model_dump(exclude_unset=True))
    reject_nulls(changes, {"ncf", "third_party_rnc", "notes", "itbis_rate", "itbis_amount", "modified_ncf", "payment_date", *svc.DGII_CODES})
    stored = svc.build_stored_fields(data=changes, default_rate=get_tax_settings(db)["itbis_default_rate"], current=current)
    warnings = _warnings(
        db, ctx.client_id, type_=current.type, ncf=stored.get("ncf", current.ncf),
        rnc=stored.get("third_party_rnc", current.third_party_rnc), exclude_id=current.id,
    )
    tx = record_service(db, ctx, request, TransactionRepository, "transaction").update(transaction_id, stored)
    learn_taxpayer(db, tx.third_party_rnc, tx.third_party_name)
    return TransactionSaved(item=TransactionOut.model_validate(tx), warnings=warnings)


@router.delete("/{transaction_id}", status_code=204)
def delete_transaction(
    transaction_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    svc_ = record_service(db, ctx, request, TransactionRepository, "transaction")
    svc_.delete(transaction_id, hook=lambda tx: svc.remove_document_links(db, ctx.client_id, tx.id))
    return Response(status_code=204)
