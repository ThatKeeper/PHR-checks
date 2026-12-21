"""Catálogo de cuentas por cliente y resumen por cuenta.

El resumen se DERIVA de los registros (ventas, compras, gastos, kardex, producción, activos, pasivos…): no es un libro
diario ni fuerza el cuadre. Lo que no tiene cuenta asignada aparece aparte para poder clasificarlo.
"""
import re
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import (
    Account, EquityEntry, FixedAsset, InventoryItem, InventoryMovement, Liability, ProductionOrder, Transaction, TransactionLine,
)
from app.services.accounting.cashflow import cash_position
from app.services.accounting.depreciation import accumulated_at, period_depreciation
from app.services.accounting.money import ZERO, D, date_filters, q2, scalar_sum
from app.services.ledger.receivables import outstanding_totals
from app.services.ledger.template_food import ACCOUNTS as FOOD

CODE_RE = re.compile(r"^\d{1,4}(\.\d{1,4}){0,5}$")
GROUPS = {"asset": "Activos", "liability": "Pasivos", "equity": "Patrimonio", "income": "Ingresos",
          "production": "Costos de producción", "cost": "Costo de ventas", "expense": "Gastos"}
BALANCE_GROUPS = {"asset", "liability", "equity"}
NON_DEDUCTIBLE = "7.1.04"
STOCK_ACCOUNTS = {"raw_material": "1.1.03", "packaging": "1.1.04", "in_process": "1.1.05", "finished": "1.1.06",
                  "merchandise": "1.1.06", "in_transit": "1.1.07"}


def level(code: str) -> int:
    return code.count(".") + 1


def sort_key(code: str) -> list[int]:
    return [int(p) for p in code.split(".")]


def check_code(code: str) -> str:
    value = re.sub(r"\s", "", code)
    if not CODE_RE.match(value):
        raise ValidationFailed("code", "Usa números separados por puntos, por ejemplo 7.1.02.")
    return value


def ensure_unique(db: Session, client_id: uuid.UUID, code: str) -> None:
    if db.scalar(select(Account.id).where(Account.client_id == client_id, Account.code == code).limit(1)):
        raise ValidationFailed("code", "Ya existe una cuenta con este código.")


def _has_children(db: Session, client_id: uuid.UUID, code: str) -> bool:
    return db.scalar(select(Account.id).where(Account.client_id == client_id, Account.code.like(f"{code}.%")).limit(1)) is not None


def validate_account(db: Session, client_id: uuid.UUID, code: str | None) -> str | None:
    """Código usable en un registro: existe, está activa y es de detalle (no un título como 1.1)."""
    if not code or not code.strip():
        return None
    code = code.strip()
    row = db.scalar(select(Account).where(Account.client_id == client_id, Account.code == code))
    if row is None:
        raise ValidationFailed("account_code", "Esta cuenta no está en el catálogo del cliente.")
    if not row.is_active:
        raise ValidationFailed("account_code", "Esta cuenta está inactiva.")
    if level(code) < 3 and _has_children(db, client_id, code):
        raise ValidationFailed("account_code", "Elige una cuenta de detalle, no un grupo.")
    return code


def load_food_template(db: Session, client_id: uuid.UUID) -> int:
    """Añade las cuentas que falten; nunca cambia las que ya existen."""
    have = set(db.scalars(select(Account.code).where(Account.client_id == client_id)))
    rows = [Account(client_id=client_id, code=c, name=n, group_key=g, nature=nt, usage=u) for c, n, g, nt, u in FOOD if c not in have]
    db.add_all(rows)
    db.flush()
    return len(rows)


def in_use(db: Session, client_id: uuid.UUID, code: str) -> bool:
    return _has_children(db, client_id, code) or any(
        db.scalar(select(m.id).where(m.client_id == client_id, m.account_code == code).limit(1)) is not None
        for m in (Transaction, FixedAsset, Liability, EquityEntry))


