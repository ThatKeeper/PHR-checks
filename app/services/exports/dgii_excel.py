"""Plantilla Excel de control 606/607/608 con el diseño de la hoja «RELACIÓN 606» que usaba la oficina:
totales arriba, encabezados en la fila 2, un comprobante por fila desde la 3, listas desplegables con los
catálogos de la DGII (hoja CONFIG) y una columna OBSERVACIONES con lo que falta para el TXT.

El mismo archivo se puede volver a importar (Impuestos DGII → Importar Excel): las columnas se reconocen por su
encabezado, igual que el control original."""
import io
from dataclasses import dataclass
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.services.exports import dgii_catalogs as cat

BRAND = "1E5290"
INK = "14233C"
ERROR_FILL = PatternFill("solid", fgColor="FBE3E1")
WARN_FILL = PatternFill("solid", fgColor="FFF3D6")
HEAD_FILL = PatternFill("solid", fgColor=BRAND)
TOTAL_FILL = PatternFill("solid", fgColor="E8EEF7")
MONEY_FMT = "#,##0.00"
THIN = Side(style="thin", color="C9D3E3")


@dataclass(frozen=True)
class Col:
    header: str
    key: str | None
    kind: str = "text"            # text | money | ym | day | code | formula | reg | notes
    width: float = 14
    catalog: str | None = None    # nombre del catálogo en CONFIG (para kind=code)
    formula: str | None = None    # plantilla con {r} para la fila (kind=formula)


CATALOGS = {
    "TIPO": cat.PURCHASE_CLASSES,
    "FORMA_DE_PAGO": cat.PURCHASE_PAYMENT_METHODS,
    "TIPO_DE_RETENCION": cat.ISR_WITHHOLDING_TYPES,
    "TIPO_DE_INGRESO": cat.INCOME_TYPES,
    "TIPO_DE_ANULACION": cat.VOID_TYPES,
}

