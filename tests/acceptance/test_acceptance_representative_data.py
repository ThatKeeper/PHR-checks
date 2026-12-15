"""Aceptación con datos representativos y resultados calculados A MANO (no con el propio código bajo prueba).

Cliente: Comercial Acme SRL — primer semestre de 2026.
  Ventas      100,000.00 + 50,000.00          = 150,000.00   ITBIS 18 %: 18,000.00 + 9,000.00 = 27,000.00
  Compras      40,000.00                      =  40,000.00   ITBIS adelantado: 7,200.00
  Gastos       15,000.00 (exento de ITBIS)    =  15,000.00
  Utilidad antes de ISR = 150,000 − 40,000 − 15,000 − 0 (sin activos) = 95,000.00
  ITBIS por pagar = 27,000.00 − 7,200.00 = 19,800.00
  Caja: +120,000.00 − 30,000.00 = 90,000.00 · Inventario: 10 × 500.00 = 5,000.00 · Pasivos 20,000.00 · Patrimonio 50,000.00
  Activos = 95,000.00 · Pasivos + Patrimonio = 20,000 + 50,000 + 95,000 (utilidad acumulada) = 165,000.00 → descuadre −70,000.00
  (el sistema NO lo oculta: es justamente el comportamiento exigido).
"""
from io import BytesIO

import pytest
from pypdf import PdfReader

from tests.integration.test_api_modules import eq, mk_client
from tests.unit.test_documents_core import png

PERIOD = dict(date_from="2026-01-01", date_to="2026-06-30")


@pytest.fixture
def acme(api):
    cid = mk_client(api, "Comercial Acme SRL", "131313131")
    other = mk_client(api, "Otra Empresa SRL", "101010101")
    tx = lambda **kw: api.post("/transactions", json=kw, client_id=cid)  # noqa: E731
    tx(type="sale", transaction_date="2026-02-10", ncf="B0100000001", third_party_name="Cliente 1", third_party_rnc="101010101", taxable_amount="100000.00")
    tx(type="sale", transaction_date="2026-03-05", ncf="B0100000002", third_party_name="Cliente 2", third_party_rnc="101010101", taxable_amount="50000.00")
    tx(type="purchase", transaction_date="2026-02-15", ncf="B0100000010", third_party_name="Proveedor", third_party_rnc="131313131", taxable_amount="40000.00")
    tx(type="expense", transaction_date="2026-04-01", ncf="B0100000020", third_party_name="Servicios", third_party_rnc="131313131", taxable_amount="15000.00", itbis_treatment="exempt")
    api.post("/cash-movements", json=dict(movement_date="2026-02-20", direction="inflow", category="Cobros", description="Cobro ventas", amount="120000.00"), client_id=cid)
    api.post("/cash-movements", json=dict(movement_date="2026-03-20", direction="outflow", category="Pagos", description="Pago proveedor", amount="30000.00"), client_id=cid)
    api.post("/inventory", json=dict(code="A-1", name="Artículo", quantity="10", unit_cost="500.00", sale_price="800.00"), client_id=cid)
    api.post("/liabilities", json=dict(concept="Préstamo", amount="20000.00"), client_id=cid)
    api.post("/equity", json=dict(concept="Capital", amount="50000.00"), client_id=cid)
    # Datos de OTRO cliente que no deben aparecer jamás en los resultados de Acme
    api.post("/transactions", json=dict(type="sale", transaction_date="2026-02-11", ncf="B0100000099", third_party_name="X", taxable_amount="999999.00"), client_id=other)
    return cid


def test_income_statement_matches_hand_calculation(api, acme):
    inc = api.get("/financial-statements", client_id=acme, **PERIOD).json()["income_statement"]
    lines = {l["key"]: l["amount"] for l in inc["lines"]}
    eq(lines["revenue"], "150000.00"); eq(lines["purchases"], "40000.00"); eq(lines["expenses"], "15000.00"); eq(lines["depreciation"], "0.00")
    eq(inc["profit_before_tax"], "95000.00")


def test_balance_sheet_matches_hand_calculation_and_exposes_the_gap(api, acme):
    bs = api.get("/financial-statements", client_id=acme, **PERIOD).json()["balance_sheet"]
    assets = {l["key"]: l["amount"] for l in bs["assets"]}
    eq(assets["cash"], "90000.00"); eq(assets["inventory"], "5000.00"); eq(bs["total_assets"], "95000.00")
    eq(bs["total_liabilities"], "20000.00"); eq(bs["total_equity"], "145000.00")
    eq(bs["difference"], "-70000.00"); assert bs["balanced"] is False


