"""Ventas, compras y gastos: cálculo de valores derivados, duplicados de NCF y listados con totales."""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import DocumentTransaction, Transaction
from app.repositories import TransactionRepository
from app.services.accounting.money import D, date_filters, q2
from app.services.validators import blank_to_none, normalize_ncf, normalize_rnc


def derive_amounts(
    *, taxable: Decimal, treatment: str, rate: Decimal | None, manual_itbis: Decimal | None,
    exempt: Decimal, default_rate: Decimal,
) -> dict:
    """Única fuente de verdad del ITBIS y el total (la interfaz NO recalcula).

    - rate:   ITBIS = base × tasa / 100 (tasa indicada o la predeterminada configurable).
    - exempt: sin ITBIS.
    - manual: ITBIS indicado a mano.
    Total = base imponible + monto exento + ITBIS. El monto retenido se guarda aparte y no resta del total.
    """
    if treatment == "rate":
        used_rate = rate if rate is not None else default_rate
        itbis = q2(taxable * used_rate / Decimal(100))
        stored_rate = used_rate
    elif treatment == "exempt":
        itbis, stored_rate = Decimal("0.00"), None
    elif treatment == "manual":
        if manual_itbis is None:
            raise ValidationFailed("itbis_amount", "Indica el monto de ITBIS.")
        itbis, stored_rate = q2(manual_itbis), None
    else:
        raise ValidationFailed("itbis_treatment", "Tratamiento de ITBIS no válido.")
    return {"itbis_rate": stored_rate, "itbis_amount": itbis, "total_amount": q2(taxable + itbis + exempt)}


def treatment_of(tx: Transaction) -> str:
    if tx.itbis_rate is not None:
        return "rate"
    return "manual" if D(tx.itbis_amount) != 0 else "exempt"


def normalize_fields(data: dict) -> dict:
    out = dict(data)
    if "ncf" in out:
        out["ncf"] = normalize_ncf(out["ncf"])
    if "third_party_rnc" in out:
        value = blank_to_none(out["third_party_rnc"])
        out["third_party_rnc"] = normalize_rnc(value, "third_party_rnc") if value else None
    if "notes" in out:
        out["notes"] = blank_to_none(out["notes"])
    return out


def build_stored_fields(*, data: dict, default_rate: Decimal, current: Transaction | None = None) -> dict:
    """Combina lo recibido con el registro actual (si existe) y devuelve los campos a guardar."""
    merged = {
        "taxable_amount": current.taxable_amount if current else None,
        "itbis_treatment": treatment_of(current) if current else "rate",
        "itbis_rate": current.itbis_rate if current else None,
        "itbis_amount": current.itbis_amount if current else None,
        "exempt_amount": current.exempt_amount if current else Decimal("0.00"),
    }
    merged.update({k: v for k, v in data.items() if k in merged})
    derived = derive_amounts(
        taxable=merged["taxable_amount"], treatment=merged["itbis_treatment"], rate=merged["itbis_rate"],
        manual_itbis=merged["itbis_amount"] if merged["itbis_treatment"] == "manual" else None,
        exempt=merged["exempt_amount"], default_rate=default_rate,
    )
    stored = {k: v for k, v in data.items() if k != "itbis_treatment"}
    stored.update({"taxable_amount": merged["taxable_amount"], "exempt_amount": merged["exempt_amount"], **derived})
    return stored


def find_duplicate_ncf(
    db: Session, client_id: uuid.UUID, *, type_: str, ncf: str | None, third_party_rnc: str | None,
    exclude_id: uuid.UUID | None = None,
) -> Transaction | None:
    """Mismo cliente, mismo tipo y mismo NCF. En compras y gastos el NCF lo emite el proveedor, así que
    además debe coincidir su RNC (si se conoce). Es una ADVERTENCIA: no bloquea el guardado."""
    if not ncf:
        return None
    stmt = TransactionRepository(db, client_id).query().where(Transaction.type == type_, Transaction.ncf == ncf)
    if type_ != "sale" and third_party_rnc:
        stmt = stmt.where(Transaction.third_party_rnc == third_party_rnc)
    if exclude_id:
        stmt = stmt.where(Transaction.id != exclude_id)
    return db.scalar(stmt.limit(1))


def list_transactions(
    db: Session, client_id: uuid.UUID, *, type_: str, q: str | None, date_from: date | None, date_to: date | None,
    limit: int, offset: int,
) -> dict:
    repo = TransactionRepository(db, client_id)
    filters = [Transaction.type == type_, *date_filters(Transaction.transaction_date, date_from, date_to)]
    if q and q.strip():
        like = f"%{q.strip()}%"
        filters.append(or_(Transaction.ncf.ilike(like), Transaction.third_party_name.ilike(like), Transaction.third_party_rnc.ilike(like)))
    stmt = repo.query().where(*filters)
    items, total = repo.paginate(stmt, order_by=[Transaction.transaction_date.desc(), Transaction.created_at.desc()], limit=limit, offset=offset)

    sums = db.execute(
        select(
            func.sum(Transaction.taxable_amount), func.sum(Transaction.exempt_amount), func.sum(Transaction.itbis_amount),
            func.sum(Transaction.withheld_amount), func.sum(Transaction.total_amount),
        ).where(Transaction.client_id == client_id, Transaction.archived_at.is_(None), *filters)
    ).one()
    totals = dict(zip(("taxable_amount", "exempt_amount", "itbis_amount", "withheld_amount", "total_amount"), map(D, sums)))
    totals["count"] = total
    return {"items": items, "total": total, "totals": totals}


def remove_document_links(db: Session, client_id: uuid.UUID, transaction_id: uuid.UUID) -> None:
    db.execute(delete(DocumentTransaction).where(
        DocumentTransaction.client_id == client_id, DocumentTransaction.transaction_id == transaction_id))
