"""v1.7: el inventario se mueve solo con compras y ventas; producción, cuentas, créditos y gastos en texto libre."""
from datetime import date
from decimal import Decimal

import pytest

from app.services.ledger.suggest import parse_expense
from app.services.ledger.template_food import ACCOUNTS
from tests.integration.test_api_modules import mk_client


def tx(kind, lines=None, **over):
    body = {"type": kind, "transaction_date": "2026-03-10", "third_party_name": "Molinos SRL", "taxable_amount": "1000.00", "payment_method": "01"}
    if lines is not None:
        body["lines"] = lines
        body["taxable_amount"] = str(sum(Decimal(x["quantity"]) * Decimal(x["unit_price"]) for x in lines).quantize(Decimal("0.01")))
    return {**body, **over}


def line(name, qty, price, **over):
    return {"description": name, "quantity": str(qty), "unit_price": str(price), **over}


def stock(api, cid):
    return {i["name"]: (Decimal(i["quantity"]), Decimal(i["unit_cost"])) for i in api.get("/inventory", client_id=cid).json()["items"]}


def post(api, cid, path, body, status=201):
    r = api.post(path, json=body, client_id=cid)
    assert r.status_code == status, r.text
    return r.json()


def profit(api, cid):
    data = api.get("/financial-statements", client_id=cid, date_from="2026-01-01", date_to="2026-12-31").json()["income_statement"]
    return {x["key"]: Decimal(x["amount"]) for x in data["lines"]}


# ---------------------------------------------------------------- compras y ventas
def test_purchase_creates_items_and_sale_discounts_them_at_average_cost(api):
    cid = mk_client(api)
    saved = post(api, cid, "/transactions", tx("purchase", [line("Harina 50 lb", 10, "100")]))
    assert any("Se creó el artículo" in w["message"] for w in saved["warnings"]) and saved["item"]["lines"][0]["item_id"]
    post(api, cid, "/transactions", tx("purchase", [line("harina 50 LB", 10, "200")]))          # mismo artículo, otra escritura
    assert stock(api, cid) == {"Harina 50 lb": (Decimal(20), Decimal(150))}
    post(api, cid, "/transactions", tx("sale", [line("Harina 50 lb", 5, "300")], third_party_name="Colmado"))
    assert stock(api, cid)["Harina 50 lb"] == (Decimal(15), Decimal(150))
    lines = profit(api, cid)
    assert lines["inventory_capitalized"] == 3000 and lines["cost_of_sales"] == -750
    assert lines["profit_before_tax"] == 750                                                    # 1500 vendidos − 750 de costo


def test_kardex_shows_running_balance(api):
    cid = mk_client(api)
    item = post(api, cid, "/transactions", tx("purchase", [line("Azúcar", 8, "50")]))["item"]["lines"][0]["item_id"]
    post(api, cid, "/transactions", tx("sale", [line("Azúcar", 3, "90")], transaction_date="2026-03-12"))
    post(api, cid, f"/inventory/{item}/movements", {"kind": "waste", "quantity": "1", "movement_date": "2026-03-13", "notes": "Humedad"})
    rows = api.get(f"/inventory/{item}/movements", client_id=cid).json()["items"]
    assert [(r["kind"], Decimal(r["quantity"]), Decimal(r["balance"])) for r in rows] == [("waste", -1, 4), ("sale", -3, 5), ("purchase", 8, 8)]
    assert profit(api, cid)["inventory_waste"] == -50