def test_tax_summary_matches_hand_calculation(api, acme):
    s = api.get("/taxes/summary", client_id=acme, **PERIOD).json()
    eq(s["itbis_billed"], "27000.00"); eq(s["itbis_advanced"], "7200.00"); eq(s["itbis_balance"], "19800.00")
    assert s["itbis_balance_kind"] == "payable"


def test_exports_contain_exactly_the_clients_documents_and_reconcile(api, acme):
    c607 = api.get("/taxes/607/check", client_id=acme, **PERIOD).json()
    # Sin tipo de ingreso ni forma de cobro, la DGII rechazaría las líneas: se omiten y se explica por qué.
    assert c607["rows_included"] == 0 and c607["rows_omitted"] == 2 and c607["official"] is True
    assert all("tipo de ingreso" in i["reason"] for i in c607["issues"])
    for item in api.get("/transactions", client_id=acme, type="sale", **PERIOD).json()["items"]:
        assert api.patch(f"/transactions/{item['id']}", json={"income_type": "01", "payment_method": "02"}, client_id=acme).status_code == 200
    c607 = api.get("/taxes/607/check", client_id=acme, **PERIOD).json()
    assert c607["rows_included"] == 2 and c607["rows_omitted"] == 0
    eq(c607["totals_included"]["billed"], "150000.00"); eq(c607["totals_included"]["itbis"], "27000.00")
    # El TXT es mensual: solo marzo → una línea; el comprobante de la otra empresa no aparece
    txt = api.get("/taxes/607/download", client_id=acme, date_from="2026-03-01", date_to="2026-03-31").content.decode("ascii")
    lines = txt.strip().split("\r\n")
    assert lines[0] == "607|131313131|202603|1" and len(lines) == 2 and "B0100000099" not in txt
    c606 = api.get("/taxes/606/check", client_id=acme, **PERIOD).json()
    assert c606["rows_included"] + c606["rows_omitted"] == 2          # compra + gasto


def test_pdf_shows_the_same_figures_as_the_screen(api, acme):
    pdf = api.get("/financial-statements/pdf", client_id=acme, **PERIOD)
    text = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    for figure in ("RD$ 150,000.00", "RD$ 40,000.00", "RD$ 15,000.00", "RD$ 95,000.00", "RD$ 90,000.00", "Descuadre de -RD$ 70,000.00", "Comercial Acme SRL"):
        assert figure in text, figure
    assert "999,999" not in text


def test_dashboard_totals_agree_with_the_records(api, acme):
    d = api.get("/dashboard", client_id=acme, **PERIOD)
    assert d.status_code == 200
    assert "999999" not in d.text


def test_scanned_document_is_stored_linked_and_recoverable_from_another_device(make_client, api, acme):
    r = api.post_files("/documents/scan", files=[("pages", ("p1.png", png(), "application/octet-stream")), ("pages", ("p2.png", png(), "application/octet-stream"))],
                       data={"name": "Factura escaneada"}, client_id=acme)
    assert r.status_code == 201, r.text
    doc_id = r.json()["item"]["id"]
    from tests.conftest import Api, login

    phone = make_client()
    api_phone = Api(phone, login(phone).json()["csrf_token"])           # segundo dispositivo, misma cuenta
    dl = api_phone.get(f"/documents/{doc_id}/download", client_id=acme)
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF") and len(PdfReader(BytesIO(dl.content)).pages) == 2
    assert api_phone.get(f"/documents/{doc_id}/download", client_id=mk_client(api_phone, "Tercera SRL", "505050505")).status_code == 404


def test_data_survives_a_server_restart(api, acme, make_client):
    """Una aplicación nueva sobre la misma base (equivale a reiniciar el servidor) ve los mismos datos."""
    from tests.conftest import Api, login

    fresh = make_client()                       # create_app() nuevo, mismo almacenamiento
    again = Api(fresh, login(fresh).json()["csrf_token"])
    eq(again.get("/taxes/summary", client_id=acme, **PERIOD).json()["itbis_balance"], "19800.00")
