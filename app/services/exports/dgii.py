"""Formatos de envío de datos de la DGII: 606 (compras y gastos), 607 (ventas) y 608 (comprobantes anulados).

Cada formato se genera de dos maneras a partir de los MISMOS registros validados:
- TXT oficial para la Oficina Virtual: primera línea `606|RNC informante|AAAAMM|cantidad`, luego una línea por
  comprobante con los campos en el orden de los instructivos de la DGII, separados por «|», importes con punto
  decimal y dos decimales, fechas AAAAMMDD y los campos opcionales vacíos cuando no aplican.
- Plantilla Excel de control con el diseño de la «RELACIÓN 606» (totales arriba, listas desplegables, observaciones).

Los registros con datos obligatorios incompletos NO entran al TXT: se listan con su motivo para corregirlos.
En el Excel sí aparecen todos, con la columna OBSERVACIONES, porque es la hoja de trabajo.
Recomendación: pasar el primer TXT de cada formato por la «Herramienta de Pre-validación» de la DGII.
"""
import calendar
import io
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import Client, Transaction, VoidedNcf
from app.services.accounting.money import ZERO, date_filters, q2
from app.services.exports import dgii_catalogs as cat

KINDS = ("606", "607", "608")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: str | None) -> str:
    """Neutraliza «inyección de fórmulas» en hojas de cálculo: un texto que empiece por = + - @ se abriría en Excel
    como fórmula. Solo se aplica a TEXTO libre (RNC/NCF/nombres); los importes no pasan por aquí."""
    text = value or ""
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


# ---------------------------------------------------------------- utilidades
def period_of(date_from: date | None, date_to: date | None) -> str | None:
    """AAAAMM si el rango cae completo en un mes calendario (los formatos de la DGII son mensuales)."""
    if not date_from or not date_to or (date_from.year, date_from.month) != (date_to.year, date_to.month):
        return None
    return f"{date_from.year:04d}{date_from.month:02d}"


def month_range(period: str) -> tuple[date, date]:
    year, month = int(period[:4]), int(period[4:])
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _amount(value: Decimal | None, required: bool = False) -> str:
    value = q2(Decimal(value or 0))
    if value == 0 and not required:
        return ""
    return f"{value:.2f}"


def _ymd(value: date | None) -> str:
    return value.strftime("%Y%m%d") if value else ""


def _id_type(rnc: str | None) -> str:
    if not rnc:
        return ""
    return "1" if len(rnc) == 9 else "2"


def _prefix(ncf: str | None) -> str:
    return (ncf or "")[:3].upper()


def _ncf_ok(ncf: str | None) -> bool:
    return bool(ncf) and len(ncf) in (11, 13, 19)


