"""Importación de controles 606/607/608 en Excel (.xlsx / .xlsm, también protegidos con contraseña).

Reconoce:
- El control «CTRL REGISTROS 606» de la oficina: hoja «RELACION 606» (encabezados en la fila 2) y hoja «BD»
  (RNC → nombre del contribuyente).
- Las plantillas que genera esta aplicación (Impuestos DGII → Descargar Excel), para ida y vuelta.
- Cualquier hoja cuyas columnas lleven los nombres de los campos oficiales (se buscan por su encabezado).

Primero se hace una vista previa (`dry_run`) que no guarda nada; al confirmar se crean los registros en una sola
transacción con su auditoría. Un NCF que ya existe para ese proveedor (o en ventas/anulados) se omite.
"""
import calendar
import io
import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import Client, Transaction, VoidedNcf
from app.services import audit
from app.services import taxpayers as taxpayer_svc
from app.services.accounting.money import q2
from app.services.exports import dgii_catalogs as cat
from app.services.validators import normalize_ncf

MAX_ROWS = 20_000
PREVIEW_ROWS = 15


def _norm(text) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9/]+", " ", raw.upper()).strip()


# Encabezado normalizado → campo. Se prueban en orden: el primero cuyo conjunto de palabras esté contenido gana.
HEADER_RULES = [
    ("isr_type", {"TIPO", "RETENCION", "ISR"}),
    ("void_type", {"TIPO", "ANULACION"}),
    ("income_type", {"TIPO", "INGRESO"}),
    ("modified_ncf", {"NCF", "MODIFICADO"}),
    ("services", {"FACTURADO", "SERVICIOS"}),
    ("goods", {"FACTURADO", "BIENES"}),
    ("billed_total", {"TOTAL", "MONTO", "FACTURADO"}),
    ("itbis_withheld", {"ITBIS", "RETENIDO"}),
    ("itbis_proportional", {"ITBIS", "PROPORCIONALIDAD"}),
    ("itbis_to_cost", {"ITBIS", "COSTO"}),
    ("itbis_advance", {"ITBIS", "ADELANTAR"}),
    ("itbis_perceived", {"ITBIS", "PERCIBIDO"}),
    ("itbis", {"ITBIS", "FACTURADO"}),
    ("isr_perceived", {"ISR", "PERCIBIDO"}),
    ("isr_withheld", {"RETENCION", "RENTA"}),
    ("selective_tax", {"SELECTIVO"}),
    ("other_taxes", {"OTROS"}),
    ("legal_tip", {"PROPINA"}),
    ("paid_cash", {"EFECTIVO"}),
    ("paid_bank", {"CHEQUE"}),
    ("paid_card", {"TARJETA"}),
    ("paid_credit", {"VENTA", "CREDITO"}),
    ("paid_gift", {"BONOS"}),
    ("paid_barter", {"PERMUTA"}),
    ("paid_other", {"OTRAS", "FORMAS"}),
    ("payment_method", {"FORMA", "PAGO"}),
    ("pay_ym", {"FECHA", "PAGO"}),
    ("pay_ym", {"FECHA", "RETENCION"}),
    ("date_ym", {"FECHA", "COMPROBANTE"}),
    ("pay_day", {"DIA2"}),
    ("day", {"DIA"}),
    ("billed", {"MONTO", "FACTURADO"}),
    ("ncf", {"NCF"}),
    ("name", {"CONTRIBUYENTE"}),
    ("name", {"CLIENTE"}),
    ("name", {"NOMBRE"}),
    ("name", {"RAZON", "SOCIAL"}),
    ("purchase_class", {"TIPO", "BIENES"}),
    ("purchase_class", {"TIPO"}),
    ("rnc", {"RNC"}),
    ("rnc", {"CEDULA"}),
    ("notes", {"NOTAS"}),
]


def _field_for(header) -> str | None:
    words = set(_norm(header).replace("/", " ").split())
    if not words or words & {"REG", "OBSERVACIONES"}:
        return None
    for name, needed in HEADER_RULES:
        if needed <= words:
            return name
    return None


@dataclass
class Row:
    line: int
    data: dict
    errors: list[str] = field(default_factory=list)
    duplicate: bool = False


