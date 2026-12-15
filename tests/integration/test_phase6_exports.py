"""Fase 6 — PDF de estados financieros y cotizaciones, y exportaciones preliminares 606/607."""
from io import BytesIO

from pypdf import PdfReader
from sqlalchemy import select

from app.models import AuditLog
from tests.integration.test_api_modules import SALE, cid, eq, mk_client  # noqa: F401  (cid es un fixture)


def _text(content: bytes) -> str:
    return " ".join(p.extract_text() for p in PdfReader(BytesIO(content)).pages)


def _scenario(api, cid):
    api.post("/transactions", json={**SALE, "taxable_amount": "1000.00"}, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "purchase", "ncf": "B0100000050", "third_party_rnc": "131313131", "taxable_amount": "400.00"}, client_id=cid)
    api.post("/cash-movements", json=dict(movement_date="2026-03-01", direction="inflow", category="Capital", description="x", amount="500"), client_id=cid)


# ------------------------------------------------------------------ PDF de estados financieros
def test_statements_pdf_matches_the_on_screen_numbers_and_is_audited(api, cid, db):
    _scenario(api, cid)
    params = dict(client_id=cid, date_from="2026-01-01", date_to="2026-06-30")
    screen = api.get("/financial-statements", **params).json()
    r = api.get("/financial-statements/pdf", **params)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert r.headers["content-disposition"].startswith('attachment; filename="Estados_financieros_101010101_2026-01-01_2026-06-30')
    text = _text(r.content)
    eq(screen["income_statement"]["profit_before_tax"], "600.00")
    for expected in ("Empresa A", "101010101", "RD$ 1,000.00", "RD$ 400.00", "RD$ 600.00", "01/01/2026 al 30/06/2026"):
        assert expected in text, expected
    assert "export" in {l.action for l in db.scalars(select(AuditLog)) if l.entity_type == "financial_statements_pdf"}


def test_statements_pdf_reports_the_imbalance(api, cid):
    _scenario(api, cid)
    api.post("/liabilities", json=dict(concept="Préstamo", amount="300"), client_id=cid)
    screen = api.get("/financial-statements", client_id=cid, date_to="2026-06-30").json()
    assert screen["balance_sheet"]["balanced"] is False
    text = _text(api.get("/financial-statements/pdf", client_id=cid, date_to="2026-06-30").content)
    assert "Descuadre de" in text


def test_statements_pdf_requires_a_valid_active_client_and_period(api, cid, client):
    assert api.get("/financial-statements/pdf").status_code == 422                                  # sin client_id
    assert api.get("/financial-statements/pdf", client_id="00000000-0000-0000-0000-000000000000").status_code == 404
    assert api.get("/financial-statements/pdf", client_id=cid, date_from="2026-05-01", date_to="2026-01-01").status_code == 422
    client.cookies.clear()
    assert client.get("/api/v1/financial-statements/pdf", params={"client_id": cid}).status_code == 401


def test_statements_pdf_of_archived_client_is_not_available(api, cid):
    assert api.post(f"/clients/{cid}/archive").status_code in (200, 204)
    assert api.get("/financial-statements/pdf", client_id=cid).status_code == 404


def test_statements_pdf_escapes_hostile_client_name(api):
    cid = api.post("/clients", json=dict(legal_name='<b>Evil</b> <img src="/etc/passwd"/>', rnc="202020202", tax_regime="x", phone="809")).json()["id"]
    r = api.get("/financial-statements/pdf", client_id=cid)
    assert r.status_code == 200 and '<img src="/etc/passwd"/>' in _text(r.content)


# ------------------------------------------------------------------ PDF de cotizaciones
def _quotation(api, cid, number="COT-1"):
    body = dict(quotation_number=number, issue_date="2026-03-01", tax_amount="23.40",
                items=[dict(description="Servicio A", quantity="2", unit_price="50.00"), dict(description="Servicio B", quantity="1", unit_price="30")])
    r = api.post("/quotations", json=body, client_id=cid)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_quotation_pdf_contains_lines_and_totals(api, cid, db):
    qid = _quotation(api, cid)
    r = api.get(f"/quotations/{qid}/pdf", client_id=cid)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-disposition"] == 'attachment; filename="Cotizacion_COT-1.pdf"'
    text = _text(r.content)
    for expected in ("Cotización COT-1", "Servicio A", "Servicio B", "RD$ 130.00", "RD$ 23.40", "RD$ 153.40"):
        assert expected in text, expected
    assert "quotation_pdf" in {l.entity_type for l in db.scalars(select(AuditLog))}


