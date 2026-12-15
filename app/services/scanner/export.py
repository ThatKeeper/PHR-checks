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


def _rows(fields: dict) -> list[tuple[str, str]]:
    return [(label, "" if fields.get(key) in (None, "") else str(fields[key])) for key, label in LABELS]


def to_txt(name: str, fields: dict, text: str) -> bytes:
    lines = [name, "=" * len(name), ""] + [f"{k}: {v}" for k, v in _rows(fields)] + ["", "Texto reconocido", "-" * 16, text]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def to_json(name: str, fields: dict, text: str) -> bytes:
    payload = {"documento": name, "generado": datetime.now().isoformat(timespec="seconds"),
               "datos": {key: fields.get(key) for key, _ in LABELS}, "texto": text}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def to_csv(name: str, fields: dict, text: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["Documento", *[label for _, label in LABELS], "Texto"])
    writer.writerow([safe_cell(name), *[safe_cell(v) for _, v in _rows(fields)], safe_cell(text)])
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def to_xlsx(name: str, fields: dict, text: str) -> bytes:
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
    sheet = wb.create_sheet("Texto")
    for i, line in enumerate(text.splitlines() or [""], start=1):
        sheet.cell(i, 1, safe_cell(line)).alignment = Alignment(wrap_text=False)
    sheet.column_dimensions["A"].width = 110
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def to_docx(name: str, fields: dict, text: str) -> bytes:
    """Word mínimo y válido (WordprocessingML) sin dependencias: título, tabla de datos y el texto reconocido."""
    def para(value: str, bold: bool = False, size: int | None = None) -> str:
        props = "".join(["<w:b/>" if bold else "", f'<w:sz w:val="{size}"/>' if size else ""])
        run_props = f"<w:rPr>{props}</w:rPr>" if props else ""
        return f'<w:p><w:r>{run_props}<w:t xml:space="preserve">{escape(value)}</w:t></w:r></w:p>'

    cells = "".join(
        f"<w:tr><w:tc><w:tcPr><w:tcW w:w=\"2600\" w:type=\"dxa\"/></w:tcPr>{para(k, bold=True)}</w:tc>"
        f"<w:tc><w:tcPr><w:tcW w:w=\"6400\" w:type=\"dxa\"/></w:tcPr>{para(v)}</w:tc></w:tr>" for k, v in _rows(fields))
    table = ('<w:tbl><w:tblPr><w:tblBorders>' + "".join(
        f'<w:{side} w:val="single" w:sz="4" w:color="CDD5E0"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
        + "</w:tblBorders></w:tblPr>" + cells + "</w:tbl>")
    body = para(name, bold=True, size=32) + table + para("") + para("Texto reconocido", bold=True, size=24)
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


def to_pdf(name: str, fields: dict, text: str) -> bytes:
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
    table = Table([[k, v] for k, v in _rows(fields)], colWidths=[40 * mm, 130 * mm])
    table.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CDD5E0")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F5F8")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story = [Paragraph(escape(name), title), Spacer(1, 4 * mm), table, Spacer(1, 6 * mm),
             Paragraph("Texto reconocido", styles["Heading3"])]
    story += [Paragraph(escape(line) or "&nbsp;", mono) for line in (text.splitlines() or [""])]
    doc.build(story)
    return buffer.getvalue()


BUILDERS = {"pdf": to_pdf, "docx": to_docx, "xlsx": to_xlsx, "csv": to_csv, "json": to_json, "txt": to_txt}


def export(fmt: str, name: str, fields: dict, text: str) -> tuple[bytes, str, str]:
    media, ext = FORMATS[fmt]
    return BUILDERS[fmt](name, fields, text), media, ext
