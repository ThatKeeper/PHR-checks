"""Ventas, compras y gastos: cálculo de valores derivados, duplicados de NCF y listados con totales."""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, object_session

from app.core.errors import ValidationFailed
from app.models import Client, DocumentTransaction, Transaction, TransactionLine
from app.repositories import TransactionRepository
from app.services.accounting.money import D, date_filters, q2
from app.services.exports import dgii_catalogs as cat
from app.services.validators import blank_to_none, normalize_ncf, normalize_rnc

DGII_AMOUNTS = (
    "services_amount", "itbis_withheld", "itbis_proportional", "itbis_to_cost", "itbis_perceived", "isr_withheld",
    "isr_perceived", "selective_tax", "other_taxes", "legal_tip", *cat.COLLECTION_COLUMNS,
)
DGII_CODES = ("purchase_class", "income_type", "payment_method", "isr_withholding_type")
NO_PARTY = "Sin proveedor"
EXTRA_TAXES = ("selective_tax", "other_taxes", "legal_tip")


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


def normalize_fields(data: dict, *, creating: bool = False, type_: str | None = None) -> dict:
    out = dict(data)
    if "ncf" in out:
        out["ncf"] = normalize_ncf(out["ncf"])
    if "modified_ncf" in out:
        out["modified_ncf"] = normalize_ncf(out["modified_ncf"], "modified_ncf")
    for code in DGII_CODES:
        if code in out:
            out[code] = blank_to_none(out[code])
    if creating:  # en el alta, un importe DGII no indicado vale 0
        for name in DGII_AMOUNTS:
            if out.get(name) is None:
                out[name] = Decimal("0.00")
    if "third_party_rnc" in out:
        value = blank_to_none(out["third_party_rnc"])
        out["third_party_rnc"] = normalize_rnc(value, "third_party_rnc") if value else None
    for name in ("notes", "concept"):
        if name in out:
            out[name] = blank_to_none(out[name])
    if creating or "third_party_name" in out:
        name = blank_to_none(out.get("third_party_name"))
        if name is None and out.get("type", type_) == "expense":
            name = NO_PARTY      # un gasto escrito a mano (peaje, propina…) puede no tener proveedor
        if name is None:
            raise ValidationFailed("third_party_name", "Este campo es obligatorio.")
        out["third_party_name"] = name
    return out


def _check_codes(type_: str, merged: dict) -> None:
    """Códigos de los catálogos oficiales según el tipo de registro."""
    sale = type_ == "sale"
    rules = {
        "purchase_class": None if sale else cat.PURCHASE_CLASSES,
        "income_type": cat.INCOME_TYPES if sale else None,
        "payment_method": cat.SALE_PAYMENT_METHODS if sale else cat.PURCHASE_PAYMENT_METHODS,
        "isr_withholding_type": None if sale else cat.ISR_WITHHOLDING_TYPES,
    }
    for field, catalog in rules.items():
        value = merged.get(field)
        if value is None:
            continue
        if catalog is None:
            raise ValidationFailed(field, "Este dato no aplica a este tipo de registro.")
        if value not in catalog:
            raise ValidationFailed(field, "Código no válido según el catálogo de la DGII.")


