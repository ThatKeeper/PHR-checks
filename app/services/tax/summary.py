"""Resumen fiscal. Estimaciones referenciales: deben ser revisadas por un profesional."""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.accounting.money import ZERO, date_filters, q2, scalar_sum
from app.services.accounting.statements import income_statement
from app.services.ledger.accounts import non_deductible
from app.services.settings import get_tax_settings


def tax_summary(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date) -> dict:
    base = [Transaction.client_id == client_id, Transaction.archived_at.is_(None),
            *date_filters(Transaction.transaction_date, date_from, date_to)]
    billed = scalar_sum(db, Transaction.itbis_amount, Transaction.type == "sale", *base)
    advanced = scalar_sum(db, Transaction.itbis_amount, Transaction.type.in_(("purchase", "expense")), *base)
    balance = billed - advanced

    counts = {}
    for type_ in ("sale", "purchase", "expense"):
        total, with_ncf = db.execute(
            select(func.count(), func.count(Transaction.ncf)).where(Transaction.type == type_, *base)).one()
        counts[type_] = {"vouchers": int(total), "with_ncf": int(with_ncf), "missing_ncf": int(total) - int(with_ncf)}

    profit = income_statement(db, client_id, date_from, date_to)["profit_before_tax"]
    isr_rate = get_tax_settings(db)["isr_rate"]
    added_back = non_deductible(db, client_id, date_from, date_to)
    isr = q2(max(profit + added_back, ZERO) * isr_rate / Decimal(100)) if isr_rate is not None else None
    return {
        "period": {"date_from": date_from, "date_to": date_to},
        "itbis_billed": billed,
        "itbis_advanced": advanced,
        "itbis_balance": balance,
        "itbis_balance_kind": "payable" if balance > 0 else ("in_favor" if balance < 0 else "zero"),
        "vouchers": counts,
        "profit_before_tax": profit,
        "non_deductible": added_back,
        "taxable_income": profit + added_back,
        "isr_rate": isr_rate,
        "isr_estimated": isr,
        "notes": [
            "ITBIS adelantado = ITBIS de compras y gastos. ITBIS por pagar = facturado − adelantado (negativo = saldo a favor).",
            "El ISR estimado = (utilidad antes de impuesto + gastos no deducibles de la cuenta 7.1.04) × tasa configurada. No se asume una tasa: defínela en Configuración según el régimen.",
            "Cifras referenciales. No constituyen una declaración ni asesoría fiscal.",
        ],
    }
