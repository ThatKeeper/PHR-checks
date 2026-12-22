import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import Page, check_period, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.repositories import TransactionRepository
from app.schemas.common import In, Warning_
from app.schemas.transactions import (
    LineOut, TransactionIn, TransactionList, TransactionOut, TransactionSaved, TransactionTotals, TransactionUpdate, TxType,
)
from app.services import stock
from app.services import transactions as svc
from app.services.ledger import accounts
from app.services.ledger.suggest import parse_expense
from app.services.settings import get_tax_settings
from app.services.taxpayers import clean_rnc, learn_taxpayer

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("/search")
def search_transactions(
    q: str | None = None, limit: int = Query(20, ge=1, le=50),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Búsqueda entre ventas, compras y gastos (para vincular documentos)."""
    from sqlalchemy import or_

    from app.models import Transaction

    stmt = TransactionRepository(db, ctx.client_id).query()
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transaction.ncf.ilike(like), Transaction.third_party_name.ilike(like), Transaction.third_party_rnc.ilike(like)))
    rows = db.scalars(stmt.order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc()).limit(limit)).all()
    lines = stock.lines_of(db, ctx.client_id, [t.id for t in rows])
    return jsonify({"items": [{"id": t.id, "type": t.type, "ncf": t.ncf, "third_party_name": t.third_party_name,
                               "transaction_date": t.transaction_date, "total_amount": t.total_amount, "line_count": len(lines[t.id])} for t in rows]})


class ExpenseText(In):
    text: str = Field(min_length=1, max_length=500)


@router.post("/parse-expense")
def parse_expense_text(payload: ExpenseText, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """«Combustible del camión 2,500 con tarjeta» → datos para prellenar el gasto. No guarda nada."""
    out = parse_expense(payload.text, date.today())
    if out["account_code"]:      # solo se propone una cuenta que exista en el catálogo de este cliente
        try:
            accounts.validate_account(db, ctx.client_id, out["account_code"])
        except ValidationFailed:
            out["account_code"] = None
    return jsonify(out)


@router.get("/party-defaults")
def party_defaults(type_: TxType = Query(..., alias="type"), rnc: str = Query(max_length=20), ctx: ClientContext = Depends(require_client),
                   db: Session = Depends(get_db)):
    """Cuenta, tipo y forma de pago usados la última vez con este RNC."""
    value = clean_rnc(rnc)
    return jsonify(accounts.party_defaults(db, ctx.client_id, type_, value)) if value else {"found": False}


def _out(db: Session, client_id, rows) -> list[TransactionOut]:
    lines = stock.lines_of(db, client_id, [t.id for t in rows])
    out = []
    for t in rows:
        item = TransactionOut.model_validate(t)
        item.lines = [LineOut.model_validate(line) for line in lines[t.id]]
        out.append(item)
    return out


def _stock_warnings(messages: list[str]) -> list[Warning_]:
    return [Warning_(code="stock", message=m) for m in messages]


def _warnings(db, client_id, *, type_, ncf, rnc, exclude_id=None, block=True) -> list[Warning_]:
    dup = svc.check_duplicate_ncf(db, client_id, type_=type_, ncf=ncf, third_party_rnc=rnc, exclude_id=exclude_id, block=block)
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
        items=_out(db, ctx.client_id, data["items"]), total=data["total"],
        totals=TransactionTotals(**data["totals"]),
    )


@router.post("", response_model=TransactionSaved, status_code=201)
def create_transaction(
    payload: TransactionIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    data = svc.normalize_fields(payload.model_dump(), creating=True)
    lines, policy = data.pop("lines"), data.pop("stock_policy")
    data["account_code"] = accounts.validate_account(db, ctx.client_id, data["account_code"])
    stored = svc.build_stored_fields(data=data, default_rate=get_tax_settings(db)["itbis_default_rate"])
    warnings = _warnings(db, ctx.client_id, type_=stored["type"], ncf=stored["ncf"], rnc=stored["third_party_rnc"])
    notes: list[str] = []
    tx = record_service(db, ctx, request, TransactionRepository, "transaction").create(
        stored, hook=lambda t: notes.extend(stock.sync_transaction(db, t, lines or [], actor=actor_from(request, ctx.auth), policy=policy)))
    learn_taxpayer(db, tx.third_party_rnc, tx.third_party_name)
    return TransactionSaved(item=_out(db, ctx.client_id, [tx])[0], warnings=warnings + _stock_warnings(notes))


@router.patch("/{transaction_id}", response_model=TransactionSaved)
def update_transaction(
    transaction_id: uuid.UUID, payload: TransactionUpdate, request: Request,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    current = get_or_404(TransactionRepository(db, ctx.client_id), transaction_id)
    changes = svc.normalize_fields(payload.model_dump(exclude_unset=True), type_=current.type)
    changes.pop("stock_policy", None)
    has_lines, lines = "lines" in changes, changes.pop("lines", None) or []
    if has_lines and stock.same_lines(stock.lines_of(db, ctx.client_id, [current.id])[current.id], lines):
        has_lines = False
    if "account_code" in changes and changes["account_code"] != current.account_code:
        changes["account_code"] = accounts.validate_account(db, ctx.client_id, changes["account_code"])
    reject_nulls(changes, {"concept", "account_code", "ncf", "third_party_rnc", "notes", "itbis_rate", "itbis_amount", "modified_ncf", "payment_date", *svc.DGII_CODES})
    stored = svc.build_stored_fields(data=changes, default_rate=get_tax_settings(db)["itbis_default_rate"], current=current)
    warnings = _warnings(
        db, ctx.client_id, type_=current.type, ncf=stored.get("ncf", current.ncf),
        rnc=stored.get("third_party_rnc", current.third_party_rnc), exclude_id=current.id,
        block=any(k in stored and stored[k] != getattr(current, k) for k in ("ncf", "third_party_rnc")),
    )
    notes: list[str] = []
    # El kardex se rehace si cambian las líneas, la fecha, el NCF (una nota de crédito invierte el movimiento) o el tercero
    moves = has_lines or any(k in stored and stored[k] != getattr(current, k) for k in ("transaction_date", "ncf", "third_party_name"))

    def sync(t):
        if moves:
            notes.extend(stock.sync_transaction(db, t, lines if has_lines else None, actor=actor_from(request, ctx.auth), policy=payload.stock_policy))

    tx = record_service(db, ctx, request, TransactionRepository, "transaction").update(transaction_id, stored, hook=sync)
    learn_taxpayer(db, tx.third_party_rnc, tx.third_party_name)
    return TransactionSaved(item=_out(db, ctx.client_id, [tx])[0], warnings=warnings + _stock_warnings(notes))


@router.delete("/{transaction_id}", status_code=204)
def delete_transaction(
    transaction_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    svc_ = record_service(db, ctx, request, TransactionRepository, "transaction")

    def clean(tx):
        svc.remove_document_links(db, ctx.client_id, tx.id)
        stock.remove_transaction(db, tx)     # el inventario vuelve a como estaba

    svc_.delete(transaction_id, hook=clean)
    return Response(status_code=204)
