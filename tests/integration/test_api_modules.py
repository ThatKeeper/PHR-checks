"""Módulos contables vía API: cálculo en el servidor, aislamiento, borrado, informes y exportación."""
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app.models import AuditLog, Transaction

SALE = dict(type="sale", transaction_date="2026-02-10", ncf="B0100000001", third_party_name="Cliente X", taxable_amount="1000.00")


def mk_client(api, name="Empresa A", rnc="101010101"):
    r = api.post("/clients", json=dict(legal_name=name, rnc=rnc, tax_regime="x", phone="809"))
    assert r.status_code == 201
    return r.json()["id"]


@pytest.fixture
def cid(api):
    return mk_client(api)


def eq(value, expected):
    assert D(str(value)) == D(expected), f"{value} != {expected}"


# ------------------------------------------------------------------ transacciones
def test_server_computes_itbis_and_total(api, cid):
    r = api.post("/transactions", json=SALE, client_id=cid)
    assert r.status_code == 201
    item = r.json()["item"]
    eq(item["itbis_amount"], "180.00"); eq(item["total_amount"], "1180.00"); eq(item["itbis_rate"], "18.00")
    assert item["itbis_treatment"] == "rate"

    ex = api.post("/transactions", json={**SALE, "ncf": None, "itbis_treatment": "exempt"}, client_id=cid).json()["item"]
    eq(ex["itbis_amount"], "0.00"); eq(ex["total_amount"], "1000.00"); assert ex["itbis_treatment"] == "exempt"

    man = api.post("/transactions", json={**SALE, "ncf": None, "itbis_treatment": "manual", "itbis_amount": "75.50", "exempt_amount": "10.00"}, client_id=cid).json()["item"]
    eq(man["total_amount"], "1085.50"); assert man["itbis_treatment"] == "manual"
    assert api.post("/transactions", json={**SALE, "itbis_treatment": "manual"}, client_id=cid).status_code == 422


def test_client_cannot_force_derived_values(api, cid):
    r = api.post("/transactions", json={**SALE, "total_amount": "1.00"}, client_id=cid)
    assert r.status_code == 422  # campos derivados no se aceptan desde el navegador


def test_default_itbis_rate_is_configurable(api, cid):
    assert D(api.get("/settings/tax").json()["itbis_default_rate"]) == D("18")
    assert api.put("/settings/tax", json={"itbis_default_rate": "16.00", "isr_rate": None}).status_code == 200
    eq(api.post("/transactions", json=SALE, client_id=cid).json()["item"]["itbis_amount"], "160.00")
    assert api.put("/settings/tax", json={"itbis_default_rate": "150"}).status_code == 422


def test_update_recomputes_and_changes_treatment(api, cid):
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    up = api.patch(f"/transactions/{tx['id']}", json={"taxable_amount": "2000.00"}, client_id=cid).json()["item"]
    eq(up["itbis_amount"], "360.00"); eq(up["total_amount"], "2360.00")
    up = api.patch(f"/transactions/{tx['id']}", json={"itbis_treatment": "exempt"}, client_id=cid).json()["item"]
    eq(up["itbis_amount"], "0.00"); eq(up["total_amount"], "2000.00")
    assert api.patch(f"/transactions/{tx['id']}", json={"third_party_name": None}, client_id=cid).status_code == 422


def test_ncf_cannot_be_repeated_with_the_rnc_of_its_issuer(api, cid):
    def post(body):
        return api.post("/transactions", json=body, client_id=cid)

    sale = post(SALE).json()["item"]
    r = post({**SALE, "third_party_name": "Otro comprador", "third_party_rnc": "141414141"})     # en ventas lo emite el cliente
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "ncf"
    assert api.get("/transactions", type="sale", client_id=cid).json()["total"] == 1
    # En compras y gastos el NCF lo emite el proveedor: con otro RNC no es repetido
    buy = {**SALE, "type": "purchase", "third_party_rnc": "131313131"}
    first = post(buy).json()["item"]
    other = post({**buy, "third_party_rnc": "141414141"})
    assert other.status_code == 201 and other.json()["warnings"] == []
    assert post(buy).status_code == 422 and post({**buy, "type": "expense"}).status_code == 422
    # Sin RNC no se sabe de quién es: avisa, pero dos sin RNC sí son el mismo
    unknown = post({**buy, "third_party_rnc": None})
    assert unknown.status_code == 201 and unknown.json()["warnings"][0]["code"] == "duplicate_ncf"
    assert post({**buy, "third_party_rnc": None}).status_code == 422
    # Al editar: no se puede convertir en repetido, pero sí cambiar otros datos
    url = f"/transactions/{other.json()['item']['id']}"
    assert api.patch(url, json={"third_party_rnc": "131313131"}, client_id=cid).status_code == 422
    assert api.patch(url, json={"notes": "ok"}, client_id=cid).status_code == 200
    assert api.patch(f"/transactions/{sale['id']}", json={"ncf": SALE["ncf"], "notes": "ok"}, client_id=cid).status_code == 200
    # Eliminado el original, el NCF queda libre
    api.delete(f"/transactions/{first['id']}", client_id=cid)
    assert post(buy).status_code == 201