# ---------------------------------------------------------------- lectura del libro
def open_workbook(content: bytes, password: str | None):
    """Abre .xlsx/.xlsm; si está cifrado con contraseña de apertura, lo descifra en memoria (no se guarda)."""
    import msoffcrypto
    from openpyxl import load_workbook

    stream = io.BytesIO(content)
    if content[:4] == b"\xd0\xcf\x11\xe0":  # contenedor OLE: libro cifrado (o .xls antiguo)
        try:
            office = msoffcrypto.OfficeFile(stream)
            if not office.is_encrypted():
                raise ValidationFailed("file", "Formato .xls antiguo: guárdalo como .xlsx o .xlsm en Excel y vuelve a subirlo.")
            if not password:
                raise ValidationFailed("password", "El archivo está protegido: escribe la contraseña de apertura.")
            office.load_key(password=password)
            plain = io.BytesIO()
            office.decrypt(plain)
            stream = plain
        except ValidationFailed:
            raise
        except Exception as exc:  # contraseña incorrecta o archivo dañado
            raise ValidationFailed("password", "No se pudo abrir: la contraseña no es correcta o el archivo está dañado.") from exc
    try:
        return load_workbook(stream, data_only=True, read_only=True, keep_vba=False)
    except Exception as exc:
        raise ValidationFailed("file", "No es un libro de Excel válido (.xlsx o .xlsm).") from exc


def _find_table(wb, kind_hint: str | None):
    """Busca la hoja y la fila de encabezados (la primera fila con RNC/NCF entre las 10 primeras)."""
    order = sorted(wb.worksheets, key=lambda ws: 0 if "RELACION" in _norm(ws.title) else 1)
    for ws in order:
        for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
            fields = [_field_for(v) for v in row]
            if "ncf" not in fields:
                continue
            kind = "608" if "void_type" in fields else ("607" if "income_type" in fields or "paid_cash" in fields else "606")
            if kind_hint and kind_hint != kind:
                continue
            return ws, idx, fields, kind
    raise ValidationFailed("file", "No se encontró una hoja con las columnas del formato (RNC, NCF, montos…).")


def _directory_rows(wb):
    """Hoja «BD» (o «BASE DE DATOS»): RNC en una columna y nombre en la siguiente."""
    for ws in wb.worksheets:
        if _norm(ws.title) not in ("BD", "BASE DE DATOS", "CONTRIBUYENTES"):
            continue
        for row in ws.iter_rows(min_row=1, values_only=True):
            if len(row) >= 2 and row[0] is not None and row[1] is not None:
                yield row[0], row[1]


# ---------------------------------------------------------------- conversión de valores
def _money(value, label: str, errors: list[str]) -> Decimal:
    if value is None or (isinstance(value, str) and not value.strip()):
        return Decimal("0.00")
    try:
        number = Decimal(str(value).replace(",", "").replace("RD$", "").strip())
    except InvalidOperation:
        errors.append(f"{label}: «{value}» no es un importe")
        return Decimal("0.00")
    return q2(number)


def _code(value, catalog: dict[str, str]) -> str | None:
    if value is None:
        return None
    match = re.match(r"\s*(\d{1,2})", str(value))
    if not match:
        return None
    code = match.group(1).zfill(2)
    return code if code in catalog else None


def _date(ym, day, errors: list[str], label: str, *, fallback_day=None) -> date | None:
    if ym is None or ym == "":
        return None
    if isinstance(ym, datetime):
        return ym.date()
    if isinstance(ym, date):
        return ym
    digits = re.sub(r"\D", "", str(ym).split(".")[0])
    try:
        if len(digits) == 8:
            return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
        if len(digits) == 6:
            year, month = int(digits[:4]), int(digits[4:])
            raw_day = day if day not in (None, "") else fallback_day
            dd = int(float(raw_day)) if raw_day not in (None, "") else None
            if dd is None:
                errors.append(f"{label}: falta el día")
                return None
            return date(year, month, min(max(dd, 1), calendar.monthrange(year, month)[1]))
    except (ValueError, TypeError):
        pass
    errors.append(f"{label}: «{ym}» no es una fecha AAAAMM o AAAAMMDD")
    return None


