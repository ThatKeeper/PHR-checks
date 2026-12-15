"""Exportación a PDF de estados financieros y cotizaciones (ReportLab).

Este módulo NO calcula nada: recibe los diccionarios que ya produjo el servicio de dominio
(`financial_statements()` o la cotización guardada) y solo los presenta. No depende de FastAPI ni de la base
de datos, por lo que se prueba de forma aislada.

Decisiones:
- Fuente Helvetica (incluida en ReportLab; sin descargar fuentes). Solo cubre Latin-1/Windows-1252, así que los
  símbolos de las fórmulas (Σ, −, ≥…) se transcriben con `pdf_safe`.
- TODO texto que viene de datos del usuario se escapa antes de pasar por `Paragraph`, que interpreta marcado
  (p. ej. `<img src="...">` podría intentar leer archivos locales).
- Hora de República Dominicana = UTC−4 fijo (sin horario de verano), para no depender de `tzdata` en el contenedor.
"""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DR_TZ = timezone(timedelta(hours=-4))
APP_NAME = "PHR Consultas"
STATEMENTS_DISCLAIMER = (
    "Cifras calculadas a partir de los registros capturados en la aplicación. Son referenciales: no constituyen "
    "una declaración tributaria ni asesoría fiscal y deben ser revisadas por un profesional."
)
QUOTATION_FOOTER_NOTE = "Formato de cotización provisional, pendiente de confirmar."  # quitar al confirmar el formato

_REPLACEMENTS = {
    "Σ": "Suma de ", "−": "-", "–": "-", "—": "-", "≥": ">=", "≤": "<=", "≠": "!=", "→": "->", "•": "-",
    "\u00a0": " ", "\u200b": "", "\ufeff": "",
}


def pdf_safe(text) -> str:
    """Texto imprimible con Helvetica: transcribe símbolos fuera de Windows-1252 y elimina caracteres de control."""
    out = []
    for ch in "" if text is None else str(text):
        ch = _REPLACEMENTS.get(ch, ch)
        for c in ch:
            if c in "\n\t" or (c.isprintable() and c != "\x7f"):
                try:
                    c.encode("cp1252")
                    out.append(c)
                except UnicodeEncodeError:
                    out.append("?")
    return "".join(out)


def _p(text) -> str:
    """Escapa para Paragraph (que interpreta marcado) tras volver el texto imprimible."""
    return escape(pdf_safe(text))


def _dec(value) -> Decimal:
    return Decimal(str(value if value not in (None, "") else "0"))


def fmt_money(value) -> str:
    """RD$ 1,234.56 — el signo negativo se escribe (no depende del color)."""
    n = _dec(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{'-' if n < 0 else ''}RD$ {abs(n):,.2f}"


def fmt_qty(value) -> str:
    n = _dec(value).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    text = f"{n:,.3f}".rstrip("0").rstrip(".")
    return text or "0"


def fmt_date(value) -> str:
    if value in (None, ""):
        return "-"
    if isinstance(value, (date, datetime)):
        return value.strftime("%d/%m/%Y")
    y, m, d = str(value)[:10].split("-")
    return f"{d}/{m}/{y}"


def fmt_datetime_dr(value) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(DR_TZ).strftime("%d/%m/%Y %H:%M") + " (hora de República Dominicana)"


# ---------------------------------------------------------------- estilos y base del documento
NAVY = colors.HexColor("#0E1728")
GRID = colors.HexColor("#B8C2D1")
HEAD_BG = colors.HexColor("#E3E9F2")
TOTAL_BG = colors.HexColor("#EEF2F8")
WARN_BG = colors.HexColor("#FFF4DE")
WARN_BORDER = colors.HexColor("#C98A1B")


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    base = ParagraphStyle("base", parent=base, fontName="Helvetica", fontSize=9, leading=11.5, textColor=colors.black)
    return {
        "base": base,
        "title": ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=NAVY),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=NAVY, spaceBefore=10, spaceAfter=4),
        "h3": ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=6, spaceAfter=2),
        "meta": ParagraphStyle("meta", parent=base, fontSize=9, leading=12, textColor=colors.HexColor("#333333")),
        "cell": ParagraphStyle("cell", parent=base, fontSize=8.5, leading=10.5),
        "cellb": ParagraphStyle("cellb", parent=base, fontName="Helvetica-Bold", fontSize=8.5, leading=10.5),
        "num": ParagraphStyle("num", parent=base, fontSize=8.5, leading=10.5, alignment=TA_RIGHT),
        "numb": ParagraphStyle("numb", parent=base, fontName="Helvetica-Bold", fontSize=8.5, leading=10.5, alignment=TA_RIGHT),
        "formula": ParagraphStyle("formula", parent=base, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#444444")),
        "note": ParagraphStyle("note", parent=base, fontSize=8, leading=10.5, textColor=colors.HexColor("#333333")),
    }


