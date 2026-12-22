"""Exporta lo leído de un documento escaneado (datos de la factura + texto completo) al formato que se elija:
PDF, Word (.docx), Excel (.xlsx), CSV, JSON o texto. Todo se arma en memoria; nada se guarda en el servidor.

El texto viene del OCR del navegador, así que se trata como dato NO confiable: en Excel/CSV se neutraliza la
inyección de fórmulas, en Word se escapa el XML y en PDF se dibuja como texto (nunca se interpreta)."""
import csv
import io
import json
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

from app.services.exports.dgii import safe_cell

FORMATS = {
    "pdf": ("application/pdf", "pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "csv": ("text/csv; charset=utf-8", "csv"),
    "json": ("application/json", "json"),
    "txt": ("text/plain; charset=utf-8", "txt"),
}
LABELS = [("name", "Emisor"), ("rnc", "RNC / cédula"), ("ncf", "NCF"), ("date", "Fecha"), ("subtotal", "Subtotal"),
          ("itbis", "ITBIS"), ("tip", "Propina legal"), ("total", "Total")]
# Solo aparecen cuando el comprobante los trae
OPTIONAL_LABELS = [("modified_ncf", "NCF modificado"), ("exempt", "Exento"), ("other_taxes", "ISC y otros impuestos"),
                   ("itbis_withheld", "ITBIS retenido"), ("isr_withheld", "ISR retenido")]
ITEM_LABELS = [("description", "Artículo"), ("quantity", "Cantidad"), ("unit_price", "Precio unitario")]


def _labels(fields: dict) -> list[tuple[str, str]]:
    return LABELS + [(key, label) for key, label in OPTIONAL_LABELS if fields.get(key)]


def _item_rows(items: list[dict]) -> list[list[str]]:
    return [[str(i.get(key) or "") for key, _ in ITEM_LABELS] for i in items]


def _rows(fields: dict) -> list[tuple[str, str]]:
    return [(label, "" if fields.get(key) in (None, "") else str(fields[key])) for key, label in _labels(fields)]


def to_txt(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    lines = [name, "=" * len(name), ""] + [f"{k}: {v}" for k, v in _rows(fields)]
    if items:
        lines += ["", "Artículos", "-" * 9] + [f"{q} × {d} a {p}" for d, q, p in _item_rows(items)]
    lines += ["", "Texto reconocido", "-" * 16, text]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def to_json(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    payload = {"documento": name, "generado": datetime.now().isoformat(timespec="seconds"),
               "datos": {key: fields.get(key) for key, _ in _labels(fields)},
               **({"articulos": items} if items else {}), "texto": text}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def to_csv(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    summary = "; ".join(f"{q} × {d} a {p}" for d, q, p in _item_rows(items))
    writer.writerow(["Documento", *[label for _, label in _labels(fields)], *(["Artículos"] if items else []), "Texto"])
    writer.writerow([safe_cell(name), *[safe_cell(v) for _, v in _rows(fields)], *([safe_cell(summary)] if items else []), safe_cell(text)])
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def to_xlsx(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws["A1"] = safe_cell(name)
    ws["A1"].font = Font(bold=True, size=13, color="1E5290")
    for i, (label, value) in enumerate(_rows(fields), start=3):
        ws.cell(i, 1, label).font = Font(bold=True)
        ws.cell(i, 2, safe_cell(value))
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 48
    if items:
        lines = wb.create_sheet("Artículos")
        lines.append([label for _, label in ITEM_LABELS])
        for cell in lines[1]:
            cell.font = Font(bold=True)
        for row in _item_rows(items):
            lines.append([safe_cell(v) for v in row])
        lines.column_dimensions["A"].width = 60
    sheet = wb.create_sheet("Texto")
    for i, line in enumerate(text.splitlines() or [""], start=1):
        sheet.cell(i, 1, safe_cell(line)).alignment = Alignment(wrap_text=False)
    sheet.column_dimensions["A"].width = 110
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def to_docx(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    """Word mínimo y válido (WordprocessingML) sin dependencias: título, tabla de datos y el texto reconocido."""
    def para(value: str, bold: bool = False, size: int | None = None) -> str:
        props = "".join(["<w:b/>" if bold else "", f'<w:sz w:val="{size}"/>' if size else ""])
        run_props = f"<w:rPr>{props}</w:rPr>" if props else ""
        return f'<w:p><w:r>{run_props}<w:t xml:space="preserve">{escape(value)}</w:t></w:r></w:p>'

    borders = "".join(f'<w:{side} w:val="single" w:sz="4" w:color="CDD5E0"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))

    def grid(rows, widths: list[int], header: bool = False) -> str:      # la primera columna (o la primera fila) va en negrita
        cells = "".join("<w:tr>" + "".join(
            f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/></w:tcPr>{para(v, bold=(n == 0 if header else c == 0))}</w:tc>'
            for c, (v, w) in enumerate(zip(row, widths))) + "</w:tr>" for n, row in enumerate(rows))
        return f"<w:tbl><w:tblPr><w:tblBorders>{borders}</w:tblBorders></w:tblPr>{cells}</w:tbl>"

    body = para(name, bold=True, size=32) + grid(_rows(fields), [2600, 6400]) + para("")
    if items:
        body += para("Artículos", bold=True, size=24) + grid([[label for _, label in ITEM_LABELS], *_item_rows(items)], [5400, 1600, 2000], header=True) + para("")
    body += para("Texto reconocido", bold=True, size=24)
    body += "".join(para(line) for line in (text.splitlines() or [""]))
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                f'<w:body>{body}<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
    return buffer.getvalue()


def to_pdf(name: str, fields: dict, text: str, items: list[dict]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Title"], textColor=colors.HexColor("#1E5290"), alignment=0, fontSize=16)
    mono = ParagraphStyle("m", parent=styles["Code"], fontSize=8.5, leading=11)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=LETTER, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=name, author="PHR Consultas")
    cell = ParagraphStyle("c", parent=styles["BodyText"], fontSize=10, leading=12, spaceBefore=0)
    table = Table([[k, Paragraph(escape(v), cell)] for k, v in _rows(fields)], colWidths=[40 * mm, 130 * mm])
    table.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CDD5E0")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F5F8")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story = [Paragraph(escape(name), title), Spacer(1, 4 * mm), table, Spacer(1, 6 * mm)]
    if items:
        lines = Table([[label for _, label in ITEM_LABELS], *[[Paragraph(escape(d), cell), Paragraph(escape(q), cell), Paragraph(escape(p), cell)]
                                                              for d, q, p in _item_rows(items)]], colWidths=[110 * mm, 25 * mm, 35 * mm], repeatRows=1)
        lines.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CDD5E0")),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F5F8")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [Paragraph("Artículos", styles["Heading3"]), lines, Spacer(1, 6 * mm)]
    story.append(Paragraph("Texto reconocido", styles["Heading3"]))
    story += [Paragraph(escape(line) or "&nbsp;", mono) for line in (text.splitlines() or [""])]
    doc.build(story)
    return buffer.getvalue()


BUILDERS = {"pdf": to_pdf, "docx": to_docx, "xlsx": to_xlsx, "csv": to_csv, "json": to_json, "txt": to_txt}


def export(fmt: str, name: str, fields: dict, text: str, items: list[dict] | None = None) -> tuple[bytes, str, str]:
    media, ext = FORMATS[fmt]
    return BUILDERS[fmt](name, fields, text, items or []), media, ext