def _ncf(value, label: str, errors: list[str]) -> str | None:
    if value is None or not str(value).strip():
        return None
    try:
        return normalize_ncf(str(value), "ncf")
    except ValidationFailed:
        errors.append(f"{label} «{value}» no es válido")
        return None


# ---------------------------------------------------------------- filas → registros
def _row_606(raw: dict, names: dict[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    rnc = taxpayer_svc.clean_rnc(raw.get("rnc"))
    if raw.get("rnc") not in (None, "") and not rnc:
        errors.append(f"RNC «{raw.get('rnc')}» no válido")
    ncf = _ncf(raw.get("ncf"), "NCF", errors)
    if not ncf and not errors:
        errors.append("Falta el NCF")
    purchase_class = _code(raw.get("purchase_class"), cat.PURCHASE_CLASSES)
    services = _money(raw.get("services"), "Servicios", errors)
    goods = _money(raw.get("goods"), "Bienes", errors)
    billed = q2(services + goods)
    if billed == 0 and raw.get("billed_total") not in (None, ""):
        billed = goods = _money(raw.get("billed_total"), "Total facturado", errors)
    itbis = _money(raw.get("itbis"), "ITBIS", errors)
    tx_date = _date(raw.get("date_ym"), raw.get("day"), errors, "Fecha del comprobante")
    if tx_date is None and not any("Fecha del comprobante" in e for e in errors):
        errors.append("Falta la fecha del comprobante")
    pay_date = _date(raw.get("pay_ym"), raw.get("pay_day"), errors, "Fecha de pago", fallback_day=raw.get("day"))
    note = (ncf or "")[:3] in cat.CREDIT_DEBIT_NOTES
    sign = Decimal(-1) if note else Decimal(1)
    name = taxpayer_svc.clean_name(raw.get("name")) or (names.get(rnc) if rnc else None) or (f"RNC {rnc}" if rnc else "Sin nombre")
    data = {
        "type": "purchase" if purchase_class == "09" else "expense",
        "transaction_date": tx_date, "ncf": ncf, "third_party_name": name[:200], "third_party_rnc": rnc,
        "taxable_amount": q2(billed * sign) if itbis else Decimal("0.00"),
        "exempt_amount": Decimal("0.00") if itbis else billed,
        "itbis_rate": None, "itbis_amount": q2(itbis * sign),
        "purchase_class": purchase_class,
        "payment_method": _code(raw.get("payment_method"), cat.PURCHASE_PAYMENT_METHODS),
        "modified_ncf": _ncf(raw.get("modified_ncf"), "NCF modificado", errors), "payment_date": pay_date,
        "services_amount": services,
        "itbis_withheld": _money(raw.get("itbis_withheld"), "ITBIS retenido", errors),
        "itbis_proportional": _money(raw.get("itbis_proportional"), "ITBIS proporcionalidad", errors),
        "itbis_to_cost": _money(raw.get("itbis_to_cost"), "ITBIS al costo", errors),
        "itbis_perceived": _money(raw.get("itbis_perceived"), "ITBIS percibido", errors),
        "isr_withholding_type": _code(raw.get("isr_type"), cat.ISR_WITHHOLDING_TYPES),
        "isr_withheld": _money(raw.get("isr_withheld"), "Retención renta", errors),
        "isr_perceived": _money(raw.get("isr_perceived"), "ISR percibido", errors),
        "selective_tax": _money(raw.get("selective_tax"), "ISC", errors),
        "other_taxes": _money(raw.get("other_taxes"), "Otros impuestos", errors),
        "legal_tip": _money(raw.get("legal_tip"), "Propina legal", errors),
    }
    if not itbis and note:  # nota de crédito exenta: el exento no admite negativos, va como base negativa sin ITBIS
        data["taxable_amount"], data["exempt_amount"] = q2(-billed), Decimal("0.00")
    return data, errors


def _row_607(raw: dict, names: dict[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    rnc = taxpayer_svc.clean_rnc(raw.get("rnc"))
    ncf = _ncf(raw.get("ncf"), "NCF", errors)
    if not ncf and not errors:
        errors.append("Falta el NCF")
    billed = _money(raw.get("billed") if raw.get("billed") not in (None, "") else raw.get("billed_total"), "Monto facturado", errors)
    itbis = _money(raw.get("itbis"), "ITBIS", errors)
    tx_date = _date(raw.get("date_ym"), raw.get("day"), errors, "Fecha del comprobante")
    if tx_date is None and not any("Fecha del comprobante" in e for e in errors):
        errors.append("Falta la fecha del comprobante")
    note = (ncf or "")[:3] in cat.CREDIT_DEBIT_NOTES
    sign = Decimal(-1) if note else Decimal(1)
    name = taxpayer_svc.clean_name(raw.get("name")) or (names.get(rnc) if rnc else None) or "Consumidor final"
    paid = {col: q2(_money(raw.get(col), label, errors) * sign) for col, label in cat.SALE_COLLECTION_FIELDS.values()}
    used = [col for col, value in paid.items() if value]
    method = next((code for code, (col, _) in cat.SALE_COLLECTION_FIELDS.items() if [col] == used), "08" if used else None)
    data = {
        "type": "sale", "transaction_date": tx_date, "ncf": ncf, "third_party_name": name[:200], "third_party_rnc": rnc,
        "taxable_amount": q2(billed * sign) if itbis else Decimal("0.00"),
        "exempt_amount": Decimal("0.00") if itbis else billed,
        "itbis_rate": None, "itbis_amount": q2(itbis * sign),
        "income_type": _code(raw.get("income_type"), cat.INCOME_TYPES), "payment_method": method,
        "modified_ncf": _ncf(raw.get("modified_ncf"), "NCF modificado", errors),
        "payment_date": _date(raw.get("pay_ym"), raw.get("pay_day"), errors, "Fecha de retención", fallback_day=raw.get("day")),
        "itbis_withheld": _money(raw.get("itbis_withheld"), "ITBIS retenido", errors),
        "itbis_perceived": _money(raw.get("itbis_perceived"), "ITBIS percibido", errors),
        "isr_withheld": _money(raw.get("isr_withheld"), "Retención renta", errors),
        "isr_perceived": _money(raw.get("isr_perceived"), "ISR percibido", errors),
        "selective_tax": _money(raw.get("selective_tax"), "ISC", errors),
        "other_taxes": _money(raw.get("other_taxes"), "Otros impuestos", errors),
        "legal_tip": _money(raw.get("legal_tip"), "Propina legal", errors), **paid,
    }
    if not itbis and note:
        data["taxable_amount"], data["exempt_amount"] = q2(-billed), Decimal("0.00")
    return data, errors


def _row_608(raw: dict, _names) -> tuple[dict, list[str]]:
    errors: list[str] = []
    ncf = _ncf(raw.get("ncf"), "NCF", errors)
    if not ncf and not errors:
        errors.append("Falta el NCF")
    voucher_date = _date(raw.get("date_ym"), raw.get("day"), errors, "Fecha del comprobante")
    void_type = _code(raw.get("void_type"), cat.VOID_TYPES)
    if not void_type:
        errors.append("Falta el tipo de anulación")
    notes = taxpayer_svc.clean_name(raw.get("notes"))
    return {"ncf": ncf, "voucher_date": voucher_date, "void_type": void_type, "notes": notes}, errors


BUILDERS = {"606": _row_606, "607": _row_607, "608": _row_608}


def _finalize(kind: str, data: dict) -> dict:
    """Completa los campos derivados igual que al guardar desde la pantalla."""
    if kind == "608":
        return data
    from app.services.transactions import DGII_AMOUNTS
    for name in DGII_AMOUNTS:
        data.setdefault(name, Decimal("0.00"))
    extras = data["selective_tax"] + data["other_taxes"] + data["legal_tip"]
    data["total_amount"] = q2(data["taxable_amount"] + data["exempt_amount"] + data["itbis_amount"] + extras)
    data["withheld_amount"] = q2(data["itbis_withheld"] + data["isr_withheld"])
    return data


def _existing_keys(db: Session, client_id: uuid.UUID, kind: str) -> set:
    if kind == "608":
        return {(n,) for n in db.scalars(select(VoidedNcf.ncf).where(VoidedNcf.client_id == client_id))}
    types = ("purchase", "expense") if kind == "606" else ("sale",)
    rows = db.execute(select(Transaction.ncf, Transaction.third_party_rnc).where(
        Transaction.client_id == client_id, Transaction.type.in_(types), Transaction.ncf.is_not(None)))
    return {(ncf, rnc) if kind == "606" else (ncf,) for ncf, rnc in rows}


def import_workbook(
    db: Session, *, client_id: uuid.UUID, content: bytes, password: str | None, kind_hint: str | None,
    dry_run: bool, actor_id: uuid.UUID | None = None, ip: str | None = None, include_directory: bool = True,
) -> dict:
    wb = open_workbook(content, password)
    try:
        directory = list(_directory_rows(wb)) if include_directory else []
        names = {}
        for raw_rnc, raw_name in directory:
            rnc, name = taxpayer_svc.clean_rnc(raw_rnc), taxpayer_svc.clean_name(raw_name)
            if rnc and name:
                names[rnc] = name
        ws, header_row, fields, kind = _find_table(wb, kind_hint)
        rows: list[Row] = []
        for line, values in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
            raw = {}
            for name, value in zip(fields, values):
                if name and name not in raw:
                    raw[name] = value.strip() if isinstance(value, str) else value
            if not raw.get("ncf") and not raw.get("rnc"):
                continue
            if len(rows) >= MAX_ROWS:
                raise ValidationFailed("file", f"El archivo supera {MAX_ROWS:,} filas.")
            data, errors = BUILDERS[kind](raw, names)
            rows.append(Row(line, _finalize(kind, data), errors))
    finally:
        wb.close()

    if not dry_run:      # nadie guarda el mismo NCF mientras se importa
        db.execute(select(Client.id).where(Client.id == client_id).with_for_update(key_share=True))
    existing = _existing_keys(db, client_id, kind)
    seen: set = set()
    for row in rows:
        key = (row.data.get("ncf"),) if kind != "606" else (row.data.get("ncf"), row.data.get("third_party_rnc"))
        if row.data.get("ncf") and (key in existing or key in seen):
            row.duplicate = True
        seen.add(key)

    valid = [r for r in rows if not r.errors and not r.duplicate]
    result = {
        "kind": kind, "sheet": ws.title, "rows_read": len(rows), "rows_valid": len(valid),
        "rows_duplicate": sum(r.duplicate for r in rows), "rows_error": sum(bool(r.errors) for r in rows),
        "directory_rows": len(names),
        "errors": [{"line": r.line, "ncf": r.data.get("ncf"), "reason": "; ".join(r.errors)} for r in rows if r.errors][:200],
        "preview": [_preview(kind, r) for r in valid[:PREVIEW_ROWS]],
        "dry_run": dry_run,
    }
    if dry_run:
        return result

    if names:
        result["directory"] = taxpayer_svc.bulk_upsert(db, names.items(), "excel")
    model = VoidedNcf if kind == "608" else Transaction
    created = 0
    for row in valid:
        obj = model(client_id=client_id, **row.data)
        db.add(obj)
        db.flush()
        audit.record(db, action="import", entity_type="voided_ncf" if kind == "608" else "transaction",
                     entity_id=str(obj.id), admin_user_id=actor_id, client_id=client_id, before=None,
                     after={"ncf": obj.ncf, "source": "excel"}, ip_address=ip)
        created += 1
    db.commit()
    if kind != "608":
        taxpayer_svc.bulk_upsert(db, ((r.data["third_party_rnc"], r.data["third_party_name"]) for r in valid
                                      if r.data.get("third_party_rnc")), "app")
    result["created"] = created
    return result


def _preview(kind: str, row: Row) -> dict:
    d = row.data
    if kind == "608":
        return {"line": row.line, "ncf": d["ncf"], "date": d["voucher_date"], "name": cat.VOID_TYPES.get(d["void_type"]), "total": None}
    return {"line": row.line, "ncf": d["ncf"], "date": d["transaction_date"], "name": d["third_party_name"],
            "type": d["type"], "total": d["total_amount"]}