def test_old_duplicates_can_still_be_edited(api, cid):
    from app.core.database import SessionLocal
    from app.models import Transaction

    a = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    b = api.post("/transactions", json={**SALE, "ncf": "B0100000777"}, client_id=cid).json()["item"]
    with SessionLocal() as db:      # repetido guardado antes de esta regla
        db.query(Transaction).filter(Transaction.ncf == "B0100000777").update({"ncf": a["ncf"]})
        db.commit()
    r = api.patch(f"/transactions/{b['id']}", json={"notes": "revisado", "ncf": a["ncf"]}, client_id=cid)
    assert r.status_code == 200 and r.json()["warnings"][0]["code"] == "duplicate_ncf"


def test_list_filters_totals_and_validation(api, cid):
    api.post("/transactions", json=SALE, client_id=cid)
    api.post("/transactions", json={**SALE, "ncf": "B0100000002", "transaction_date": "2026-03-05", "third_party_name": "Otro SA"}, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "purchase", "ncf": "B0100000009"}, client_id=cid)

    r = api.get("/transactions", type="sale", client_id=cid).json()
    assert r["total"] == 2 and r["totals"]["count"] == 2
    eq(r["totals"]["taxable_amount"], "2000.00"); eq(r["totals"]["itbis_amount"], "360.00"); eq(r["totals"]["total_amount"], "2360.00")
    assert [t["transaction_date"] for t in r["items"]] == ["2026-03-05", "2026-02-10"]

    feb = api.get("/transactions", type="sale", client_id=cid, date_from="2026-02-01", date_to="2026-02-28").json()
    assert feb["total"] == 1
    assert api.get("/transactions", type="sale", client_id=cid, q="otro").json()["total"] == 1
    assert api.get("/transactions", type="sale", client_id=cid, date_from="2026-05-01", date_to="2026-01-01").status_code == 422
    assert api.get("/transactions", client_id=cid).status_code == 422  # falta type
    assert api.get("/transactions", type="sale", client_id=cid, limit=1).json()["items"].__len__() == 1


def test_delete_requires_confirmation_in_ui_but_works_in_api_and_is_audited(api, cid, db):
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    assert api.delete(f"/transactions/{tx['id']}", client_id=cid).status_code == 204
    assert api.get("/transactions", type="sale", client_id=cid).json()["total"] == 0
    assert db.scalars(select(Transaction)).all() == []
    assert "delete" in {l.action for l in db.scalars(select(AuditLog).where(AuditLog.entity_type == "transaction"))}
    assert api.delete(f"/transactions/{tx['id']}", client_id=cid).status_code == 404