class _NumberedCanvas(rl_canvas.Canvas):
    """Canvas que escribe «Página x de y» (necesita conocer el total, así que difiere el guardado de páginas)."""

    footer_left = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total: int):
        width, _ = letter
        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor("#555555"))
        self.setStrokeColor(GRID)
        self.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
        self.drawString(18 * mm, 10 * mm, pdf_safe(self.footer_left)[:120])
        self.drawRightString(width - 18 * mm, 10 * mm, f"Página {self._pageNumber} de {total}")


def _canvas_class(footer_left: str):
    return type("FooterCanvas", (_NumberedCanvas,), {"footer_left": footer_left})


def _build(story: list, *, title: str, author: str, footer_left: str) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=20 * mm,
        title=pdf_safe(title), author=pdf_safe(author), creator=APP_NAME, subject=pdf_safe(title),
    )
    doc.build(story, canvasmaker=_canvas_class(footer_left))
    return buffer.getvalue()


def _kv_block(st, rows: list[tuple[str, str]]) -> Table:
    data = [[Paragraph(f"<b>{_p(k)}</b>", st["meta"]), Paragraph(_p(v), st["meta"])] for k, v in rows]
    table = Table(data, colWidths=[38 * mm, None], hAlign="LEFT")
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return table


# ---------------------------------------------------------------- estados financieros
def _statement_table(st, caption: str, lines: list[dict], total: dict | None) -> KeepTogether:
    head = [Paragraph("Partida", st["cellb"]), Paragraph("Importe", st["numb"]), Paragraph("Cómo se calcula", st["cellb"])]
    rows = [head]
    for line in lines:
        kind = {"recorded": "Registrado", "derived": "Calculado"}.get(line.get("kind"), "")
        label = f"{_p(line['label'])}<br/><font size='7' color='#555555'>{_p(kind)}</font>" if kind else _p(line["label"])
        rows.append([Paragraph(label, st["cell"]), Paragraph(_p(fmt_money(line["amount"])), st["num"]), Paragraph(_p(line["formula"]), st["formula"])])
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if total:
        rows.append([Paragraph(_p(total["label"]), st["cellb"]), Paragraph(_p(fmt_money(total["amount"])), st["numb"]),
                     Paragraph(_p(total.get("formula", "")), st["formula"])])
        style.append(("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), TOTAL_BG))
    table = Table(rows, colWidths=[52 * mm, 30 * mm, None], repeatRows=1)
    table.setStyle(TableStyle(style))
    return KeepTogether([Paragraph(_p(caption), st["h3"]), table])


def _notes(st, notes: list[str]) -> list:
    return [Paragraph(f"• {_p(n)}", st["note"]) for n in notes]


def _warning_box(st, text: str) -> Table:
    table = Table([[Paragraph(f"<b>Atención:</b> {_p(text)}", st["base"])]], colWidths=[None])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), WARN_BG), ("BOX", (0, 0), (-1, -1), 0.8, WARN_BORDER),
                               ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