def test_edit_and_delete_restore_the_stock(api):
    cid = mk_client(api)
    buy = post(api, cid, "/transactions", tx("purchase", [line("Leche", 10, "40")]))["item"]
    sell = post(api, cid, "/transactions", tx("sale", [line("Leche", 8, "70")]))["item"]
    r = api.patch(f"/transactions/{buy['id']}", json={"lines": [line("Leche", 12, "40", item_id=buy["lines"][0]["item_id"])]}, client_id=cid)
    assert r.status_code == 200 and stock(api, cid)["Leche"][0] == 4
    # No se puede dejar la compra por debajo de lo ya vendido, ni borrarla: nada cambia
    bad = api.patch(f"/transactions/{buy['id']}", json={"lines": [line("Leche", 5, "40", item_id=buy["lines"][0]["item_id"])]}, client_id=cid)
    assert bad.status_code == 422 and "faltan 3" in bad.text
    assert api.delete(f"/transactions/{buy['id']}", client_id=cid).status_code == 422 and stock(api, cid)["Leche"][0] == 4
    assert api.delete(f"/transactions/{sell['id']}", client_id=cid).status_code == 204 and stock(api, cid)["Leche"][0] == 12
    assert api.delete(f"/transactions/{buy['id']}", client_id=cid).status_code == 204 and stock(api, cid)["Leche"][0] == 0


def test_editing_other_fields_does_not_revalue_an_old_sale(api):
    cid = mk_client(api)
    post(api, cid, "/transactions", tx("purchase", [line("Sal", 10, "10")]))
    sale = post(api, cid, "/transactions", tx("sale", [line("Sal", 5, "30")]))["item"]
    post(api, cid, "/transactions", tx("purchase", [line("Sal", 5, "40")]))
    same = [{k: x[k] for k in ("description", "quantity", "unit_price", "item_id")} for x in sale["lines"]]
    assert api.patch(f"/transactions/{sale['id']}", json={"notes": "ok", "lines": same}, client_id=cid).status_code == 200
    assert profit(api, cid)["cost_of_sales"] == -50


def test_sale_without_stock_is_rejected_and_unknown_items_only_warn(api):
    cid = mk_client(api)
    post(api, cid, "/transactions", tx("purchase", [line("Queso", 2, "100")]))
    r = api.post("/transactions", json=tx("sale", [line("Queso", 3, "200")]), client_id=cid)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "lines" and "faltan 1" in r.text
    assert api.get("/transactions", type="sale", client_id=cid).json()["total"] == 0             # no queda a medias
    ok = post(api, cid, "/transactions", tx("sale", [line("Servicio de reparto", 1, "500")]))
    assert any("no está en el inventario" in w["message"] for w in ok["warnings"]) and stock(api, cid)["Queso"][0] == 2


def test_scanned_sale_always_reaches_the_inventory(api):
    """Escáner: lo vendido que no existía se crea; si no alcanza, se rechaza con código propio y, confirmado, se cubre."""
    cid = mk_client(api)
    r = post(api, cid, "/transactions", tx("sale", [line("Bizcocho", 4, "50")], stock_policy="create"))
    item = r["item"]["lines"][0]["item_id"]
    assert item and any("Se creó el artículo" in w["message"] for w in r["warnings"]) and stock(api, cid)["Bizcocho"] == (0, 0)
    rows = api.get(f"/inventory/{item}/movements", client_id=cid).json()["items"]
    assert sorted((m["kind"], Decimal(m["quantity"])) for m in rows) == [("opening", 4), ("sale", -4)]
    more = tx("sale", [line("Bizcocho", 2, "50")], stock_policy="create")
    short = api.post("/transactions", json=more, client_id=cid)
    assert short.status_code == 422 and short.json()["error"]["code"] == "stock_shortage"
    covered = post(api, cid, "/transactions", {**more, "stock_policy": "cover"})["item"]
    assert stock(api, cid)["Bizcocho"][0] == 0
    # Editar la venta cubierta sigue funcionando y eliminarla deshace también su entrada
    assert api.patch(f"/transactions/{covered['id']}", json={"transaction_date": "2026-03-11"}, client_id=cid).status_code == 200
    assert api.delete(f"/transactions/{covered['id']}", client_id=cid).status_code == 204
    assert stock(api, cid)["Bizcocho"][0] == 0


