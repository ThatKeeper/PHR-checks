"""Agregaciones del dashboard. Reutiliza los servicios contables: no hay fórmulas duplicadas."""
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, CashMovement, Document, DocumentTransaction, FixedAsset, InventoryItem, InventoryMovement, Transaction
from app.services.accounting.cashflow import cash_position
from app.services.accounting.depreciation import period_depreciation
from app.services.accounting.money import ZERO, D, q2
from app.services.accounting.statements import balance_sheet, income_statement, net_amount
from app.services.dashboard.periods import bucket_key, buckets, previous_period
from app.services.settings import get_tax_settings
from app.services.stock import result_effects

TOP_EXPENSE_PARTIES = 6
TOP_CUSTOMERS = 10
ANONYMOUS = {"consumidor final", "consumidores finales", "cliente final", "cliente contado", "contado"}


def _active_assets(db, client_id):
    return list(db.scalars(select(FixedAsset).where(FixedAsset.client_id == client_id, FixedAsset.archived_at.is_(None))))


def _change(value: Decimal | None, previous: Decimal | None) -> str | None:
    if value is None or previous is None or previous == 0:
        return None
    return str(((value - previous) / abs(previous) * 100).quantize(Decimal("0.1")))


def _kpis(db: Session, client_id: uuid.UUID, start: date, end: date) -> dict:
    sales = net_amount(db, client_id, "sale", start, end)
    purchases = net_amount(db, client_id, "purchase", start, end)
    expenses = net_amount(db, client_id, "expense", start, end)
    base = [Transaction.client_id == client_id, Transaction.archived_at.is_(None),
            Transaction.transaction_date >= start, Transaction.transaction_date <= end]
    billed = D(db.scalar(select(func.sum(Transaction.itbis_amount)).where(Transaction.type == "sale", *base)))
    advanced = D(db.scalar(select(func.sum(Transaction.itbis_amount)).where(Transaction.type.in_(("purchase", "expense")), *base)))
    profit = income_statement(db, client_id, start, end)["profit_before_tax"]
    return {
        "sales": sales, "purchases": purchases, "expenses": expenses, "profit": profit,
        "margin_pct": (profit / sales * 100).quantize(Decimal("0.1")) if sales else None,
        "itbis_balance": billed - advanced,
        "cash_balance": cash_position(db, client_id, start, end)["closing_balance"],
    }


def _kpi_block(db, client_id, start, end) -> dict:
    current = _kpis(db, client_id, start, end)
    prev_range = previous_period(start, end)
    previous = _kpis(db, client_id, *prev_range) if prev_range else None
    block = {}
    for key, value in current.items():
        prev = previous[key] if previous else None
        entry = {"value": value, "previous": prev}
        if key == "margin_pct":  # variación en puntos porcentuales
            entry.update(change=str(value - prev) if value is not None and prev is not None else None, change_kind="pts")
        else:
            entry.update(change=_change(value, prev), change_kind="pct")
        block[key] = entry
    inventory = sum((q2(i.quantity * i.unit_cost) for i in db.scalars(
        select(InventoryItem).where(InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None)))), ZERO)
    block["inventory_value"] = {"value": inventory, "previous": None, "change": None, "change_kind": "pct"}
    return {"kpis": block, "previous_period": {"date_from": prev_range[0], "date_to": prev_range[1]} if prev_range else None}


def _first_activity(db, client_id) -> date | None:
    dates = [
        db.scalar(select(func.min(Transaction.transaction_date)).where(Transaction.client_id == client_id, Transaction.archived_at.is_(None))),
        db.scalar(select(func.min(CashMovement.movement_date)).where(CashMovement.client_id == client_id, CashMovement.archived_at.is_(None))),
    ]
    dates = [d for d in dates if d]
    return min(dates) if dates else None


def _monthly_series(db, client_id, start, end, granularity, cells) -> list[dict]:
    rows = db.execute(select(
        Transaction.transaction_date, Transaction.type, Transaction.taxable_amount, Transaction.exempt_amount, Transaction.itbis_amount,
    ).where(Transaction.client_id == client_id, Transaction.archived_at.is_(None),
            Transaction.transaction_date >= start, Transaction.transaction_date <= end)).all()
    acc = defaultdict(lambda: defaultdict(lambda: ZERO))
    for d, type_, taxable, exempt, itbis in rows:
        key = bucket_key(d, granularity)
        acc[key][type_] += D(taxable) + D(exempt)
        acc[key]["itbis_billed" if type_ == "sale" else "itbis_advanced"] += D(itbis)
    assets = _active_assets(db, client_id)
    has_stock = db.scalar(select(InventoryMovement.id).where(InventoryMovement.client_id == client_id).limit(1)) is not None
    out = []
    for cell in cells:
        a = acc[cell["key"]]
        depreciation = sum((period_depreciation(x, cell["from"], cell["to"]) for x in assets if x.acquisition_date <= cell["to"]), ZERO)
        profit = a["sale"] - a["purchase"] - a["expense"] - depreciation + (result_effects(db, client_id, cell["from"], cell["to"])["net"] if has_stock else ZERO)
        out.append({
            "key": cell["key"], "sales": a["sale"], "purchases": a["purchase"], "expenses": a["expense"],
            "depreciation": depreciation, "profit": profit,
            "margin_pct": (profit / a["sale"] * 100).quantize(Decimal("0.1")) if a["sale"] else None,
            "itbis_billed": a["itbis_billed"], "itbis_advanced": a["itbis_advanced"],
        })
    return out


