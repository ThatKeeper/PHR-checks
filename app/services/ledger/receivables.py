"""Cuentas por cobrar y por pagar: lo facturado a crédito menos notas de crédito y abonos, con su antigüedad."""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.models import CashMovement, Settlement, Transaction
from app.services import audit
from app.services.accounting.money import ZERO, D
from app.services.stock import CREDIT_NOTES

CREDIT = "04"
MIXED = "08"
BUCKETS = (("0-30", 30), ("31-60", 60), ("61-90", 90), ("90+", None))


def credit_amount(tx: Transaction) -> Decimal:
    """Parte del comprobante que quedó a crédito (607 mixto: solo la columna «venta a crédito»)."""
    if (tx.ncf or "")[:3] in CREDIT_NOTES or tx.total_amount <= 0:
        return ZERO
    if tx.payment_method == CREDIT:   # lo retenido no se cobra ni se paga al tercero
        return max(D(tx.total_amount) - D(tx.withheld_amount), ZERO)
    if tx.type == "sale" and tx.payment_method == MIXED:
        return D(tx.paid_credit)
    return ZERO


def _note_key(tx: Transaction, ncf: str | None) -> tuple:
    """En ventas el NCF es propio; en compras lo emite el proveedor, así que también cuenta su RNC."""
    return (tx.type == "sale", ncf, None if tx.type == "sale" else tx.third_party_rnc)


def _documents(db: Session, client_id: uuid.UUID, as_of: date, kind: str | None = None) -> list[dict]:
    base = [Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.transaction_date <= as_of]
    if kind:
        base.append(Transaction.type == "sale" if kind == "receivable" else Transaction.type != "sale")
    paid = {tx: D(total) for tx, total in db.execute(select(Settlement.transaction_id, func.sum(Settlement.amount)).where(
        Settlement.client_id == client_id, Settlement.settlement_date <= as_of).group_by(Settlement.transaction_id))}
    notes: dict[tuple, Decimal] = {}
    for note in db.scalars(select(Transaction).where(*base, Transaction.modified_ncf.is_not(None))):
        if (note.ncf or "")[:3] in CREDIT_NOTES:
            key = _note_key(note, note.modified_ncf)
            notes[key] = notes.get(key, ZERO) + abs(D(note.total_amount))
    out = []
    for tx in db.scalars(select(Transaction).where(*base, Transaction.payment_method.in_((CREDIT, MIXED)))):
        original = credit_amount(tx)
        if original <= 0:
            continue
        credited = notes.get(_note_key(tx, tx.ncf), ZERO) if tx.ncf else ZERO
        settled = paid.get(tx.id, ZERO)
        age = (as_of - tx.transaction_date).days
        out.append({"id": tx.id, "type": tx.type, "transaction_date": tx.transaction_date, "ncf": tx.ncf, "third_party_name": tx.third_party_name,
                    "third_party_rnc": tx.third_party_rnc, "original": original, "credited": credited, "paid": settled,
                    "balance": original - credited - settled, "age_days": age,
                    "bucket": next(name for name, top in BUCKETS if top is None or age <= top)})
    return out


def outstanding_totals(db: Session, client_id: uuid.UUID, as_of: date) -> dict:
    docs = [d for d in _documents(db, client_id, as_of) if d["balance"] > 0]
    return {"receivable": sum((d["balance"] for d in docs if d["type"] == "sale"), ZERO),
            "payable": sum((d["balance"] for d in docs if d["type"] != "sale"), ZERO)}


