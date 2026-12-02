"""Exportación PRELIMINAR de los formatos 606 (compras y gastos) y 607 (ventas).

NO es el formato oficial de la DGII: no está validado contra la especificación vigente y faltan campos
oficiales que la aplicación aún no captura. El archivo se rotula como preliminar y se informan las
filas omitidas por datos obligatorios ausentes.
"""
import csv
import io
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.accounting.money import ZERO, date_filters, q2

HEADERS = [
    "RNC/Cédula", "NCF", "Fecha comprobante (AAAAMMDD)", "Monto facturado (sin ITBIS)",
    "ITBIS facturado", "Monto retenido", "Monto total",
]
MISSING_OFFICIAL_FIELDS = {
    "606": ["Tipo de identificación", "Tipo de bienes y servicios comprados", "NCF modificado", "Fecha de pago", "Forma de pago", "Retenciones de ITBIS/ISR por tipo"],
    "607": ["Tipo de identificación", "Tipo de ingreso", "NCF modificado", "Retenciones de ITBIS/ISR por tipo", "Montos por forma de cobro"],
}


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: str | None) -> str:
    """Neutraliza «inyección de fórmulas» en hojas de cálculo: un texto que empiece por = + - @ se abriría en Excel
    como fórmula. Solo se aplica a TEXTO libre (RNC/NCF); los importes (que pueden ser negativos) no pasan por aquí."""
    text = value or ""
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _totals(transactions: list[Transaction]) -> dict:
    """Totales de las filas (mismas columnas que el CSV), para conciliar contra el resumen de impuestos."""
    return {
        "billed_without_itbis": q2(sum((t.taxable_amount + t.exempt_amount for t in transactions), ZERO)),
        "itbis": q2(sum((t.itbis_amount for t in transactions), ZERO)),
        "withheld": q2(sum((t.withheld_amount for t in transactions), ZERO)),
        "total": q2(sum((t.total_amount for t in transactions), ZERO)),
    }


def _rows(db: Session, client_id: uuid.UUID, kind: str, date_from: date | None, date_to: date | None):
    types = ("purchase", "expense") if kind == "606" else ("sale",)
    stmt = select(Transaction).where(
        Transaction.client_id == client_id, Transaction.archived_at.is_(None), Transaction.type.in_(types),
        *date_filters(Transaction.transaction_date, date_from, date_to),
    ).order_by(Transaction.transaction_date, Transaction.created_at)
    return list(db.scalars(stmt))


def build_export(db: Session, client_id: uuid.UUID, kind: str, date_from: date | None, date_to: date | None) -> dict:
    included, omitted, issues = [], [], []
    for tx in _rows(db, client_id, kind, date_from, date_to):
        reasons = []
        if not tx.ncf:
            reasons.append("Falta el NCF")
        if kind == "606" and not tx.third_party_rnc:
            reasons.append("Falta el RNC/cédula del proveedor")
        if reasons:
            issues.append({"transaction_id": tx.id, "ncf": tx.ncf, "third_party_name": tx.third_party_name,
                           "transaction_date": tx.transaction_date, "reason": "; ".join(reasons)})
            omitted.append(tx)
        else:
            included.append(tx)
    return {
        "kind": kind, "official": False, "rows_included": len(included), "rows_omitted": len(issues),
        "issues": issues, "totals_included": _totals(included), "totals_omitted": _totals(omitted),
        "missing_official_fields": MISSING_OFFICIAL_FIELDS[kind],
        "warning": "Exportación PRELIMINAR: no está validada con la especificación vigente de la DGII ni es un archivo listo para presentar.",
        "_transactions": included,
    }


def to_csv_bytes(transactions: list[Transaction]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(HEADERS)
    for tx in transactions:
        writer.writerow([
            safe_cell(tx.third_party_rnc), safe_cell(tx.ncf), tx.transaction_date.strftime("%Y%m%d"),
            f"{tx.taxable_amount + tx.exempt_amount:.2f}", f"{tx.itbis_amount:.2f}", f"{tx.withheld_amount:.2f}", f"{tx.total_amount:.2f}",
        ])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")  # BOM para que Excel lea bien los acentos