def test_isolation_through_the_api(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    tx = api.post("/transactions", json=SALE, client_id=a).json()["item"]
    assert api.get("/transactions", type="sale", client_id=b).json()["total"] == 0
    assert api.patch(f"/transactions/{tx['id']}", json={"notes": "x"}, client_id=b).status_code == 404
    assert api.delete(f"/transactions/{tx['id']}", client_id=b).status_code == 404
    assert api.get("/transactions", type="sale", client_id=str(uuid.uuid4())).status_code == 404
    assert api.get("/transactions", type="sale", client_id=a).json()["total"] == 1


# ------------------------------------------------------------------ inventario
def test_inventory(api, cid):
    item = dict(code="A1", name="Tornillo", quantity="10", unit_cost="2.50", sale_price="4.00")
    created = api.post("/inventory", json=item, client_id=cid)
    assert created.status_code == 201
    eq(created.json()["subtotal"], "25.00")
    assert api.post("/inventory", json={**item, "code": "a1"}, client_id=cid).status_code == 422  # código repetido
    api.post("/inventory", json={**item, "code": "B2", "quantity": "3", "unit_cost": "10"}, client_id=cid)
    listing = api.get("/inventory", client_id=cid).json()
    eq(listing["totals"]["inventory_value"], "55.00"); assert listing["total"] == 2
    assert api.post("/inventory", json={**item, "code": "C3", "quantity": "-1"}, client_id=cid).status_code == 422

    iid = created.json()["id"]
    assert api.post(f"/inventory/{iid}/archive", client_id=cid).json()["archived_at"]
    assert api.get("/inventory", client_id=cid).json()["total"] == 1
    assert api.post("/inventory", json=item, client_id=cid).status_code == 201  # el archivado libera el código
    assert api.post(f"/inventory/{iid}/restore", client_id=cid).status_code == 422  # ahora choca
    assert api.delete(f"/inventory/{iid}", client_id=cid).status_code == 204


# ------------------------------------------------------------------ activos fijos
def test_fixed_assets_depreciation(api, cid):
    body = dict(name="Camión", acquisition_date="2026-01-01", cost="36000.00", useful_life_years="3")
    r = api.post("/assets", json=body, client_id=cid)
    assert r.status_code == 201
    lst = api.get("/assets", client_id=cid, as_of="2026-12-31").json()
    row = lst["items"][0]
    eq(row["accumulated_depreciation"], "11000.00"); eq(row["book_value"], "25000.00"); eq(row["monthly_depreciation"], "1000.00")
    eq(lst["totals"]["book_value"], "25000.00")
    assert api.post("/assets", json={**body, "residual_value": "40000"}, client_id=cid).status_code == 422
    assert api.patch(f"/assets/{row['id']}", json={"residual_value": "99999"}, client_id=cid).status_code == 422
    assert api.post(f"/assets/{row['id']}/archive", client_id=cid).status_code == 200
    assert api.get("/assets", client_id=cid).json()["total"] == 0
    assert api.delete(f"/assets/{row['id']}", client_id=cid).status_code == 204


# ------------------------------------------------------------------ pasivos y patrimonio
@pytest.mark.parametrize("path", ["/liabilities", "/equity"])
def test_liabilities_and_equity(api, cid, path):
    created = api.post(path, json=dict(concept="Préstamo", amount="500.00"), client_id=cid)
    assert created.status_code == 201
    api.post(path, json=dict(concept="Otro", amount="250.50", effective_date="2026-01-31"), client_id=cid)
    lst = api.get(path, client_id=cid).json()
    eq(lst["totals"]["amount"], "750.50"); assert lst["total"] == 2
    upd = api.patch(f"{path}/{created.json()['id']}", json={"amount": "600"}, client_id=cid)
    eq(upd.json()["amount"], "600.00")
    assert api.delete(f"{path}/{created.json()['id']}", client_id=cid).status_code == 204
    assert api.get(path, client_id=cid, q="otro").json()["total"] == 1


# ------------------------------------------------------------------ flujo de caja
def test_cash_flow_summary_and_filters(api, cid):
    mov = lambda d, dr, amt, cat="Ventas": dict(movement_date=d, direction=dr, category=cat, description="x", amount=amt)
    api.post("/cash-movements", json=mov("2026-01-10", "inflow", "1000"), client_id=cid)
    api.post("/cash-movements", json=mov("2026-02-05", "inflow", "300", "Cobros"), client_id=cid)
    api.post("/cash-movements", json=mov("2026-02-20", "outflow", "120.50", "Pagos"), client_id=cid)
    assert api.post("/cash-movements", json=mov("2026-02-20", "outflow", "0"), client_id=cid).status_code == 422

    feb = api.get("/cash-movements", client_id=cid, date_from="2026-02-01", date_to="2026-02-28").json()
    s = feb["summary"]
    eq(s["opening_balance"], "1000.00"); eq(s["inflows"], "300.00"); eq(s["outflows"], "120.50"); eq(s["closing_balance"], "1179.50")
    assert feb["source"] == "recorded" and set(feb["categories"]) == {"Ventas", "Cobros", "Pagos"}
    assert api.get("/cash-movements", client_id=cid, category="Pagos").json()["total"] == 1
    assert api.get("/cash-movements", client_id=cid, direction="inflow").json()["total"] == 2
    assert "accrual_reference" in feb


# ------------------------------------------------------------------ estados financieros e impuestos
def _scenario(api, cid):
    api.post("/transactions", json={**SALE, "taxable_amount": "1000.00"}, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "purchase", "ncf": "B0100000050", "third_party_rnc": "131313131", "taxable_amount": "400.00"}, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "expense", "ncf": "B0100000060", "third_party_rnc": "131313131", "taxable_amount": "100.00"}, client_id=cid)
    api.post("/assets", json=dict(name="Equipo", acquisition_date="2026-01-01", cost="12000.00", useful_life_years="1"), client_id=cid)
    api.post("/inventory", json=dict(code="I1", name="Art", quantity="10", unit_cost="5"), client_id=cid)
    api.post("/cash-movements", json=dict(movement_date="2026-03-01", direction="inflow", category="Capital", description="x", amount="500"), client_id=cid)
    api.post("/liabilities", json=dict(concept="Préstamo", amount="300"), client_id=cid)
    api.post("/equity", json=dict(concept="Capital", amount="1000"), client_id=cid)