@dataclass
class Record:
    """Un comprobante listo para el formato: sus campos TXT, sus columnas de Excel y sus observaciones."""
    source_id: uuid.UUID
    date: date
    ncf: str | None
    third_party: str | None
    txt: list[str]
    sheet: dict
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 606
def _record_606(tx: Transaction, client_rnc: str) -> Record:
    errors: list[str] = []
    warnings: list[str] = []
    prefix = _prefix(tx.ncf)
    note = prefix in cat.CREDIT_DEBIT_NOTES
    sign = Decimal(-1) if note and (tx.taxable_amount + tx.exempt_amount) < 0 else Decimal(1)

    rnc = tx.third_party_rnc
    if not rnc and prefix in cat.SELF_ISSUED_PURCHASE:
        rnc = client_rnc  # gastos menores y pagos al exterior: se usa el RNC del informante (instructivo 606)
    if not tx.ncf:
        errors.append("Falta el NCF")
    elif not _ncf_ok(tx.ncf):
        errors.append("El NCF debe tener 11, 13 (e-CF) o 19 posiciones")
    if not rnc:
        errors.append("Falta el RNC/cédula del proveedor")
    if not tx.purchase_class:
        errors.append("Falta el tipo de bienes y servicios")
    if not tx.payment_method:
        errors.append("Falta la forma de pago")
    if note and not tx.modified_ncf:
        errors.append("Una nota de crédito/débito debe indicar el NCF modificado")

    billed = q2((tx.taxable_amount + tx.exempt_amount) * sign)
    itbis = q2(tx.itbis_amount * sign)
    if billed < 0 or itbis < 0:
        errors.append("Importes negativos: usa un NCF de nota de crédito (B04/E34) para devoluciones")
    services = q2(tx.services_amount)
    goods = q2(billed - services)

    withholds = tx.itbis_withheld > 0 or tx.isr_withheld > 0
    if withholds and not tx.payment_date:
        errors.append("Con retenciones de ITBIS o ISR, la fecha de pago es obligatoria")
    if tx.isr_withheld > 0 and not tx.isr_withholding_type:
        errors.append("Indica el tipo de retención en ISR")
    if tx.isr_withholding_type and tx.isr_withheld <= 0:
        errors.append("Hay tipo de retención ISR pero el monto retenido es cero")
    if tx.isr_withholding_type and not tx.payment_date:
        errors.append("Con tipo de retención ISR, la fecha de pago es obligatoria")
    if q2(tx.withheld_amount) != q2(tx.itbis_withheld + tx.isr_withheld):
        errors.append("Retención sin clasificar: indica cuánto es de ITBIS y cuánto de ISR")
    if tx.itbis_withheld > itbis > 0 or (itbis == 0 and tx.itbis_withheld > 0):
        warnings.append("El ITBIS retenido supera el ITBIS facturado")
    if tx.payment_date and tx.payment_date < tx.transaction_date:
        warnings.append("La fecha de pago es anterior a la del comprobante")

    to_cost = q2(tx.itbis_to_cost)
    advance = q2(itbis - to_cost)
    txt = [
        rnc or "", _id_type(rnc), tx.purchase_class or "", tx.ncf or "", tx.modified_ncf or "",
        _ymd(tx.transaction_date), _ymd(tx.payment_date),
        _amount(services, True), _amount(goods, True), _amount(billed, True), _amount(itbis, True),
        _amount(tx.itbis_withheld), _amount(tx.itbis_proportional), _amount(to_cost), _amount(advance, True),
        _amount(tx.itbis_perceived), tx.isr_withholding_type or "", _amount(tx.isr_withheld), _amount(tx.isr_perceived),
        _amount(tx.selective_tax), _amount(tx.other_taxes), _amount(tx.legal_tip), tx.payment_method or "",
    ]
    sheet = {
        "rnc": rnc, "name": tx.third_party_name, "purchase_class": tx.purchase_class, "ncf": tx.ncf,
        "modified_ncf": tx.modified_ncf, "date": tx.transaction_date, "payment_date": tx.payment_date,
        "services": services, "goods": goods, "billed": billed, "itbis": itbis, "itbis_withheld": tx.itbis_withheld,
        "itbis_proportional": tx.itbis_proportional, "itbis_to_cost": to_cost, "itbis_advance": advance,
        "itbis_perceived": tx.itbis_perceived, "isr_type": tx.isr_withholding_type, "isr_withheld": tx.isr_withheld,
        "isr_perceived": tx.isr_perceived, "selective_tax": tx.selective_tax, "other_taxes": tx.other_taxes,
        "legal_tip": tx.legal_tip, "payment_method": tx.payment_method,
    }
    return Record(tx.id, tx.transaction_date, tx.ncf, tx.third_party_name, txt, sheet, errors, warnings)