def _cash_series(db, client_id, start, end, granularity, cells) -> list[dict]:
    rows = db.execute(select(CashMovement.movement_date, CashMovement.direction, CashMovement.amount).where(
        CashMovement.client_id == client_id, CashMovement.archived_at.is_(None),
        CashMovement.movement_date >= start, CashMovement.movement_date <= end)).all()
    acc = defaultdict(lambda: {"inflow": ZERO, "outflow": ZERO})
    for d, direction, amount in rows:
        acc[bucket_key(d, granularity)][direction] += D(amount)
    balance = cash_position(db, client_id, start, end)["opening_balance"]
    out = []
    for cell in cells:
        a = acc[cell["key"]]
        balance = balance + a["inflow"] - a["outflow"]
        out.append({"key": cell["key"], "inflows": a["inflow"], "outflows": a["outflow"], "closing_balance": balance})
    return out


def _expense_distribution(db, client_id, start, end) -> list[dict]:
    """Los gastos no tienen categoría en el modelo: se agrupan por proveedor o beneficiario (no se inventan categorías)."""
    rows = db.execute(select(Transaction.third_party_name, Transaction.taxable_amount, Transaction.exempt_amount).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type == "expense",
        Transaction.transaction_date >= start, Transaction.transaction_date <= end)).all()
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for name, taxable, exempt in rows:
        totals[name] += D(taxable) + D(exempt)
    ranked = sorted(((n, a) for n, a in totals.items() if a > 0), key=lambda x: x[1], reverse=True)
    top, rest = ranked[:TOP_EXPENSE_PARTIES], ranked[TOP_EXPENSE_PARTIES:]
    out = [{"name": n, "amount": a} for n, a in top]
    if rest:
        out.append({"name": "Otros", "amount": sum((a for _, a in rest), ZERO)})
    return out


def _top_customers(db, client_id, start, end) -> list[dict]:
    """Los que más compraron en el período: ventas sin ITBIS menos sus notas de crédito. Se agrupan por RNC; sin RNC,
    por nombre (y se unen al RNC si ese nombre solo tiene uno). «Consumidor final» no es un cliente: no compite."""
    rows = db.execute(select(Transaction.third_party_rnc, Transaction.third_party_name, Transaction.taxable_amount, Transaction.exempt_amount).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type == "sale",
        Transaction.transaction_date >= start, Transaction.transaction_date <= end).order_by(Transaction.transaction_date, Transaction.created_at)).all()
    fold = lambda name: " ".join(name.split()).casefold()      # noqa: E731
    known = defaultdict(set)
    for rnc, name, *_ in rows:
        if rnc:
            known[fold(name)].add(rnc)
    groups: dict[str, dict] = {}
    total = ZERO
    for rnc, name, taxable, exempt in rows:
        amount = D(taxable) + D(exempt)
        total += amount
        key = fold(name)
        if not rnc and key in ANONYMOUS:
            continue
        rnc = rnc or (next(iter(known[key])) if len(known[key]) == 1 else None)
        group = groups.setdefault(rnc or key, {"rnc": rnc, "amount": ZERO, "invoices": 0})
        group["name"] = name      # el nombre más reciente
        group["amount"] += amount
        group["invoices"] += amount > 0
    ranked = sorted((g for g in groups.values() if g["amount"] > 0), key=lambda g: (-g["amount"], g["name"]))[:TOP_CUSTOMERS]
    return [{**g, "share_pct": (g["amount"] / total * 100).quantize(Decimal("0.1")) if total > 0 else None} for g in ranked]


def _year_comparison(db, client_id, year: int) -> dict:
    rows = db.execute(select(Transaction.transaction_date, Transaction.type, Transaction.taxable_amount, Transaction.exempt_amount).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None),
        Transaction.transaction_date >= date(year - 1, 1, 1), Transaction.transaction_date <= date(year, 12, 31))).all()
    series = {t: {"current": [ZERO] * 12, "previous": [ZERO] * 12} for t in ("sale", "purchase", "expense")}
    for d, type_, taxable, exempt in rows:
        series[type_]["current" if d.year == year else "previous"][d.month - 1] += D(taxable) + D(exempt)
    return {"year": year, "previous_year": year - 1,
            "sales": series["sale"], "purchases": series["purchase"], "expenses": series["expense"]}