COLUMNS = {
    "606": [
        Col("REG.", None, "reg", 6), Col("RNC", "rnc", "text", 13), Col("CONTRIBUYENTE", "name", "text", 34),
        Col("TIPO", "purchase_class", "code", 34, "TIPO"), Col("NCF", "ncf", "text", 16),
        Col("NCF Ó DOCUMENTO MODIFICADO", "modified_ncf", "text", 16),
        Col("FECHA COMPROBANTE", "date", "ym", 11), Col("Dia", "date", "day", 6),
        Col("FECHA DE PAGO", "payment_date", "ym", 11), Col("Dia2", "payment_date", "day", 6),
        Col("MONTO FACTURADO EN SERVICIOS", "services", "money"), Col("MONTO FACTURADO EN BIENES", "goods", "money"),
        Col("TOTAL MONTO FACTURADO", "billed", "formula", 15, formula="=K{r}+L{r}"),
        Col("ITBIS FACTURADO", "itbis", "money"), Col("ITBIS RETENIDO", "itbis_withheld", "money"),
        Col("ITBIS SUJETO PROPORCIONALIDAD (ART. 349)", "itbis_proportional", "money", 16),
        Col("ITBIS LLEVADO AL COSTO", "itbis_to_cost", "money"),
        Col("ITBIS POR ADELANTAR", "itbis_advance", "formula", 14, formula="=N{r}-Q{r}"),
        Col("ITBIS PERCIBIDO EN COMPRAS", "itbis_perceived", "money"),
        Col("TIPO DE RETENCION EN ISR", "isr_type", "code", 26, "TIPO_DE_RETENCION"),
        Col("MONTO RETENCION RENTA", "isr_withheld", "money"), Col("ISR PERCIBIDO EN COMPRAS", "isr_perceived", "money"),
        Col("IMPUESTOS SELECTIVO AL CONSUMO", "selective_tax", "money"), Col("OTROS IMP/TASA", "other_taxes", "money"),
        Col("MONTO PROPINA LEGAL", "legal_tip", "money"),
        Col("FORMA DE PAGO", "payment_method", "code", 24, "FORMA_DE_PAGO"), Col("OBSERVACIONES", None, "notes", 48),
    ],
    "607": [
        Col("REG.", None, "reg", 6), Col("RNC/CEDULA", "rnc", "text", 13), Col("CLIENTE", "name", "text", 34),
        Col("NCF", "ncf", "text", 16), Col("NCF MODIFICADO", "modified_ncf", "text", 16),
        Col("TIPO DE INGRESO", "income_type", "code", 30, "TIPO_DE_INGRESO"),
        Col("FECHA COMPROBANTE", "date", "ym", 11), Col("Dia", "date", "day", 6),
        Col("FECHA DE RETENCION", "payment_date", "ym", 11), Col("Dia2", "payment_date", "day", 6),
        Col("MONTO FACTURADO", "billed", "money"), Col("ITBIS FACTURADO", "itbis", "money"),
        Col("ITBIS RETENIDO POR TERCEROS", "itbis_withheld", "money"), Col("ITBIS PERCIBIDO", "itbis_perceived", "money"),
        Col("RETENCION RENTA POR TERCEROS", "isr_withheld", "money"), Col("ISR PERCIBIDO", "isr_perceived", "money"),
        Col("IMPUESTO SELECTIVO AL CONSUMO", "selective_tax", "money"), Col("OTROS IMPUESTOS/TASAS", "other_taxes", "money"),
        Col("MONTO PROPINA LEGAL", "legal_tip", "money"), Col("EFECTIVO", "paid_cash", "money"),
        Col("CHEQUE/TRANSFERENCIA/DEPOSITO", "paid_bank", "money"), Col("TARJETA DEBITO/CREDITO", "paid_card", "money"),
        Col("VENTA A CREDITO", "paid_credit", "money"), Col("BONOS O CERTIFICADOS DE REGALO", "paid_gift", "money"),
        Col("PERMUTA", "paid_barter", "money"), Col("OTRAS FORMAS DE VENTAS", "paid_other", "money"),
        Col("OBSERVACIONES", None, "notes", 48),
    ],
    "608": [
        Col("REG.", None, "reg", 6), Col("NCF", "ncf", "text", 18), Col("FECHA COMPROBANTE", "date", "ym", 11),
        Col("Dia", "date", "day", 6), Col("TIPO DE ANULACION", "void_type", "code", 40, "TIPO_DE_ANULACION"),
        Col("NOTAS", "notes", "text", 34), Col("OBSERVACIONES", None, "notes", 48),
    ],
}
TITLES = {"606": "CONTROL FORMATO DE ENVÍO 606 · COMPRAS DE BIENES Y SERVICIOS",
          "607": "CONTROL FORMATO DE ENVÍO 607 · VENTAS DE BIENES Y SERVICIOS",
          "608": "CONTROL FORMATO DE ENVÍO 608 · COMPROBANTES ANULADOS"}
SHEETS = {"606": "RELACION 606", "607": "RELACION 607", "608": "RELACION 608"}


def code_label(catalog: str, code: str | None) -> str | None:
    """«02-GASTOS POR TRABAJOS, SUMINISTROS Y SERVICIOS», como en la hoja CONFIG del control original."""
    if not code:
        return None
    label = CATALOGS[catalog].get(code)
    return f"{code}-{label.upper()}" if label else code


def _cell_value(col: Col, data: dict):
    value = data.get(col.key) if col.key else None
    if col.kind == "ym":
        return int(value.strftime("%Y%m")) if value else None
    if col.kind == "day":
        return value.day if value else None
    if col.kind == "money":
        number = Decimal(value or 0)
        return float(number) if number else None
    if col.kind == "code":
        return code_label(col.catalog, value)
    if col.kind == "text":
        from app.services.exports.dgii import safe_cell
        return safe_cell(str(value)) if value else None
    return value