def search(db: Session, client_id: uuid.UUID, q: str | None) -> list[Account]:
    stmt = select(Account).where(Account.client_id == client_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Account.code.like(f"{q.strip()}%"), Account.name.ilike(like), Account.usage.ilike(like)))
    return sorted(db.scalars(stmt), key=lambda a: sort_key(a.code))


def non_deductible(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date | None) -> Decimal:
    """Gastos en la cuenta 7.1.04 (o sus subcuentas): se suman de vuelta a la base del ISR (IR-2)."""
    where = [Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type != "sale",
             or_(Transaction.account_code == NON_DEDUCTIBLE, Transaction.account_code.like(f"{NON_DEDUCTIBLE}.%")),
             *date_filters(Transaction.transaction_date, date_from, date_to)]
    return scalar_sum(db, Transaction.taxable_amount, *where) + scalar_sum(db, Transaction.exempt_amount, *where)


def _stocked_by_tx(db: Session, client_id: uuid.UUID, date_from, date_to) -> dict:
    rows = db.execute(select(InventoryMovement.transaction_id, func.sum(InventoryMovement.total_cost)).where(
        InventoryMovement.client_id == client_id, InventoryMovement.kind == "purchase",
        *date_filters(InventoryMovement.movement_date, date_from, date_to)).group_by(InventoryMovement.transaction_id))
    return {tx: D(total) for tx, total in rows}


class _Sums:
    def __init__(self):
        self.accounts: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self.pending: dict[str, Decimal] = defaultdict(lambda: ZERO)

    def put(self, code: str | None, amount: Decimal, label: str = "Sin cuenta") -> None:
        if code:
            self.accounts[code] += amount
        else:
            self.pending[label] += amount


def _period_amounts(db: Session, client_id: uuid.UUID, s: _Sums, date_from: date | None, date_to: date) -> None:
    """Resultado del período. Lo comprado para inventario no es gasto: está en las cuentas 1.1.03-1.1.07."""
    stocked = _stocked_by_tx(db, client_id, date_from, date_to)
    for tx in db.scalars(select(Transaction).where(Transaction.client_id == client_id, Transaction.archived_at.is_(None),
                                                   *date_filters(Transaction.transaction_date, date_from, date_to))):
        net = D(tx.taxable_amount) + D(tx.exempt_amount)
        if tx.type != "sale":
            s.put(tx.account_code, net - stocked.get(tx.id, ZERO), "Compras sin cuenta" if tx.type == "purchase" else "Gastos sin cuenta")
        elif net < 0 and not tx.account_code:
            s.put("4.1.02", -net)          # nota de crédito: devoluciones y descuentos sobre ventas (naturaleza deudora)
        else:
            s.put(tx.account_code or "4.1.01", net)
    period = date_filters(InventoryMovement.movement_date, date_from, date_to)
    for kind, category, total in db.execute(
            select(InventoryMovement.kind, InventoryItem.category, func.sum(InventoryMovement.total_cost))
            .join(InventoryItem, InventoryItem.id == InventoryMovement.item_id)
            .where(InventoryMovement.client_id == client_id, *period).group_by(InventoryMovement.kind, InventoryItem.category)):
        code = {"sale": "6.1.01", "waste": "6.1.02", "production_out": "5.1.02" if category == "packaging" else "5.1.01"}.get(kind)
        if code:
            s.put(code, -D(total))
    orders = [ProductionOrder.client_id == client_id, *date_filters(ProductionOrder.order_date, date_from, date_to)]
    s.put("5.1.05", sum((scalar_sum(db, col, *orders) for col in (
        ProductionOrder.materials_cost, ProductionOrder.labor_cost, ProductionOrder.overhead_cost)), ZERO))