def test_duplicate_ncf_points_to_the_existing_record_and_lines_can_be_added(api):
    cid = mk_client(api)
    by_hand = post(api, cid, "/transactions", tx("purchase", ncf="B0100000077", third_party_rnc="101010101"))["item"]
    body = tx("purchase", [line("Mantequilla", 10, "100")], ncf="B0100000077", third_party_rnc="101010101")
    dup = api.post("/transactions", json=body, client_id=cid)
    detail = dup.json()["error"]["details"][0]
    assert dup.status_code == 422 and dup.json()["error"]["code"] == "duplicate_ncf" and detail["existing"]["id"] == by_hand["id"]
    assert api.patch(f"/transactions/{by_hand['id']}", json={"lines": body["lines"]}, client_id=cid).status_code == 200
    assert stock(api, cid)["Mantequilla"][0] == 10


def test_credit_note_returns_goods(api):
    cid = mk_client(api)
    post(api, cid, "/transactions", tx("purchase", [line("Yogurt", 10, "20")]))
    post(api, cid, "/transactions", tx("sale", [line("Yogurt", 6, "50")], ncf="B0100000001"))
    post(api, cid, "/transactions", tx("sale", [line("Yogurt", 2, "50")], ncf="B0400000001", modified_ncf="B0100000001", taxable_amount="-100.00"))
    assert stock(api, cid)["Yogurt"] == (Decimal(6), Decimal(20))


def test_small_unit_costs_keep_their_value(api):
    cid = mk_client(api)
    post(api, cid, "/transactions", tx("purchase", [line("Etiqueta", 1000, "0.035", category="packaging")]))
    item = api.get("/inventory", client_id=cid).json()["items"][0]
    assert item["unit_cost"] == "0.035" and item["subtotal"] == "35.00" and item["code"] == "EMP-0001"


def test_inventory_is_isolated_between_clients(api):
    a, b = mk_client(api), mk_client(api, name="Empresa B SRL", rnc="131987656")
    item = post(api, a, "/transactions", tx("purchase", [line("Pan", 5, "10")]))["item"]["lines"][0]["item_id"]
    assert api.post("/transactions", json=tx("sale", [line("Pan", 1, "20", item_id=item)]), client_id=b).status_code == 422
    assert api.get(f"/inventory/{item}/movements", client_id=b).status_code == 404


def test_items_with_history_cannot_be_deleted_but_fresh_ones_can(api):
    cid = mk_client(api)
    used = post(api, cid, "/transactions", tx("purchase", [line("Pan", 5, "10")]))["item"]["lines"][0]["item_id"]
    assert api.delete(f"/inventory/{used}", client_id=cid).status_code == 409
    fresh = post(api, cid, "/inventory", {"name": "Nuevo", "quantity": "3", "unit_cost": "5"})
    assert fresh["code"] == "ART-0002" and api.delete(f"/inventory/{fresh['id']}", client_id=cid).status_code == 204


# ---------------------------------------------------------------- producción
def test_production_consumes_materials_and_costs_the_finished_product(api):
    cid = mk_client(api)
    ids = {x["description"]: x["item_id"] for x in post(api, cid, "/transactions", tx("purchase", [
        line("Harina", 100, "20", category="raw_material"), line("Funda", 500, "1", category="packaging")]))["item"]["lines"]}
    order = {"order_date": "2026-03-11", "item_name": "Pan de molde", "quantity": "200", "lot": "L-1", "labor_cost": "300.00", "overhead_cost": "100.00",
             "materials": [{"item_id": ids["Harina"], "quantity": "50"}, {"item_id": ids["Funda"], "quantity": "200"}]}
    saved = post(api, cid, "/production", order)["item"]
    assert (saved["materials_cost"], saved["total_cost"], Decimal(saved["unit_cost"])) == ("1200.00", "1600.00", 8)
    assert stock(api, cid) == {"Harina": (50, 20), "Funda": (300, 1), "Pan de molde": (200, 8)}
    post(api, cid, "/transactions", tx("sale", [line("Pan de molde", 50, "15")]))
    lines = profit(api, cid)
    assert lines["cost_of_sales"] == -400 and lines["production_absorbed"] == 400
    assert api.delete(f"/production/{saved['id']}", client_id=cid).status_code == 422          # ya se vendió una parte
    too_many = {**order, "materials": [{"item_id": ids["Harina"], "quantity": "51"}]}
    assert api.post("/production", json=too_many, client_id=cid).status_code == 422
    again = post(api, cid, "/production", {**order, "quantity": "10", "materials": [{"item_id": ids["Harina"], "quantity": "5"}]})["item"]
    assert api.delete(f"/production/{again['id']}", client_id=cid).status_code == 204 and stock(api, cid)["Harina"][0] == 50