def test_financial_statements_show_formulas_and_report_the_gap(api, cid):
    _scenario(api, cid)
    r = api.get("/financial-statements", client_id=cid, date_from="2026-01-01", date_to="2026-06-30")
    assert r.status_code == 200
    data = r.json()
    inc = {l["key"]: l for l in data["income_statement"]["lines"]}
    eq(inc["revenue"]["amount"], "1000.00"); eq(inc["purchases"]["amount"], "400.00"); eq(inc["expenses"]["amount"], "100.00")
    eq(inc["depreciation"]["amount"], "5000.00"); eq(data["income_statement"]["profit_before_tax"], "-4500.00")
    assert all(l["formula"] for l in data["income_statement"]["lines"])

    bs = data["balance_sheet"]
    assets = {l["key"]: l for l in bs["assets"]}
    eq(assets["cash"]["amount"], "500.00"); eq(assets["inventory"]["amount"], "50.00"); eq(assets["fixed_assets_net"]["amount"], "7000.00")
    eq(bs["total_assets"], "7550.00"); eq(bs["total_liabilities"], "300.00"); eq(bs["total_equity"], "-3500.00")
    # 7550 − (300 − 3500) = 10750 → NO se fuerza el cuadre
    eq(bs["difference"], "10750.00"); assert bs["balanced"] is False
    assert data["generated_at"] and data["period"]["date_to"] == "2026-06-30"


def test_empty_client_statements_balance_at_zero(api, cid):
    data = api.get("/financial-statements", client_id=cid).json()
    assert data["balance_sheet"]["balanced"] is True
    eq(data["income_statement"]["profit_before_tax"], "0.00")


def test_tax_summary_and_isr_needs_configured_rate(api, cid):
    _scenario(api, cid)
    s = api.get("/taxes/summary", client_id=cid, date_from="2026-01-01", date_to="2026-06-30").json()
    eq(s["itbis_billed"], "180.00"); eq(s["itbis_advanced"], "90.00"); eq(s["itbis_balance"], "90.00")
    assert s["itbis_balance_kind"] == "payable" and s["isr_estimated"] is None and s["isr_rate"] is None
    assert s["vouchers"]["sale"]["vouchers"] == 1

    api.put("/settings/tax", json={"itbis_default_rate": "18", "isr_rate": "10"})
    s = api.get("/taxes/summary", client_id=cid, date_from="2026-01-01", date_to="2026-06-30").json()
    eq(s["isr_estimated"], "0.00")  # utilidad negativa → sin ISR estimado


def test_export_606_lists_omitted_rows_with_their_reason(api, cid, db):
    buy = {**SALE, "type": "purchase", "third_party_rnc": "131313131", "purchase_class": "09", "payment_method": "01"}
    api.post("/transactions", json=buy, client_id=cid)
    api.post("/transactions", json={**buy, "ncf": "B0100000002", "third_party_rnc": None}, client_id=cid)  # sin RNC
    api.post("/transactions", json={**buy, "ncf": None}, client_id=cid)  # sin NCF

    check = api.get("/taxes/606/check", client_id=cid, date_from="2026-02-01", date_to="2026-02-28").json()
    assert check["official"] is True and check["rows_included"] == 1 and check["rows_omitted"] == 2
    assert check["period"] == "202602" and check["txt_ready"] is True
    reasons = " ".join(i["reason"] for i in check["issues"])
    assert "Falta el NCF" in reasons and "Falta el RNC" in reasons

    dl = api.get("/taxes/606/download", client_id=cid, date_from="2026-02-01", date_to="2026-02-28")
    assert dl.status_code == 200 and dl.headers["content-type"].startswith("text/plain")
    assert dl.headers["content-disposition"] == 'attachment; filename="DGII_F_606_101010101_202602.TXT"'
    lines = dl.content.decode("ascii").strip().split("\r\n")
    assert lines == ["606|101010101|202602|1",
                     "131313131|1|09|B0100000001||20260210||0.00|1000.00|1000.00|180.00||||180.00||||||||01"]
    assert "export" in {l.action for l in db.scalars(select(AuditLog))}


