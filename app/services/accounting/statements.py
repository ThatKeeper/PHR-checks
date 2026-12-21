"""Estado de resultados y balance general. Cada partida trae su fórmula y su origen.

Principios (PRD §4.7): no se fuerza el cuadre con una cuenta de efectivo ficticia; si no cuadra,
se informa el descuadre. Lo comprado para inventario no es gasto hasta que se vende: el kardex da el costo de ventas.
Sin artículos vinculados a compras y ventas, las compras completas son costo del período (como hasta la v1.6).
"""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EquityEntry, FixedAsset, InventoryItem, Liability, Transaction
from app.services.accounting.cashflow import cash_position
from app.services.accounting.depreciation import accumulated_at, period_depreciation
from app.services.accounting.money import ZERO, D, date_filters, q2, scalar_sum
from app.services.stock import result_effects


def _line(key: str, label: str, amount: Decimal, formula: str, kind: str = "derived") -> dict:
    return {"key": key, "label": label, "amount": q2(amount), "formula": formula, "kind": kind}


def _net_sales(db, client_id, type_, date_from, date_to) -> Decimal:
    where = [Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type == type_,
             *date_filters(Transaction.transaction_date, date_from, date_to)]
    return scalar_sum(db, Transaction.taxable_amount, *where) + scalar_sum(db, Transaction.exempt_amount, *where)


net_amount = _net_sales  # base imponible + exento de un tipo de operación en un período


def _assets(db: Session, client_id: uuid.UUID) -> list[FixedAsset]:
    return list(db.scalars(select(FixedAsset).where(FixedAsset.client_id == client_id, FixedAsset.archived_at.is_(None))))


def income_statement(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date) -> dict:
    revenue = _net_sales(db, client_id, "sale", date_from, date_to)
    purchases = _net_sales(db, client_id, "purchase", date_from, date_to)
    expenses = _net_sales(db, client_id, "expense", date_from, date_to)
    depreciation = sum((period_depreciation(a, date_from, date_to) for a in _assets(db, client_id) if a.acquisition_date <= date_to), ZERO)
    stock = result_effects(db, client_id, date_from, date_to)
    profit = revenue - purchases - expenses - depreciation + stock["net"]
    basis = "base imponible + monto exento, sin ITBIS"
    # Las líneas del inventario solo aparecen cuando hay movimientos: importe positivo = suma a la utilidad
    inventory_lines = [_line(key, label, amount, formula) for key, label, amount, formula in (
        ("inventory_capitalized", "Compras llevadas a inventario", stock["capitalized"], "+ Σ compras de artículos: no son gasto hasta que se venden"),
        ("production_absorbed", "Costos absorbidos por la producción", stock["absorbed"], "+ Σ mano de obra y costos indirectos trasladados a producto terminado"),
        ("cost_of_sales", "Costo de ventas", -stock["cogs"], "− Σ existencia vendida × costo promedio (kardex)"),
        ("inventory_waste", "Mermas de inventario", -stock["waste"], "− Σ mermas registradas × costo promedio"),
    ) if amount]
    return {
        "lines": [
            _line("revenue", "Ingresos por ventas", revenue, f"Σ ventas del período ({basis})", "recorded"),
            _line("purchases", "Compras", purchases, f"Σ compras del período ({basis})", "recorded"),
            _line("expenses", "Gastos", expenses, f"Σ gastos del período ({basis})", "recorded"),
            _line("depreciation", "Depreciación del período", depreciation, "Σ depreciación en línea recta de los activos fijos en el período"),
            *inventory_lines,
            _line("profit_before_tax", "Utilidad antes de impuesto sobre la renta", profit,
                  "Ingresos − Compras − Gastos − Depreciación" + (" ± efectos del inventario" if inventory_lines else "")),
        ],
        "profit_before_tax": q2(profit),
        "notes": [
            "Las compras vinculadas a artículos entran al inventario y pasan a costo de ventas al venderse; las demás son costo del período.",
            "No incluye impuesto sobre la renta; ver el estimado en la sección Impuestos DGII.",
        ],
    }


def balance_sheet(db: Session, client_id: uuid.UUID, as_of: date) -> dict:
    cash = cash_position(db, client_id, None, as_of)["closing_balance"]
    inventory = sum((q2(i.quantity * i.unit_cost) for i in db.scalars(
        select(InventoryItem).where(InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None)))), ZERO)
    fixed_net = sum((q2(a.cost - accumulated_at(a, as_of)) for a in _assets(db, client_id) if a.acquisition_date <= as_of), ZERO)
    total_assets = cash + inventory + fixed_net

    def dated(model):
        from sqlalchemy import or_
        return [model.client_id == client_id, model.archived_at.is_(None), or_(model.effective_date.is_(None), model.effective_date <= as_of)]

    liabilities = scalar_sum(db, Liability.amount, *dated(Liability))
    equity_entries = scalar_sum(db, EquityEntry.amount, *dated(EquityEntry))
    accumulated_profit = (
        _net_sales(db, client_id, "sale", None, as_of) - _net_sales(db, client_id, "purchase", None, as_of)
        - _net_sales(db, client_id, "expense", None, as_of)
        - sum((accumulated_at(a, as_of) for a in _assets(db, client_id) if a.acquisition_date <= as_of), ZERO)
        + result_effects(db, client_id, None, as_of)["net"]
    )
    total_equity = equity_entries + accumulated_profit
    difference = q2(total_assets - (liabilities + total_equity))
    return {
        "as_of": as_of,
        "assets": [
            _line("cash", "Efectivo según movimientos registrados", cash,
                  "Σ entradas − Σ salidas de caja hasta la fecha. Solo movimientos reales, sin cuenta de cuadre.", "recorded"),
            _line("inventory", "Inventario", inventory, "Σ existencia × costo unitario (valores ACTUALES, no históricos)", "recorded"),
            _line("fixed_assets_net", "Activos fijos netos", fixed_net, "Σ (costo − depreciación acumulada) de activos adquiridos hasta la fecha"),
        ],
        "total_assets": q2(total_assets),
        "liabilities": [_line("liabilities", "Pasivos", liabilities, "Σ pasivos con fecha vigente hasta la fecha (o sin fecha)", "recorded")],
        "total_liabilities": q2(liabilities),
        "equity": [
            _line("equity_entries", "Partidas de patrimonio", equity_entries, "Σ partidas de patrimonio vigentes hasta la fecha (o sin fecha)", "recorded"),
            _line("accumulated_profit", "Resultado acumulado", accumulated_profit,
                  "Σ ventas − compras − gastos − depreciación acumulada ± efectos del inventario, desde el inicio de los registros hasta la fecha"),
        ],
        "total_equity": q2(total_equity),
        "difference": difference,
        "balanced": difference == 0,
        "notes": [
            "El balance NO se fuerza a cuadrar: si hay diferencia se muestra como descuadre.",
            "El efectivo proviene solo de movimientos de caja registrados; compras y ventas no generan caja automáticamente.",
        ],
    }


def financial_statements(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date) -> dict:
    return {
        "generated_at": datetime.now(timezone.utc),
        "period": {"date_from": date_from, "date_to": date_to},
        "income_statement": income_statement(db, client_id, date_from, date_to),
        "balance_sheet": balance_sheet(db, client_id, date_to),
    }