def statements_pdf(client: dict, data: dict) -> bytes:
    """`client`: {legal_name, rnc}. `data`: resultado de `financial_statements()` (Decimal o texto decimal)."""
    st = _styles()
    period = data["period"]
    start = fmt_date(period["date_from"]) if period.get("date_from") else "inicio de los registros"
    end = fmt_date(period["date_to"])
    inc, bs = data["income_statement"], data["balance_sheet"]
    profit = next((l for l in inc["lines"] if l["key"] == "profit_before_tax"), None)

    story: list = [
        Paragraph("Estados financieros", st["title"]),
        Spacer(1, 3),
        _kv_block(st, [
            ("Cliente", client["legal_name"]), ("RNC", client["rnc"]),
            ("Período cubierto", f"{start} al {end}"), ("Generado", fmt_datetime_dr(data["generated_at"])),
        ]),
        Paragraph("Estado de resultados", st["h2"]),
        _statement_table(st, f"Del {start} al {end}", [l for l in inc["lines"] if l is not profit], profit),
        Spacer(1, 3), *_notes(st, inc["notes"]),
        Paragraph(f"Balance general al {fmt_date(bs['as_of'])}", st["h2"]),
        # El resultado del cuadre va ANTES de las tablas: es lo primero que debe ver quien lee el balance.
        _warning_box(st, f"Descuadre de {fmt_money(bs['difference'])} (activos - pasivos - patrimonio). "
                         "No se ajusta con una cuenta de cuadre: revise los registros.")
        if not bs["balanced"] else Paragraph("El balance cuadra: activos = pasivos + patrimonio.", st["base"]),
        Spacer(1, 4),
        _statement_table(st, "Activos", bs["assets"], {"label": "Total activos", "amount": bs["total_assets"]}),
        Spacer(1, 4),
        _statement_table(st, "Pasivos", bs["liabilities"], {"label": "Total pasivos", "amount": bs["total_liabilities"]}),
        Spacer(1, 4),
        _statement_table(st, "Patrimonio", bs["equity"], {"label": "Total patrimonio", "amount": bs["total_equity"]}),
        Spacer(1, 6),
        *_notes(st, bs["notes"]), Spacer(1, 8), Paragraph(_p(STATEMENTS_DISCLAIMER), st["note"]),
    ]
    return _build(story, title=f"Estados financieros - {client['legal_name']}", author=APP_NAME,
                  footer_left=f"{APP_NAME} - {client['legal_name']} - RNC {client['rnc']} - {start} al {end}")


# ---------------------------------------------------------------- cotizaciones
def quotation_pdf(client: dict, quotation: dict) -> bytes:
    """`quotation`: número, fechas, estado, subtotal, impuesto, total, notas e `items` (descripción, cantidad, precio, importe)."""
    st = _styles()
    story: list = [
        Paragraph(f"Cotización {_p(quotation['quotation_number'])}", st["title"]),
        Spacer(1, 3),
        _kv_block(st, [
            ("Cliente", client["legal_name"]), ("RNC", client["rnc"]),
            ("Fecha de emisión", fmt_date(quotation["issue_date"])), ("Válida hasta", fmt_date(quotation.get("valid_until"))),
            ("Estado", quotation.get("status") or "-"),
        ]),
        Spacer(1, 8),
    ]
    head = [Paragraph("Descripción", st["cellb"]), Paragraph("Cant.", st["numb"]), Paragraph("Precio unitario", st["numb"]), Paragraph("Importe", st["numb"])]
    rows = [head]
    for item in quotation.get("items", []):
        rows.append([Paragraph(_p(item["description"]), st["cell"]), Paragraph(_p(fmt_qty(item["quantity"])), st["num"]),
                     Paragraph(_p(fmt_money(item["unit_price"])), st["num"]), Paragraph(_p(fmt_money(item["line_total"])), st["num"])])
    if len(rows) == 1:
        rows.append([Paragraph("Sin líneas.", st["cell"]), "", "", ""])
    table = Table(rows, colWidths=[None, 22 * mm, 34 * mm, 34 * mm], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("GRID", (0, 0), (-1, -1), 0.4, GRID),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    story.append(table)
    story.append(Spacer(1, 6))

    totals = Table([
        [Paragraph("Subtotal", st["cell"]), Paragraph(_p(fmt_money(quotation["subtotal"])), st["num"])],
        [Paragraph("Impuesto", st["cell"]), Paragraph(_p(fmt_money(quotation["tax_amount"])), st["num"])],
        [Paragraph("Total", st["cellb"]), Paragraph(_p(fmt_money(quotation["total"])), st["numb"])],
    ], colWidths=[30 * mm, 38 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 2), (-1, 2), TOTAL_BG),
                                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    story.append(KeepTogether([totals]))
    if quotation.get("notes"):
        story += [Paragraph("Notas", st["h3"]), Paragraph(_p(quotation["notes"]).replace("\n", "<br/>"), st["base"])]
    return _build(story, title=f"Cotización {quotation['quotation_number']}", author=APP_NAME,
                  footer_left=f"{APP_NAME} - {QUOTATION_FOOTER_NOTE}")