def _config_sheet(wb: Workbook) -> dict[str, str]:
    ws = wb.create_sheet("CONFIG")
    ws["A1"] = "CONFIGURACIONES · Catálogos oficiales de la DGII"
    ws["A1"].font = Font(bold=True, color=BRAND, size=12)
    ranges = {}
    for idx, (name, catalog) in enumerate(CATALOGS.items()):
        column = get_column_letter(idx * 2 + 1)
        ws[f"{column}2"] = name.replace("_", " ")
        ws[f"{column}2"].font = Font(bold=True, color="FFFFFF")
        ws[f"{column}2"].fill = HEAD_FILL
        for row, code in enumerate(catalog, start=3):
            ws[f"{column}{row}"] = code_label(name, code)
        ws.column_dimensions[column].width = 48
        ranges[name] = f"CONFIG!${column}$3:${column}${2 + len(catalog)}"
    return ranges


def build_workbook(kind: str, client, period: str | None, records) -> bytes:
    columns = COLUMNS[kind]
    wb = Workbook()
    ws = wb.active
    ws.title = SHEETS[kind]
    ranges = _config_sheet(wb)
    last_col = get_column_letter(len(columns))
    first_row, last_row = 3, max(3, 2 + len(records))

    # Fila 1: título y totales (SUBTOTAL respeta los filtros, como la hoja original)
    first_money = next((i for i, c in enumerate(columns, 1) if c.kind in ("money", "formula")), None)
    title_end = get_column_letter((first_money or len(columns)) - 1 or 1)
    ws.merge_cells(f"A1:{title_end}1")
    span = f"Período {period[:4]}-{period[4:]}" if period else "Período personalizado"
    ws["A1"] = f"{TITLES[kind]} · {client.legal_name} · RNC {client.rnc} · {span}"
    ws["A1"].font = Font(bold=True, color=BRAND, size=12)
    ws["A1"].alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 26
    ws.row_dimensions[2].height = 48

    for idx, col in enumerate(columns, 1):
        letter = get_column_letter(idx)
        head = ws.cell(row=2, column=idx, value=col.header)
        head.font = Font(bold=True, color="FFFFFF", size=10)
        head.fill = HEAD_FILL
        head.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[letter].width = col.width
        if col.kind in ("money", "formula"):
            total = ws.cell(row=1, column=idx, value=f"=SUBTOTAL(109,{letter}{first_row}:{letter}{last_row})")
            total.number_format = MONEY_FMT
            total.font = Font(bold=True, color=INK)
            total.fill = TOTAL_FILL

    for offset, rec in enumerate(records):
        r = first_row + offset
        fill = ERROR_FILL if rec.errors else (WARN_FILL if rec.warnings else None)
        for idx, col in enumerate(columns, 1):
            if col.kind == "reg":
                value = offset + 1
            elif col.kind == "notes":
                value = "; ".join(rec.errors + rec.warnings) or None
            elif col.kind == "formula":
                value = col.formula.format(r=r)
            else:
                value = _cell_value(col, rec.sheet)
            cell = ws.cell(row=r, column=idx, value=value)
            cell.border = Border(bottom=THIN)
            if col.kind in ("money", "formula"):
                cell.number_format = MONEY_FMT
            if col.kind == "notes" and fill is not None:
                cell.fill = fill
                cell.font = Font(color="8A1C12" if rec.errors else "7A5200")

    # Listas desplegables y validaciones (como el control original)
    for idx, col in enumerate(columns, 1):
        letter = get_column_letter(idx)
        target = f"{letter}{first_row}:{letter}{first_row + 2000}"
        if col.kind == "code":
            dv = DataValidation(type="list", formula1=f"={ranges[col.catalog]}", allow_blank=True)
        elif col.kind == "day":
            dv = DataValidation(type="whole", operator="between", formula1="1", formula2="31", allow_blank=True)
        else:
            continue
        dv.error, dv.errorTitle = "Valor fuera del catálogo de la DGII.", "Dato no válido"
        ws.add_data_validation(dv)
        dv.add(target)

    if records:
        table = Table(displayName=f"Relacion{kind}", ref=f"A2:{last_col}{last_row}")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
        ws.add_table(table)
    ws.freeze_panes = "C3" if kind != "608" else "B3"
    ws.sheet_view.zoomScale = 90
    ws.sheet_properties.tabColor = BRAND

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
