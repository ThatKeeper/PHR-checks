"""Extractor del escáner: formatos reales de facturas dominicanas, ruido del OCR, código QR y varias lecturas."""
from datetime import date
from decimal import Decimal

import pytest

from app.services.scanner.extract import extract, parse_qr
from app.services.scanner.layout import rows_from_words

TODAY = date(2026, 12, 21)
ME = "101010101"          # RNC del cliente activo
SUPPLIER, OTHER, THIRD = "130123454", "101456787", "131987656"
QR = (f"https://ecf.dgii.gov.do/ecf/ConsultaTimbre?RncEmisor={OTHER}&RncComprador={ME}&ENCF=E310000004567&FechaEmision=05-12-2026"
      "&MontoTotal=133930.00&FechaFirma=05-12-2026%2010:22:11&CodigoSeguridad=a1B2c3")


def read(text, **over):
    out = extract(text, client_rnc=ME, today=TODAY, **over)
    return out, {k: v["value"] for k, v in out["fields"].items()}


def items(out):
    return [(i["description"], i["quantity"], i["unit_price"]) for i in out["items"]]


def test_electronic_invoice_with_wide_columns():
    out, f = read(f"""Distribuidora de Harinas del Cibao, S.R.L.
RNC {OTHER}                 e-NCF: E310000004567
Fecha Vencimiento: 31-12-2027
Razón Social Cliente: EMPRESA A SRL        Fecha Emisión: 05-12-2026
RNC Cliente: {ME}
Cantidad  Descripción  Unidad  Precio  ITBIS  Valor
50.00     Harina de trigo 50 lb     Saco     1,850.00     16,650.00     92,500.00
10.00     Levadura fresca     Caja     2,100.00     3,780.00     21,000.00
Subtotal Gravado     113,500.00
Total ITBIS     20,430.00
Total     133,930.00
""")
    assert (f["rnc"], f["ncf"], f["date"]) == (OTHER, "E310000004567", "2026-12-05")
    assert (f["subtotal"], f["itbis"], f["total"]) == ("113500.00", "20430.00", "133930.00") and out["balanced"]
    assert items(out) == [("Harina de trigo 50 lb Saco", "50", "1850.00"), ("Levadura fresca Caja", "10", "2100.00")]


def test_receipt_with_tax_included_and_exempt_items():
    out, f = read(f"""SUPERMERCADO LA ECONOMIA SRL
RNC: {SUPPLIER}
TEL: 809-555-1234
NCF: B0200012345
12/11/2026 14:35:22
DESCRIPCION            ITBIS     VALOR
ARROZ SELECTO 10 LB
2 x 350.00                       700.00 E
ACEITE CRISOL 64 OZ    62.54     410.00
DETERGENTE ACE         18.31     120.00
SUBTOTAL                       1,149.15
TOTAL ITBIS                       80.85
TOTAL A PAGAR                  1,230.00
EFECTIVO                       1,500.00
CAMBIO                           270.00
""")
    assert (f["subtotal"], f["exempt"], f["itbis"], f["total"], f["payment_method"]) == ("1149.15", "700.00", "80.85", "1230.00", "01")
    assert items(out)[0] == ("ARROZ SELECTO 10 LB", "2", "350.00") and sum(Decimal(i["amount"]) for i in out["items"]) == Decimal("1149.15")


def test_labels_and_amounts_in_separate_columns():
    _, f = read(f"Papelería Central SRL\nRNC {THIRD}\nNCF\nB0100000099\nFecha\n03/12/2026\nSubtotal\nITBIS 18%\nTotal\n1,250.00\n225.00\n1,475.00\n")
    assert (f["ncf"], f["date"], f["subtotal"], f["itbis"], f["total"]) == ("B0100000099", "2026-12-03", "1250.00", "225.00", "1475.00")


def test_ocr_noise_in_digits():
    out, f = read(f"""FERRETERIA AMERICANA, S.A.
R.N.C. {OTHER[:3]}-{OTHER[3:8]}-{OTHER[8]}
NCF: 8O1OOOO5678
Fecha: 0l/12/2026
RNC Cliente: {ME}
Tubo PVC    10    125.OO    1,250.OO
Sub Total:       1,25O.00
1TBIS:             225.00
TOTAL:           1,475 00
""")
    assert f["ncf"] == "B0100005678" and out["fields"]["ncf"]["confidence"] == "medium"       # corregido: que se revise
    assert (f["rnc"], f["date"], f["subtotal"], f["itbis"], f["total"]) == (OTHER, "2026-12-01", "1250.00", "225.00", "1475.00")
    assert items(out) == [("Tubo PVC", "10", "125.00")]


def test_own_invoice_is_a_sale_and_the_party_is_the_buyer():
    out, f = read(f"""EMPRESA A SRL
RNC: {ME}
NCF: B0100000777        Fecha: 10/12/2026
Cliente: Colmado Los Hermanos SRL
RNC Cliente: {THIRD}
Condición: Crédito 30 días
100 Pan sobao 12.50 1,250.00
Subtotal 1,250.00
Total 1,250.00
""")
    assert out["direction"] == "sale" and (f["rnc"], f["name"], f["payment_method"]) == (THIRD, "Colmado Los Hermanos SRL", "04")