# ---------------------------------------------------------------- catálogo de cuentas
def test_food_template_restores_the_codes_of_the_spreadsheet(api):
    codes = {c: n for c, n, *_ in ACCOUNTS}
    assert len(codes) == 54 and codes["1.1.02.99"].startswith("Provisión") and codes["7.1.04"].startswith("Gastos No Deducibles")
    cid = mk_client(api)
    assert post(api, cid, "/accounts/template/food", {}, 200) == {"added": 54}
    assert post(api, cid, "/accounts/template/food", {}, 200) == {"added": 0}
    rows = api.get("/accounts", limit="200", client_id=cid).json()["items"]
    assert [r["code"] for r in rows[:5]] == ["1.1", "1.1.01", "1.1.02", "1.1.02.99", "1.1.03"]


def test_account_rules_and_summary(api):
    cid = mk_client(api)
    assert api.post("/transactions", json=tx("expense", account_code="7.1.01"), client_id=cid).status_code == 422      # sin catálogo
    post(api, cid, "/accounts/template/food", {}, 200)
    assert api.post("/transactions", json=tx("expense", account_code="7.1"), client_id=cid).status_code == 422          # es un grupo
    post(api, cid, "/transactions", tx("expense", account_code="7.1.01"))
    post(api, cid, "/transactions", tx("expense", account_code="7.1.04", taxable_amount="200.00"))
    post(api, cid, "/transactions", tx("expense", taxable_amount="50.00"))
    data = api.get("/accounts/summary", client_id=cid, date_from="2026-01-01", date_to="2026-12-31").json()
    amounts = {a["code"]: Decimal(a["amount"]) for a in data["items"]}
    assert amounts["7.1.01"] == 1000 and amounts["7.1"] == 1200 and amounts["1.1.10"] == Decimal("225.00")
    assert {u["label"]: u["amount"] for u in data["unassigned"]} == {"Gastos sin cuenta": "50.00"}
    summary = api.get("/taxes/summary", client_id=cid, date_from="2026-01-01", date_to="2026-12-31").json()
    assert summary["non_deductible"] == "200.00"
    used = next(a for a in data["items"] if a["code"] == "7.1.01")
    assert api.delete(f"/accounts/{used['id']}", client_id=cid).status_code == 409
    assert api.post("/accounts", json={"code": "7.1.01", "name": "x", "group_key": "expense", "nature": "debit"}, client_id=cid).status_code == 422
    assert api.post("/accounts", json={"code": "abc", "name": "x", "group_key": "expense", "nature": "debit"}, client_id=cid).status_code == 422


# ---------------------------------------------------------------- gastos en texto libre
TODAY = date(2026, 12, 21)


@pytest.mark.parametrize("text,concept,amount,day,method,account", [
    ("Combustible del camión 2,500 con tarjeta ayer", "Combustible del camión", "2500.00", "2026-12-20", "03", "7.1.01"),
    ("luz de noviembre RD$ 14,350.75 transferencia", "Luz de noviembre", "14350.75", None, "02", "7.1.02"),
    ("Multa DGII 3 mil", "Multa DGII", "3000.00", None, None, "7.1.04"),
    ("2 cajas de papel 850 pesos efectivo 15/12", "2 cajas de papel", "850.00", "2026-12-15", "01", None),
    ("almuerzo reunión", "Almuerzo reunión", None, None, None, "7.1.02"),
])
def test_free_text_expense(text, concept, amount, day, method, account):
    out = parse_expense(text, TODAY)
    assert out["concept"] == concept and out["payment_method"] == method and out["account_code"] == account
    assert (str(out["amount"]) if out["amount"] else None) == amount and (out["date"].isoformat() if out["date"] else None) == day