def test_quotation_pdf_never_crosses_clients(api, cid):
    qid = _quotation(api, cid)
    other = mk_client(api, "Empresa B", "202020202")
    assert api.get(f"/quotations/{qid}/pdf", client_id=other).status_code == 404


# ------------------------------------------------------------------ 606 / 607 preliminares
def test_export_totals_reconcile_with_included_and_omitted_rows(api, cid):
    buy = {**SALE, "type": "purchase", "third_party_rnc": "131313131", "purchase_class": "09", "payment_method": "01"}
    api.post("/transactions", json=buy, client_id=cid)                                                       # incluida: 1000 + 180
    api.post("/transactions", json={**buy, "ncf": "B0100000002", "third_party_rnc": None, "taxable_amount": "200.00"}, client_id=cid)  # omitida: 200 + 36
    check = api.get("/taxes/606/check", client_id=cid).json()
    eq(check["totals_included"]["billed"], "1000.00"); eq(check["totals_included"]["itbis"], "180.00")
    eq(check["totals_omitted"]["billed"], "200.00"); eq(check["totals_omitted"]["itbis"], "36.00")
    summary = api.get("/taxes/summary", client_id=cid).json()
    eq(summary["itbis_advanced"], "216.00")   # = incluida + omitida: nada se pierde sin avisar


def test_export_excel_template_has_the_control_layout(api, cid):
    from openpyxl import load_workbook

    api.post("/transactions", json={**SALE, "type": "purchase", "third_party_rnc": "131313131", "third_party_name": "Proveedor Ñandú",
                                    "purchase_class": "02", "payment_method": "03", "services_amount": "400.00"}, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "expense", "ncf": None}, client_id=cid)
    dl = api.get("/taxes/606/download", client_id=cid, format="xlsx", date_from="2026-02-01", date_to="2026-02-28")
    assert dl.status_code == 200 and dl.headers["content-disposition"] == 'attachment; filename="Control_606_101010101_202602.xlsx"'
    wb = load_workbook(BytesIO(dl.content))
    ws = wb["RELACION 606"]
    assert ws["B2"].value == "RNC" and ws["E2"].value == "NCF" and ws["Z2"].value == "FORMA DE PAGO"
    row = {ws.cell(2, c).value: ws.cell(3, c).value for c in range(1, ws.max_column + 1)}
    assert row["CONTRIBUYENTE"] == "Proveedor Ñandú" and row["TIPO"].startswith("02-GASTOS POR TRABAJOS")
    assert row["FECHA COMPROBANTE"] == 202602 and row["Dia"] == 10
    assert row["MONTO FACTURADO EN SERVICIOS"] == 400 and row["MONTO FACTURADO EN BIENES"] == 600
    assert row["TOTAL MONTO FACTURADO"] == "=K3+L3" and row["FORMA DE PAGO"].startswith("03-")
    assert "Falta el NCF" in (ws.cell(4, 27).value or "")                    # la fila incompleta aparece con su observación
    assert "CONFIG" in wb.sheetnames


def test_export_neutralizes_spreadsheet_formulas(api, cid):
    """Un NCF o RNC que empiece por = + - @ se abriría como fórmula en Excel. Debe rechazarse al capturar o neutralizarse al exportar."""
    for field, value in (("third_party_rnc", "=1+1"), ("ncf", "=HYPERLINK(\"http://x\")")):
        r = api.post("/transactions", json={**SALE, "type": "purchase", "third_party_rnc": "131313131", **{field: value}}, client_id=cid)
        if r.status_code == 201:
            csv = api.get("/taxes/606/download", client_id=cid).content.decode("utf-8-sig")
            assert "\r\n=" not in csv and ",=" not in csv
        else:
            assert r.status_code == 422