def _alerts(db, client_id, start, end, profit) -> list[dict]:
    alerts = []
    missing = db.scalar(select(func.count()).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.ncf.is_(None),
        Transaction.transaction_date >= start, Transaction.transaction_date <= end)) or 0
    if missing:
        alerts.append({"code": "missing_ncf", "level": "warning", "count": int(missing), "link": "#/impuestos",
                       "message": f"{missing} comprobante(s) del período sin NCF: se omitirán en las exportaciones 606/607."})
    balance = balance_sheet(db, client_id, end)
    if not balance["balanced"]:
        alerts.append({"code": "balance_gap", "level": "warning", "amount": balance["difference"], "link": "#/finanzas/estados-financieros",
                       "message": "El balance general no cuadra. Revisa los registros: la diferencia no se ajusta automáticamente."})
    if profit > 0 and get_tax_settings(db)["isr_rate"] is None:
        alerts.append({"code": "isr_rate_missing", "level": "info", "link": "#/configuracion",
                       "message": "Hay utilidad en el período, pero no has configurado la tasa de ISR estimado."})
    low = db.scalar(select(func.count()).select_from(InventoryItem).where(
        InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None), InventoryItem.min_stock > 0,
        InventoryItem.quantity <= InventoryItem.min_stock)) or 0
    if low:
        alerts.append({"code": "low_stock", "level": "warning", "count": int(low), "link": "#/contabilidad/inventario",
                       "message": f"{low} artículo(s) en o por debajo de su existencia mínima."})
    pending = db.scalar(select(func.count()).select_from(Document).where(
        Document.client_id == client_id, Document.archived_at.is_(None), Document.classification_status != "classified")) or 0
    unlinked = db.scalar(select(func.count()).select_from(Document).where(
        Document.client_id == client_id, Document.archived_at.is_(None),
        ~select(DocumentTransaction.document_id).where(DocumentTransaction.document_id == Document.id).exists())) or 0
    if pending:
        alerts.append({"code": "documents_unclassified", "level": "warning", "count": int(pending), "link": "#/documentos/archivo",
                       "message": f"{pending} documento(s) pendientes de clasificar."})
    if unlinked:
        alerts.append({"code": "documents_unlinked", "level": "info", "count": int(unlinked), "link": "#/documentos/archivo",
                       "message": f"{unlinked} documento(s) sin asociar a una transacción."})
    return alerts


def _has_data(db, client_id) -> bool:
    for model in (Transaction, CashMovement, InventoryItem, FixedAsset, Document):
        if db.scalar(select(func.count()).select_from(model).where(model.client_id == client_id, model.archived_at.is_(None))):
            return True
    return False


def build_dashboard(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date | None) -> dict:
    end = date_to or date.today()
    start = date_from or _first_activity(db, client_id) or date(end.year, 1, 1)
    if start > end:
        start = end
    granularity, cells = buckets(start, end)
    kpis = _kpi_block(db, client_id, start, end)

    recent_activity = [{"action": l.action, "entity_type": l.entity_type, "created_at": l.created_at} for l in db.scalars(
        select(AuditLog).where(AuditLog.client_id == client_id).order_by(AuditLog.created_at.desc()).limit(8))]
    recent_documents = [{"id": d.id, "original_filename": d.original_filename, "uploaded_at": d.uploaded_at,
                         "classification_status": d.classification_status} for d in db.scalars(
        select(Document).where(Document.client_id == client_id, Document.archived_at.is_(None)).order_by(Document.uploaded_at.desc()).limit(5))]
    return {
        "has_data": _has_data(db, client_id),
        "period": {"date_from": start, "date_to": end, "granularity": granularity},
        **kpis,
        "keys": [c["key"] for c in cells],
        "monthly": _monthly_series(db, client_id, start, end, granularity, cells),
        "cash": _cash_series(db, client_id, start, end, granularity, cells),
        "expense_distribution": _expense_distribution(db, client_id, start, end),
        "top_customers": _top_customers(db, client_id, start, end),
        "year_comparison": _year_comparison(db, client_id, end.year),
        "alerts": _alerts(db, client_id, start, end, kpis["kpis"]["profit"]["value"]),
        "recent_documents": recent_documents,
        "recent_activity": recent_activity,
        "notes": [
            "La utilidad incluye la depreciación del período; las compras se tratan como costo.",
            "Los gastos se agrupan por proveedor o beneficiario porque no tienen categoría.",
            "El valor del inventario es el actual, no histórico, y no se compara con el período anterior.",
        ],
    }