# ---------------------------------------------------------------- 607
def _record_607(tx: Transaction) -> Record:
    errors: list[str] = []
    warnings: list[str] = []
    prefix = _prefix(tx.ncf)
    note = prefix in cat.CREDIT_DEBIT_NOTES
    sign = Decimal(-1) if note and (tx.taxable_amount + tx.exempt_amount) < 0 else Decimal(1)

    if not tx.ncf:
        errors.append("Falta el NCF")
    elif not _ncf_ok(tx.ncf):
        errors.append("El NCF debe tener 11, 13 (e-CF) o 19 posiciones")
    if prefix in cat.CREDIT_FISCAL and not tx.third_party_rnc:
        errors.append("Un comprobante de crédito fiscal debe llevar el RNC/cédula del cliente")
    if not tx.income_type:
        errors.append("Falta el tipo de ingreso")
    if note and not tx.modified_ncf:
        errors.append("Una nota de crédito/débito debe indicar el NCF modificado")
    if (tx.itbis_withheld > 0 or tx.isr_withheld > 0) and not tx.payment_date:
        errors.append("Con retenciones de terceros, la fecha de retención es obligatoria")
    if q2(tx.withheld_amount) != q2(tx.itbis_withheld + tx.isr_withheld):
        errors.append("Retención sin clasificar: indica cuánto es de ITBIS y cuánto de ISR")

    billed = q2((tx.taxable_amount + tx.exempt_amount) * sign)
    itbis = q2(tx.itbis_amount * sign)
    total = q2(tx.total_amount * sign)
    if billed < 0 or itbis < 0:
        errors.append("Importes negativos: usa un NCF de nota de crédito (B04/E34) para devoluciones")
    collected = {name: q2(getattr(tx, name) * sign) for name in cat.COLLECTION_COLUMNS}
    collected_total = q2(sum(collected.values(), ZERO))
    if collected_total == 0:
        errors.append("Falta la forma de cobro")
    elif collected_total != total:
        errors.append(f"Las formas de cobro suman {collected_total:,.2f} y el total de la factura es {total:,.2f}")

    txt = [
        tx.third_party_rnc or "", _id_type(tx.third_party_rnc), tx.ncf or "", tx.modified_ncf or "", tx.income_type or "",
        _ymd(tx.transaction_date), _ymd(tx.payment_date), _amount(billed, True), _amount(itbis, True),
        _amount(tx.itbis_withheld), _amount(tx.itbis_perceived), _amount(tx.isr_withheld), _amount(tx.isr_perceived),
        _amount(tx.selective_tax), _amount(tx.other_taxes), _amount(tx.legal_tip),
        *[_amount(collected[name]) for name in cat.COLLECTION_COLUMNS],
    ]
    sheet = {
        "rnc": tx.third_party_rnc, "name": tx.third_party_name, "ncf": tx.ncf, "modified_ncf": tx.modified_ncf,
        "income_type": tx.income_type, "date": tx.transaction_date, "payment_date": tx.payment_date, "billed": billed,
        "itbis": itbis, "itbis_withheld": tx.itbis_withheld, "itbis_perceived": tx.itbis_perceived,
        "isr_withheld": tx.isr_withheld, "isr_perceived": tx.isr_perceived, "selective_tax": tx.selective_tax,
        "other_taxes": tx.other_taxes, "legal_tip": tx.legal_tip, **collected,
    }
    return Record(tx.id, tx.transaction_date, tx.ncf, tx.third_party_name, txt, sheet, errors, warnings)


# ---------------------------------------------------------------- 608
def _record_608(row: VoidedNcf) -> Record:
    errors = []
    if not _ncf_ok(row.ncf):
        errors.append("El NCF debe tener 11, 13 (e-CF) o 19 posiciones")
    if row.void_type not in cat.VOID_TYPES:
        errors.append("Tipo de anulación no válido")
    txt = [row.ncf, _ymd(row.voucher_date), row.void_type]
    sheet = {"ncf": row.ncf, "date": row.voucher_date, "void_type": row.void_type, "notes": row.notes}
    return Record(row.id, row.voucher_date, row.ncf, None, txt, sheet, errors, [])


# ---------------------------------------------------------------- armado
def _records(db: Session, client: Client, kind: str, date_from: date | None, date_to: date | None) -> list[Record]:
    if kind == "608":
        stmt = select(VoidedNcf).where(VoidedNcf.client_id == client.id, *date_filters(VoidedNcf.voucher_date, date_from, date_to))
        return [_record_608(r) for r in db.scalars(stmt.order_by(VoidedNcf.voucher_date, VoidedNcf.ncf))]
    types = ("purchase", "expense") if kind == "606" else ("sale",)
    stmt = select(Transaction).where(
        Transaction.client_id == client.id, Transaction.archived_at.is_(None), Transaction.type.in_(types),
        *date_filters(Transaction.transaction_date, date_from, date_to),
    ).order_by(Transaction.transaction_date, Transaction.created_at)
    txs = list(db.scalars(stmt))
    return [_record_606(t, client.rnc) for t in txs] if kind == "606" else [_record_607(t) for t in txs]