def test_expense_may_have_only_a_concept_but_sales_need_a_party(api):
    cid = mk_client(api)
    body = {"type": "expense", "transaction_date": "2026-03-10", "taxable_amount": "0.00", "exempt_amount": "300.00", "concept": "Peaje"}
    item = post(api, cid, "/transactions", body)["item"]
    assert item["third_party_name"] == "Sin proveedor" and item["concept"] == "Peaje"
    assert api.get("/transactions", type="expense", q="peaje", client_id=cid).json()["total"] == 1
    for kind in ("sale", "purchase"):
        r = api.post("/transactions", json={**body, "type": kind}, client_id=cid)
        assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "third_party_name"


# ---------------------------------------------------------------- por cobrar y por pagar
def test_receivables_with_partial_payment_and_cash(api):
    cid = mk_client(api)
    sale = post(api, cid, "/transactions", tx("sale", payment_method="04", ncf="B0100000009"))["item"]
    data = api.get("/credit", kind="receivable", as_of="2026-05-01", client_id=cid).json()
    assert data["totals"]["balance"] == "1180.00" and data["aging"]["31-60"] == "1180.00"
    url = f"/credit/{sale['id']}/settlements"
    assert api.post(url, json={"settlement_date": "2026-04-01", "amount": "1180.01"}, client_id=cid).status_code == 422
    paid = post(api, cid, url, {"settlement_date": "2026-04-01", "amount": "500.00"})
    assert api.get("/credit", kind="receivable", as_of="2026-05-01", client_id=cid).json()["totals"]["balance"] == "680.00"
    cash = api.get("/cash-movements", client_id=cid).json()["items"]
    assert [(c["direction"], c["amount"]) for c in cash] == [("inflow", "500.00")]
    assert api.delete(f"/transactions/{sale['id']}", client_id=cid).status_code == 409
    assert api.delete(f"{url}/{paid['id']}", client_id=cid).status_code == 204
    assert api.get("/cash-movements", client_id=cid).json()["items"] == []
    post(api, cid, "/transactions", tx("sale", ncf="B0400000001", modified_ncf="B0100000009", taxable_amount="-1000.00"))
    assert api.get("/credit", kind="receivable", as_of="2026-05-01", client_id=cid).json()["totals"]["balance"] == "0.00"


# ---------------------------------------------------------------- contribuyentes mientras se escribe
def test_taxpayer_suggestions_while_typing(api):
    for rnc, name in (("101541377", "Ferretería El Martillo SRL"), ("101549999", "Farmacia Central"), ("131000001", "Martillo & Clavo_1 SRL")):
        api.post("/taxpayers", json={"rnc": rnc, "name": name})
    ask = lambda q: [t["rnc"] for t in api.get("/taxpayers/suggest", q=q).json()["items"]]      # noqa: E731
    assert ask("1015") == ["101541377", "101549999"] and ask("1-01-541") == ["101541377"] and ask("999") == []
    assert set(ask("martillo")) == {"101541377", "131000001"} and ask("srl martillo ferre") == ["101541377"]
    assert ask("%") == [] and ask("_1") == ["131000001"]
    batch = api.post("/taxpayers/batch", json={"rows": [["131000002", "DE LA DGII"], ["101541377", "OFICIAL"], ["x", "mal"]]})
    assert batch.json() == {"added": 1, "updated": 0, "skipped": 2}                             # lo escrito a mano no se pisa


def test_party_defaults_remember_the_last_choice(api):
    cid = mk_client(api)
    assert api.get("/transactions/party-defaults", type="expense", rnc="101541377", client_id=cid).json() == {"found": False}
    post(api, cid, "/transactions", tx("expense", third_party_rnc="101541377", payment_method="02", purchase_class="03", concept="Alquiler"))
    last = api.get("/transactions/party-defaults", type="expense", rnc="1-01-54137-7", client_id=cid).json()
    assert (last["payment_method"], last["purchase_class"], last["concept"]) == ("02", "03", "Alquiler")