def build_stored_fields(*, data: dict, default_rate: Decimal, current: Transaction | None = None) -> dict:
    """Combina lo recibido con el registro actual (si existe) y devuelve los campos a guardar.

    Además del ITBIS y el total (base + exento + ITBIS + ISC + otros impuestos + propina) deriva:
    - Monto retenido = ITBIS retenido + ISR retenido, cuando se indica alguno de los dos (los registros anteriores a la
      v1.6 conservan su monto retenido sin clasificar hasta que se edite).
    - Ventas: si la forma de cobro no es «Mixto», todo el total va a esa forma de cobro (campos 17-23 del 607).
    """
    type_ = data.get("type") or (current.type if current else None)
    merged = {
        "taxable_amount": current.taxable_amount if current else None,
        "itbis_treatment": treatment_of(current) if current else "rate",
        "itbis_rate": current.itbis_rate if current else None,
        "itbis_amount": current.itbis_amount if current else None,
        "exempt_amount": current.exempt_amount if current else Decimal("0.00"),
        **{name: getattr(current, name) if current else Decimal("0.00") for name in DGII_AMOUNTS},
        **{name: getattr(current, name) if current else None for name in DGII_CODES},
    }
    merged.update({k: v for k, v in data.items() if k in merged})
    _check_codes(type_, merged)
    derived = derive_amounts(
        taxable=merged["taxable_amount"], treatment=merged["itbis_treatment"], rate=merged["itbis_rate"],
        manual_itbis=merged["itbis_amount"] if merged["itbis_treatment"] == "manual" else None,
        exempt=merged["exempt_amount"], default_rate=default_rate,
    )
    extras = sum((D(merged[name]) for name in EXTRA_TAXES), Decimal("0.00"))
    derived["total_amount"] = q2(derived["total_amount"] + extras)
    billed = q2(D(merged["taxable_amount"]) + D(merged["exempt_amount"]))
    if D(merged["services_amount"]) > max(billed, Decimal("0.00")):
        raise ValidationFailed("services_amount", "La parte de servicios no puede superar el monto facturado sin ITBIS.")
    if D(merged["itbis_to_cost"]) > max(derived["itbis_amount"], Decimal("0.00")):
        raise ValidationFailed("itbis_to_cost", "El ITBIS llevado al costo no puede superar el ITBIS facturado.")

    stored = {k: v for k, v in data.items() if k != "itbis_treatment"}
    stored.update({"taxable_amount": merged["taxable_amount"], "exempt_amount": merged["exempt_amount"], **derived})
    if "itbis_withheld" in data or "isr_withheld" in data:
        stored["withheld_amount"] = q2(D(merged["itbis_withheld"]) + D(merged["isr_withheld"]))

    if type_ == "sale" and merged["payment_method"] and merged["payment_method"] != "08":
        column = cat.SALE_COLLECTION_FIELDS[merged["payment_method"]][0]
        for name in cat.COLLECTION_COLUMNS:
            stored[name] = derived["total_amount"] if name == column else Decimal("0.00")
    return stored


class DuplicateNcf(ValidationFailed):
    """Lleva el registro que ya existe: el escáner lo vincula al documento en lugar de volver a crearlo."""

    code = "duplicate_ncf"

    def __init__(self, existing: Transaction, message: str):
        super().__init__("ncf", message)
        self.details[0]["existing"] = {"id": str(existing.id), "type": existing.type, "ncf": existing.ncf, "third_party_name": existing.third_party_name,
                                       "line_count": object_session(existing).scalar(select(func.count()).select_from(TransactionLine).where(TransactionLine.transaction_id == existing.id))}


def check_duplicate_ncf(
    db: Session, client_id: uuid.UUID, *, type_: str, ncf: str | None, third_party_rnc: str | None,
    exclude_id: uuid.UUID | None = None, block: bool = True,
) -> Transaction | None:
    """Un NCF no se puede repetir con el RNC de quien lo emite.

    - Ventas: lo emite el propio cliente contable, así que no se repite aunque cambie el comprador.
    - Compras y gastos (juntos): lo emite el proveedor; el mismo NCF con OTRO RNC sí es válido.
    Si a uno de los dos registros le falta el RNC no se puede saber: se devuelve para avisar, sin impedir el guardado.
    `block=False` (editar otros datos de un repetido anterior a esta regla) también se limita a avisar."""
    if not ncf:
        return None
    # Una operación a la vez por cliente: dos guardados simultáneos no pueden colar el mismo NCF
    db.execute(select(Client.id).where(Client.id == client_id).with_for_update(key_share=True))
    sale = type_ == "sale"
    stmt = TransactionRepository(db, client_id).query().where(
        Transaction.ncf == ncf, Transaction.type == "sale" if sale else Transaction.type.in_(("purchase", "expense")))
    if exclude_id:
        stmt = stmt.where(Transaction.id != exclude_id)
    rows = list(db.scalars(stmt.order_by(Transaction.created_at)))
    same = next((t for t in rows if sale or t.third_party_rnc == third_party_rnc), None)
    if same and block:
        kind = {"sale": "una venta", "purchase": "una compra", "expense": "un gasto"}[same.type]
        issuer = f" del RNC {third_party_rnc}" if third_party_rnc and not sale else ""
        raise DuplicateNcf(same, f"El NCF {ncf}{issuer} ya está registrado en {kind} de {same.third_party_name} "
                                 f"del {same.transaction_date:%d/%m/%Y}. No se puede repetir.")
    return same or next((t for t in rows if not third_party_rnc or not t.third_party_rnc), None)


def list_transactions(
    db: Session, client_id: uuid.UUID, *, type_: str, q: str | None, date_from: date | None, date_to: date | None,
    limit: int, offset: int,
) -> dict:
    repo = TransactionRepository(db, client_id)
    filters = [Transaction.type == type_, *date_filters(Transaction.transaction_date, date_from, date_to)]
    if q and q.strip():
        like = f"%{q.strip()}%"
        filters.append(or_(Transaction.ncf.ilike(like), Transaction.third_party_name.ilike(like), Transaction.third_party_rnc.ilike(like),
                           Transaction.concept.ilike(like)))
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
