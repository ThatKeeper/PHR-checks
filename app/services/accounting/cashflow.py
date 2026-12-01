"""Flujo de caja: solo movimientos REALES registrados. Las cifras devengadas van aparte y rotuladas."""
import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import CashMovement, Transaction
from app.repositories import CashMovementRepository
from app.services.accounting.money import D, ZERO, date_filters, scalar_sum


def _net(db: Session, client_id: uuid.UUID, *where) -> tuple:
    base = (CashMovement.client_id == client_id, CashMovement.archived_at.is_(None), *where)
    return (
        scalar_sum(db, CashMovement.amount, CashMovement.direction == "inflow", *base),
        scalar_sum(db, CashMovement.amount, CashMovement.direction == "outflow", *base),
    )


def cash_position(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date | None) -> dict:
    opening = ZERO
    if date_from:
        inflow, outflow = _net(db, client_id, CashMovement.movement_date < date_from)
        opening = inflow - outflow
    inflows, outflows = _net(db, client_id, *date_filters(CashMovement.movement_date, date_from, date_to))
    return {
        "opening_balance": opening, "inflows": inflows, "outflows": outflows,
        "net": inflows - outflows, "closing_balance": opening + inflows - outflows,
    }


def accrual_reference(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date | None) -> dict:
    """Referencia DEVENGADA (facturado), NO es caja: no se mezcla con los movimientos reales."""
    where = date_filters(Transaction.transaction_date, date_from, date_to)
    out = {}
    for type_ in ("sale", "purchase", "expense"):
        out[type_] = scalar_sum(db, Transaction.total_amount, Transaction.client_id == client_id,
                                Transaction.archived_at.is_(None), Transaction.type == type_, *where)
    return out


def list_movements(
    db: Session, client_id: uuid.UUID, *, date_from, date_to, direction, category, q, limit, offset,
) -> dict:
    repo = CashMovementRepository(db, client_id)
    filters = date_filters(CashMovement.movement_date, date_from, date_to)
    if direction:
        filters.append(CashMovement.direction == direction)
    if category:
        filters.append(CashMovement.category == category)
    if q and q.strip():
        like = f"%{q.strip()}%"
        filters.append(or_(CashMovement.description.ilike(like), CashMovement.category.ilike(like)))
    items, total = repo.paginate(
        repo.query().where(*filters), order_by=[CashMovement.movement_date.desc(), CashMovement.created_at.desc()],
        limit=limit, offset=offset,
    )
    categories = [c for (c,) in db.execute(
        select(CashMovement.category).where(CashMovement.client_id == client_id, CashMovement.archived_at.is_(None))
        .distinct().order_by(CashMovement.category))]
    return {
        "items": items, "total": total, "categories": categories,
        "summary": cash_position(db, client_id, date_from, date_to),
        "accrual_reference": accrual_reference(db, client_id, date_from, date_to),
    }