def test_export_607_requires_income_type_and_collection(api, cid):
    api.post("/transactions", json={**SALE, "ncf": "B0200000001", "income_type": "01", "payment_method": "01"}, client_id=cid)
    api.post("/transactions", json={**SALE, "ncf": None, "income_type": "01", "payment_method": "01"}, client_id=cid)
    api.post("/transactions", json={**SALE, "ncf": "B0200000003"}, client_id=cid)                                   # sin tipo ni cobro
    api.post("/transactions", json={**SALE, "income_type": "01", "payment_method": "01"}, client_id=cid)            # B01 sin RNC
    check = api.get("/taxes/607/check", client_id=cid).json()
    assert check["rows_included"] == 1 and check["rows_omitted"] == 3
    assert any("crédito fiscal" in i["reason"] for i in check["issues"])
    assert check["txt_ready"] is False and check["period"] is None        # sin mes concreto no hay TXT
    assert api.get("/taxes/607/download", client_id=cid).status_code == 422
    assert api.get("/taxes/999/check", client_id=cid).status_code == 422


# ------------------------------------------------------------------ cotizaciones
def test_quotations_lifecycle(api, cid):
    body = dict(quotation_number="COT-1", issue_date="2026-03-01", tax_amount="23.40",
                items=[dict(description="Servicio A", quantity="2", unit_price="50.00"), dict(description="Servicio B", quantity="1", unit_price="30")])
    r = api.post("/quotations", json=body, client_id=cid)
    assert r.status_code == 201
    q = r.json()
    eq(q["subtotal"], "130.00"); eq(q["total"], "153.40")
    assert [i["description"] for i in q["items"]] == ["Servicio A", "Servicio B"]
    eq(q["items"][0]["line_total"], "100.00")

    assert api.post("/quotations", json=body, client_id=cid).status_code == 422  # número repetido
    assert api.post("/quotations", json={**body, "quotation_number": "X", "items": []}, client_id=cid).status_code == 422
    assert api.post("/quotations", json={**body, "quotation_number": "X", "valid_until": "2026-01-01"}, client_id=cid).status_code == 422

    new_items = [dict(description="Solo uno", quantity="3", unit_price="10")]
    up = api.patch(f"/quotations/{q['id']}", json={"items": new_items, "status": "enviada"}, client_id=cid).json()
    eq(up["subtotal"], "30.00"); eq(up["total"], "53.40"); assert len(up["items"]) == 1 and up["status"] == "enviada"
    only_tax = api.patch(f"/quotations/{q['id']}", json={"tax_amount": "0"}, client_id=cid).json()
    eq(only_tax["total"], "30.00")
    assert len(only_tax["items"]) == 1

    assert api.get(f"/quotations/{q['id']}", client_id=cid).json()["items"][0]["description"] == "Solo uno"
    assert api.post(f"/quotations/{q['id']}/archive", client_id=cid).json()["archived_at"]
    assert api.get("/quotations", client_id=cid).json()["total"] == 0
    assert api.post(f"/quotations/{q['id']}/restore", client_id=cid).status_code == 200
    assert api.delete(f"/quotations/{q['id']}", client_id=cid).status_code == 204
    assert api.get(f"/quotations/{q['id']}", client_id=cid).status_code == 404


def test_quotations_are_isolated_between_clients(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    body = dict(quotation_number="COT-1", issue_date="2026-03-01", items=[dict(description="x", quantity="1", unit_price="1")])
    qa = api.post("/quotations", json=body, client_id=a).json()
    assert api.post("/quotations", json=body, client_id=b).status_code == 201  # mismo número en otro cliente: permitido
    assert api.get(f"/quotations/{qa['id']}", client_id=b).status_code == 404