def _balances(db: Session, client_id: uuid.UUID, s: _Sums, date_from: date | None, date_to: date) -> None:
    s.put("1.1.01", cash_position(db, client_id, None, date_to)["closing_balance"])
    for item in db.scalars(select(InventoryItem).where(InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None))):
        s.put(STOCK_ACCOUNTS[item.category], q2(item.quantity * item.unit_cost))
    credit = outstanding_totals(db, client_id, date_to)
    s.put("1.1.02", credit["receivable"])
    s.put("2.1.01", credit["payable"])
    for asset in db.scalars(select(FixedAsset).where(FixedAsset.client_id == client_id, FixedAsset.archived_at.is_(None),
                                                     FixedAsset.acquisition_date <= date_to)):
        s.put(asset.account_code, D(asset.cost), "Activos fijos sin cuenta")
        s.put("1.2.08", accumulated_at(asset, date_to))
        s.put(None, period_depreciation(asset, date_from, date_to), "Depreciación del período (gasto)")
    base = [Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.transaction_date <= date_to]
    s.put("1.1.10", scalar_sum(db, Transaction.itbis_amount, Transaction.type != "sale", *base))
    s.put("2.1.03", scalar_sum(db, Transaction.itbis_amount, Transaction.type == "sale", *base))
    for model, label in ((Liability, "Pasivos sin cuenta"), (EquityEntry, "Patrimonio sin cuenta")):
        for row in db.scalars(select(model).where(model.client_id == client_id, model.archived_at.is_(None),
                                                  or_(model.effective_date.is_(None), model.effective_date <= date_to))):
            s.put(row.account_code, D(row.amount), label)


def account_summary(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date) -> dict:
    """Importe de cada cuenta en su lado natural. Balance: saldo a `date_to`; resultado: movimiento del período."""
    s = _Sums()
    _period_amounts(db, client_id, s, date_from, date_to)
    _balances(db, client_id, s, date_from, date_to)

    accounts = search(db, client_id, None)
    nature = {a.code: a.nature for a in accounts}
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for code, amount in s.accounts.items():
        if code not in nature:
            s.pending[f"Cuenta {code} (no está en el catálogo)"] += amount
            continue
        totals[code] += amount
        parent = code.rpartition(".")[0]
        while parent:   # una cuenta de naturaleza contraria (provisión, devoluciones…) resta del grupo
            if parent in nature:
                opposite = {nature[code], nature[parent]} == {"debit", "credit"}
                totals[parent] += -amount if opposite else amount
            parent = parent.rpartition(".")[0]
    items = [{"id": a.id, "code": a.code, "name": a.name, "group_key": a.group_key, "group_label": GROUPS[a.group_key], "nature": a.nature,
              "level": level(a.code), "amount": q2(totals[a.code]), "basis": "balance" if a.group_key in BALANCE_GROUPS else "period"}
             for a in accounts]
    return {"items": items, "total": len(items), "period": {"date_from": date_from, "date_to": date_to},
            "unassigned": [{"label": k, "amount": q2(v)} for k, v in s.pending.items() if v],
            "notes": [
                "Activos, pasivos y patrimonio: saldo a la fecha final. Ingresos, costos y gastos: movimiento del período.",
                "Las existencias se valoran con la cantidad y el costo ACTUALES del inventario, no con los históricos.",
                "Cada importe está en el lado natural de su cuenta; los grupos restan las cuentas de naturaleza contraria.",
                "Se calcula de los registros de la aplicación: no sustituye el libro diario ni fuerza el cuadre.",
            ]}


def party_defaults(db: Session, client_id: uuid.UUID, type_: str, rnc: str) -> dict:
    """Lo que se usó la última vez con este proveedor o cliente, para no volver a escribirlo."""
    tx = db.scalar(select(Transaction).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type == type_, Transaction.third_party_rnc == rnc)
        .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc()).limit(1))
    if tx is None:
        return {"found": False}
    last = db.scalars(select(TransactionLine).where(TransactionLine.client_id == client_id, TransactionLine.transaction_id == tx.id)
                      .order_by(TransactionLine.position).limit(20))
    return {"found": True, "transaction_date": tx.transaction_date, "purchase_class": tx.purchase_class, "income_type": tx.income_type,
            "payment_method": tx.payment_method, "account_code": tx.account_code, "concept": tx.concept,
            "items": [{"item_id": x.item_id, "description": x.description, "unit_price": x.unit_price} for x in last]}