def test_credit_note_keeps_both_ncf_apart():
    out, f = read(f"Suplidora SRL\nRNC: {SUPPLIER}\nNOTA DE CREDITO\ne-NCF: E340000000012\nNCF Modificado: E310000009999\nFecha: 02/12/2026\n"
                  "Subtotal 1,000.00\nITBIS 180.00\nTotal 1,180.00\n")
    assert (f["ncf"], f["modified_ncf"], out["document_kind"]) == ("E340000000012", "E310000009999", "credit_note") and f["payment_method"] is None


def test_two_tax_rates_exempt_part_discount_and_tip():
    _, f = read(f"LACTEOS SRL RNC: {THIRD}\nNCF: B0100022222\nMonto Exento 6,000.00\nMonto Gravado 18% 2,000.00\nMonto Gravado 16% 2,000.00\n"
                "ITBIS 18% 360.00\nITBIS 16% 320.00\nMonto Total 10,680.00\n")
    assert (f["subtotal"], f["exempt"], f["itbis"], f["total"]) == ("10000.00", "6000.00", "680.00", "10680.00")
    _, f = read(f"Mayorista SRL\nRNC: {SUPPLIER}\nSubtotal 20,000.00\nDescuento 1,000.00\nITBIS 3,420.00\nTotal a Pagar RD$ 22,420.00\n")
    assert (f["subtotal"], f["itbis"], f["total"]) == ("19000.00", "3420.00", "22420.00")
    _, f = read(f"EL MESON\nRNC {SUPPLIER}\nSUB-TOTAL 950.00\nITBIS 18% 171.00\n10% LEY 95.00\nTOTAL RD$ 1,216.00\n")
    assert (f["subtotal"], f["itbis"], f["tip"], f["total"]) == ("950.00", "171.00", "95.00", "1216.00")


def test_misread_subtotal_is_corrected_with_the_items():
    out, f = read(f"SUPER SRL\nRNC: {SUPPLIER}\nDESCRIPCION   VALOR\nARROZ SELECTO   700.00\nACEITE CRISOL   410.00\nDETERGENTE   120.00\n"
                  "SUBTOTAL   1,189.15\nTOTAL ITBIS   80.85\nTOTAL A PAGAR   1,230.00\n")
    assert f["subtotal"] == "1149.15" and out["balanced"] and "Confirmado" in out["fields"]["subtotal"]["source"]


@pytest.mark.parametrize("text,expected", [
    ("Fecha: 15 de noviembre de 2026", "2026-11-15"), ("Fecha 05-DIC-2026", "2026-12-05"), ("Fecha emisión: 2026-12-01", "2026-12-01"),
    ("Válida hasta 31/12/2027\nFecha: 01/12/2026", "2026-12-01"), ("Fecha de vencimiento: 30/12/2026\n02/12/2026", "2026-12-02"), ("Tel 809-12-20", None)])
def test_dates(text, expected):
    assert read(text)[1]["date"] == expected


# ---------------------------------------------------------------- código QR
def test_qr_wins_over_a_misread_text():
    out, f = read("RNC 999\nNCF: E3100OO04S61\nTotal 183,930.00\n", qr=["https://example.com/?ENCF=E310000000000", QR])
    assert out["from_qr"] and (f["rnc"], f["ncf"], f["date"], f["total"]) == (OTHER, "E310000004567", "2026-12-05", "133930.00")
    assert out["fields"]["total"] == {"value": "133930.00", "confidence": "high", "source": "Código QR de la DGII"}


def test_only_dgii_addresses_are_trusted():
    for url in ("http://dgii.gov.do.evil.com/?ENCF=E310000004567", "https://evil.com/dgii.gov.do?ENCF=E310000004567", "javascript:alert(1)", "http://[mal", ""):
        assert parse_qr([url]) == {}


# ---------------------------------------------------------------- varias lecturas
def test_second_reading_fills_gaps_and_agreement_raises_confidence():
    first = f"PAPELERIA SRL\nRNC: {THIRD}\nSUBTOTAL\nTOTAL\n"
    second = f"PAPELERIA SRL\nRNC: {THIRD}\nNCF: B0100000099\nSUBTOTAL 5,000.00\nITBIS 900.00\nTOTAL 5,900.00\n"
    out, f = read(first, alternates=[second])
    assert out["balanced"] and (f["ncf"], f["total"]) == ("B0100000099", "5900.00")
    conflict, _ = read(second.replace("0099", "0098"), alternates=[second])
    assert conflict["fields"]["ncf"]["confidence"] == "medium"                                # dos números distintos: a revisar


def test_pdf_words_are_grouped_by_row():
    words = [(50, 100, 90, 110, "Subtotal"), (50, 120, 90, 130, "Total"), (300, 101, 340, 111, "100.00"), (300, 121, 340, 131, "118.00")]
    assert rows_from_words(words) == "Subtotal   100.00\nTotal   118.00"


def test_garbage_never_breaks_the_reader():
    for text in ("", "|||| ,,,, ....", "9" * 5000, "Total Total Total\n" * 500, "1,1 2.2 3,3 " * 2000, "ﬁ ß İ ½ B0100000001 " * 50):
        extract(text, client_rnc=ME, today=TODAY)