def listing(db: Session, client_id: uuid.UUID, *, kind: str, as_of: date, q: str | None, settled: bool, limit: int, offset: int) -> dict:
    docs = _documents(db, client_id, as_of, kind)
    pending = [d for d in docs if d["balance"] > 0]
    aging = {name: sum((d["balance"] for d in pending if d["bucket"] == name), ZERO) for name, _ in BUCKETS}
    rows = [d for d in docs if d["balance"] <= 0] if settled else pending
    if q and q.strip():
        needle = q.strip().lower()
        rows = [d for d in rows if any(needle in (d[k] or "").lower() for k in ("third_party_name", "third_party_rnc", "ncf"))]
    rows = sorted(rows, key=lambda d: (d["transaction_date"], str(d["id"])))
    return {"items": rows[offset:offset + limit], "total": len(rows), "as_of": as_of, "aging": aging,
            "totals": {"count": len(pending), "balance": sum((d["balance"] for d in pending), ZERO)}}


def _transaction(db: Session, client_id: uuid.UUID, tx_id: uuid.UUID, lock: bool = False) -> Transaction:
    stmt = select(Transaction).where(Transaction.client_id == client_id, Transaction.id == tx_id, Transaction.archived_at.is_(None))
    tx = db.scalar(stmt.with_for_update() if lock else stmt)
    if tx is None:
        raise NotFound("El registro no existe.")
    return tx


def settlements_of(db: Session, client_id: uuid.UUID, tx_id: uuid.UUID) -> list[Settlement]:
    _transaction(db, client_id, tx_id)
    return list(db.scalars(select(Settlement).where(Settlement.client_id == client_id, Settlement.transaction_id == tx_id)
                           .order_by(Settlement.settlement_date, Settlement.created_at)))


def add_settlement(db: Session, client_id: uuid.UUID, tx_id: uuid.UUID, data: dict, actor) -> Settlement:
    tx = _transaction(db, client_id, tx_id, lock=True)     # dos abonos a la vez no pueden superar el saldo
    doc = next((d for d in _documents(db, client_id, date.max) if d["id"] == tx.id), None)
    if doc is None:
        raise ValidationFailed("amount", "Este registro no es a crédito.")
    if data["amount"] > doc["balance"]:
        raise ValidationFailed("amount", f"El abono supera el saldo pendiente ({max(doc['balance'], ZERO):,.2f}).")
    if data["settlement_date"] < tx.transaction_date:
        raise ValidationFailed("settlement_date", "No puede ser anterior a la fecha del comprobante.")
    cash = None
    if data["register_cash"]:
        sale = tx.type == "sale"
        label = " ".join(p for p in ("Cobro" if sale else "Pago", tx.ncf, tx.third_party_name) if p)
        cash = CashMovement(client_id=client_id, movement_date=data["settlement_date"], direction="inflow" if sale else "outflow",
                            category="Cobros a clientes" if sale else "Pagos a proveedores", amount=data["amount"], description=label[:500])
        db.add(cash)
        db.flush()
    row = Settlement(client_id=client_id, transaction_id=tx.id, cash_movement_id=cash.id if cash else None,
                     settlement_date=data["settlement_date"], amount=data["amount"], notes=data.get("notes") or None)
    db.add(row)
    db.flush()
    audit.record(db, action="create", entity_type="settlement", entity_id=str(row.id), admin_user_id=actor.admin_user_id, client_id=client_id,
                 after=audit.snapshot(row), ip_address=actor.ip_address)
    db.commit()
    return row


def delete_settlement(db: Session, client_id: uuid.UUID, tx_id: uuid.UUID, settlement_id: uuid.UUID, actor) -> None:
    """Elimina el abono y, si lo creó, su movimiento de caja."""
    row = db.scalar(select(Settlement).where(Settlement.client_id == client_id, Settlement.transaction_id == tx_id, Settlement.id == settlement_id))
    if row is None:
        raise NotFound("El abono no existe.")
    cash = None
    if row.cash_movement_id:
        cash = db.scalar(select(CashMovement).where(CashMovement.client_id == client_id, CashMovement.id == row.cash_movement_id))
    audit.record(db, action="delete", entity_type="settlement", entity_id=str(row.id), admin_user_id=actor.admin_user_id, client_id=client_id,
                 before=audit.snapshot(row), ip_address=actor.ip_address)
    db.delete(row)
    db.flush()
    if cash:
        db.delete(cash)
    db.commit()