def _mark_duplicates(records: list[Record], kind: str) -> None:
    seen: dict[tuple, Record] = {}
    for rec in records:
        if not rec.ncf:
            continue
        key = (rec.ncf, rec.txt[0]) if kind == "606" else (rec.ncf,)
        if key in seen:
            rec.errors.append("NCF repetido en el período (la DGII lo rechaza como «ya reportado»)")
        else:
            seen[key] = rec


def _totals(records: list[Record], kind: str) -> dict:
    if kind == "608":
        return {"count": len(records)}
    keys = ("billed", "itbis", "itbis_withheld", "isr_withheld") + (("itbis_advance",) if kind == "606" else ())
    out = {k: q2(sum((Decimal(r.sheet.get(k) or 0) for r in records), ZERO)) for k in keys}
    out["count"] = len(records)
    return out


def build_export(db: Session, client: Client, kind: str, date_from: date | None, date_to: date | None) -> dict:
    if kind not in KINDS:
        raise ValidationFailed("kind", "Formato no válido.")
    records = _records(db, client, kind, date_from, date_to)
    _mark_duplicates(records, kind)
    included = [r for r in records if not r.errors]
    omitted = [r for r in records if r.errors]
    period = period_of(date_from, date_to)
    limit = cat.MAX_RECORDS[kind]
    notes = []
    if period is None:
        notes.append("El TXT de la DGII es mensual: elige un solo mes en el período para descargarlo.")
    if len(included) > limit:
        notes.append(f"La DGII admite hasta {limit:,} registros por archivo en el {kind}.")
    return {
        "kind": kind, "official": True, "period": period, "client_rnc": client.rnc,
        "rows_included": len(included), "rows_omitted": len(omitted),
        "issues": [{"source_id": r.source_id, "ncf": r.ncf, "third_party_name": r.third_party, "transaction_date": r.date,
                    "reason": "; ".join(r.errors)} for r in omitted],
        "warnings": [{"source_id": r.source_id, "ncf": r.ncf, "third_party_name": r.third_party, "transaction_date": r.date,
                      "reason": "; ".join(r.warnings)} for r in records if r.warnings],
        "totals_included": _totals(included, kind), "totals_omitted": _totals(omitted, kind),
        "txt_ready": period is not None and 0 < len(included) <= limit,
        "notes": notes,
        "_records": records,
    }


def txt_filename(kind: str, client_rnc: str, period: str) -> str:
    return f"DGII_F_{kind}_{client_rnc}_{period}.TXT"


def to_txt_bytes(kind: str, client_rnc: str, period: str | None, records: list[Record]) -> bytes:
    if period is None:
        raise ValidationFailed("date_from", "El TXT de la DGII es mensual: elige un solo mes.")
    rows = [r for r in records if not r.errors]
    if not rows:
        raise ValidationFailed("kind", "No hay comprobantes válidos para generar el archivo.")
    if len(rows) > cat.MAX_RECORDS[kind]:
        raise ValidationFailed("kind", f"La DGII admite hasta {cat.MAX_RECORDS[kind]:,} registros por archivo.")
    lines = [f"{kind}|{client_rnc}|{period}|{len(rows)}"]
    lines += ["|".join(r.txt) for r in rows]
    return ("\r\n".join(lines) + "\r\n").encode("ascii", errors="replace")


# ---------------------------------------------------------------- plantilla Excel
from app.services.exports import dgii_excel  # noqa: E402  (evita un ciclo: dgii_excel usa Record)


def to_xlsx_bytes(kind: str, client: Client, period: str | None, records: list[Record]) -> bytes:
    return dgii_excel.build_workbook(kind, client, period, records)


def xlsx_filename(kind: str, client_rnc: str, period: str | None, date_from: date | None, date_to: date | None) -> str:
    span = period or f"{date_from or 'inicio'}_{date_to}"
    return f"Control_{kind}_{client_rnc}_{span}.xlsx"


__all__ = ["KINDS", "Record", "build_export", "io", "month_range", "period_of", "safe_cell", "to_txt_bytes",
           "to_xlsx_bytes", "txt_filename", "xlsx_filename"]
