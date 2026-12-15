"""Escáner inteligente: extracción de datos de facturas (texto del OCR) y exportación a formatos."""
import io
import json
import zipfile
from datetime import date
from decimal import Decimal

import pytest

from app.services.scanner.extract import extract, parse_amount, valid_cedula, valid_rnc
from tests.integration.test_api_modules import mk_client

INVOICE = """FERRETERIA EL MARTILLO SRL
Av. Duarte 25, Santo Domingo
RNC: 1-01-54137-7   Tel. 809-555-0101
FACTURA DE CREDITO FISCAL
NCF: B01OO012345
Fecha: 15/03/2026        Vence: 15/04/2026
Cliente: EMPRESA A   RNC 101010101
Cant  Descripcion            Precio
2     Cemento gris           1,000.00
SUBTOTAL                  RD$ 2,000.00
ITBIS 18%                 RD$   360.00
TOTAL A PAGAR             RD$ 2,360.00
"""


def test_check_digits():
    assert valid_rnc("101541377") and not valid_rnc("101541378")
    def luhn_digit(base):          # implementación independiente para construir cédulas de prueba
        digits = [int(c) for c in base]
        total = sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(digits))
        return str((10 - total % 10) % 10)
    cedula = "0011391825" + luhn_digit("0011391825")
    wrong = cedula[:-1] + str((int(cedula[-1]) + 1) % 10)
    assert valid_cedula(cedula) and not valid_cedula(wrong)


@pytest.mark.parametrize("raw,expected", [("1,234.56", "1234.56"), ("1.234,56", "1234.56"), ("RD$ 2 360.00", "2360.00"),
                                          ("360", "360.00"), ("1,234", "1234.00"), ("abc", None)])
def test_amounts(raw, expected):
    assert parse_amount(raw) == (Decimal(expected) if expected else None)


def test_extracts_a_dominican_invoice_and_ignores_the_buyer_rnc():
    out = extract(INVOICE, client_rnc="101010101", lookup=lambda r: None, today=date(2026, 6, 1))
    f = {k: v["value"] for k, v in out["fields"].items()}
    assert f["rnc"] == "101541377" and out["fields"]["rnc"]["confidence"] == "high"
    assert f["ncf"] == "B0100012345"                     # «OO» del OCR corregido a ceros
    assert f["date"] == "2026-03-15"                    # la de emisión, no la de vencimiento
    assert (f["subtotal"], f["itbis"], f["total"]) == ("2000.00", "360.00", "2360.00")
    assert f["name"] == "FERRETERIA EL MARTILLO SRL" and out["warnings"] == []


def test_directory_name_wins_and_inconsistencies_are_flagged():
    text = INVOICE.replace("TOTAL A PAGAR             RD$ 2,360.00", "TOTAL A PAGAR RD$ 9,999.00")
    out = extract(text, client_rnc=None, lookup=lambda r: "NOMBRE DEL DIRECTORIO", today=date(2026, 6, 1))
    assert out["fields"]["name"] == {"value": "NOMBRE DEL DIRECTORIO", "confidence": "high", "source": "Directorio de contribuyentes"}
    assert any("no coincide" in w for w in out["warnings"])


def test_empty_text_reports_what_is_missing():
    out = extract("hola", client_rnc=None, lookup=None)
    assert out["fields"]["ncf"]["value"] is None and len(out["warnings"]) == 2


def test_extract_endpoint_uses_the_active_client_and_directory(api):
    cid = mk_client(api)                                         # RNC del cliente: 101010101
    api.post("/taxpayers", json={"rnc": "101541377", "name": "Ferretería El Martillo SRL"})
    r = api.post("/scanner/extract", json={"text": INVOICE}, client_id=cid)
    assert r.status_code == 200
    fields = r.json()["fields"]
    assert fields["rnc"]["value"] == "101541377" and fields["name"]["value"] == "Ferretería El Martillo SRL"
    assert api.post("/scanner/extract", json={"text": ""}, client_id=cid).status_code == 422
    assert api.post("/scanner/extract", json={"text": "x" * 100_001}, client_id=cid).status_code == 422
    assert api.post("/scanner/extract", json={"text": "x", "extra": 1}, client_id=cid).status_code == 422


FIELDS = {"name": "=HYPERLINK(\"http://x\")", "rnc": "101-54137-7", "ncf": "b0100012345", "date": "2026-03-15",
          "subtotal": "2000.00", "itbis": "360.00", "total": "2360.00"}


@pytest.mark.parametrize("fmt,magic", [("pdf", b"%PDF"), ("docx", b"PK"), ("xlsx", b"PK"), ("csv", b"\xef\xbb\xbf"),
                                        ("json", b"{"), ("txt", b"Factura")])
def test_export_formats(api, fmt, magic):
    cid = mk_client(api)
    r = api.post("/scanner/export", json={"format": fmt, "filename": "Factura marzo", "fields": FIELDS, "text": INVOICE}, client_id=cid)
    assert r.status_code == 200, r.text
    assert r.content.startswith(magic)
    assert r.headers["content-disposition"] == f'attachment; filename="Factura marzo.{fmt}"'
    if fmt == "json":
        data = json.loads(r.content)
        assert data["datos"]["rnc"] == "101541377" and data["datos"]["ncf"] == "B0100012345"
    if fmt == "docx":
        doc = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
        assert "B0100012345" in doc and "FERRETERIA EL MARTILLO" in doc and "<w:t xml:space=\"preserve\">=HYPERLINK" in doc.replace("&quot;", "\"")
    if fmt == "csv":
        assert ",=HYPERLINK" not in r.content.decode("utf-8-sig")        # fórmula neutralizada
    if fmt == "xlsx":
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(r.content))["Datos"]
        assert not str(ws["B3"].value).startswith("=")


def test_export_validates_every_input(api):
    cid = mk_client(api)
    base = {"format": "pdf", "filename": "x", "fields": {}, "text": ""}
    assert api.post("/scanner/export", json={**base, "format": "exe"}, client_id=cid).status_code == 422
    assert api.post("/scanner/export", json={**base, "fields": {"rnc": "12"}}, client_id=cid).status_code == 422
    assert api.post("/scanner/export", json={**base, "fields": {"total": "-5"}}, client_id=cid).status_code == 422
    assert api.post("/scanner/export", json={**base, "fields": {"total": "1.234"}}, client_id=cid).status_code == 422
    assert api.post("/scanner/export", json={**base, "filename": ""}, client_id=cid).status_code == 422
    r = api.post("/scanner/export", json={**base, "filename": '../../etc/"passwd\r\nX: y'}, client_id=cid)
    assert r.status_code == 200 and "\r" not in r.headers["content-disposition"] and "/" not in r.headers["content-disposition"].split("=")[1]


def test_pdf_text_returns_text_or_page_images(api):
    from tests.integration.test_api_documents import pdf_bytes

    cid = mk_client(api)
    r = api.post_files("/scanner/pdf-text", files={"file": ("f.pdf", pdf_bytes(2), "application/pdf")}, client_id=cid)
    assert r.status_code == 200 and len(r.json()["pages"]) == 2
    assert all(("text" in p) or ("image" in p) for p in r.json()["pages"])
    bad = api.post_files("/scanner/pdf-text", files={"file": ("f.pdf", b"no soy un pdf", "application/pdf")}, client_id=cid)
    assert bad.status_code == 422
