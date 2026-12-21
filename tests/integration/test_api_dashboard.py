from decimal import Decimal as D

from tests.integration.test_api_modules import eq, mk_client

PERIOD = dict(date_from="2026-01-01", date_to="2026-03-31")


def tx(api, cid, type_, date_, amount, ncf=None, party="Proveedor A", rnc="131313131"):
    body = dict(type=type_, transaction_date=date_, third_party_name=party, taxable_amount=amount, ncf=ncf)
    if type_ != "sale":
        body["third_party_rnc"] = rnc
    assert api.post("/transactions", json=body, client_id=cid).status_code == 201


def scenario(api, cid):
    tx(api, cid, "sale", "2026-01-15", "1000.00", ncf="B0100000001")
    tx(api, cid, "sale", "2026-02-10", "2000.00")  # sin NCF → alerta
    tx(api, cid, "purchase", "2026-01-20", "400.00", ncf="B0100000010")
    tx(api, cid, "expense", "2026-02-05", "100.00", ncf="B0100000020", party="Proveedor A")
    tx(api, cid, "expense", "2026-03-05", "50.00", ncf="B0100000021", party="Proveedor B")
    api.post("/assets", json=dict(name="Equipo", acquisition_date="2026-01-01", cost="12000.00", useful_life_years="1"), client_id=cid)
    api.post("/cash-movements", json=dict(movement_date="2026-02-01", direction="inflow", category="Capital", description="x", amount="500"), client_id=cid)
    api.post("/inventory", json=dict(code="I1", name="Art", quantity="10", unit_cost="5"), client_id=cid)


def test_kpis_and_series_are_consistent(api):
    cid = mk_client(api)
    scenario(api, cid)
    d = api.get("/dashboard", client_id=cid, **PERIOD).json()
    k = d["kpis"]
    eq(k["sales"]["value"], "3000.00"); eq(k["purchases"]["value"], "400.00"); eq(k["expenses"]["value"], "150.00")
    eq(k["profit"]["value"], "450.00"); eq(k["margin_pct"]["value"], "15.0")
    eq(k["itbis_balance"]["value"], "441.00"); eq(k["cash_balance"]["value"], "500.00"); eq(k["inventory_value"]["value"], "50.00")

    assert d["keys"] == ["2026-01", "2026-02", "2026-03"] and d["period"]["granularity"] == "month"
    profits = [D(m["profit"]) for m in d["monthly"]]
    assert profits == [D("600"), D("900"), D("-1050")]
    assert sum(profits) == D(k["profit"]["value"])  # la serie suma exactamente el KPI
    assert sum(D(m["sales"]) for m in d["monthly"]) == D("3000")
    eq(d["monthly"][0]["margin_pct"], "60.0"); assert d["monthly"][2]["margin_pct"] is None  # sin ventas: sin margen
    eq(d["monthly"][0]["itbis_billed"], "180.00"); eq(d["monthly"][0]["itbis_advanced"], "72.00")

    assert [D(c["closing_balance"]) for c in d["cash"]] == [D("0"), D("500"), D("500")]
    eq(d["cash"][1]["inflows"], "500.00")


def test_previous_period_comparison(api):
    cid = mk_client(api)
    tx(api, cid, "sale", "2025-11-10", "1000.00", ncf="B0100000001")  # trimestre anterior
    tx(api, cid, "sale", "2026-02-10", "1500.00", ncf="B0100000002")
    d = api.get("/dashboard", client_id=cid, **PERIOD).json()
    assert d["previous_period"] == {"date_from": "2025-10-01", "date_to": "2025-12-31"}
    s = d["kpis"]["sales"]
    eq(s["value"], "1500.00"); eq(s["previous"], "1000.00"); eq(s["change"], "50.0"); assert s["change_kind"] == "pct"
    # Sin datos previos no se inventa una variación
    assert d["kpis"]["purchases"]["change"] is None


def test_expense_distribution_groups_by_party_with_others(api):
    cid = mk_client(api)
    for n in range(8):
        tx(api, cid, "expense", "2026-01-10", str(100 + n), ncf=f"B01000000{n:02d}", party=f"Proveedor {n}", rnc=f"13131313{n}")
    dist = api.get("/dashboard", client_id=cid, **PERIOD).json()["expense_distribution"]
    assert len(dist) == 7 and dist[-1]["name"] == "Otros"
    assert [D(x["amount"]) for x in dist[:2]] == [D("107"), D("106")]  # ordenado de mayor a menor
    eq(dist[-1]["amount"], "201.00")  # 100 + 101


def test_year_comparison_has_twelve_months_each(api):
    cid = mk_client(api)
    tx(api, cid, "sale", "2026-02-10", "700.00", ncf="B0100000001")
    tx(api, cid, "sale", "2025-02-12", "500.00", ncf="B0100000002")
    yc = api.get("/dashboard", client_id=cid, **PERIOD).json()["year_comparison"]
    assert yc["year"] == 2026 and yc["previous_year"] == 2025
    assert len(yc["sales"]["current"]) == 12 and len(yc["sales"]["previous"]) == 12
    eq(yc["sales"]["current"][1], "700.00"); eq(yc["sales"]["previous"][1], "500.00"); eq(yc["sales"]["current"][0], "0.00")


def test_alerts(api):
    cid = mk_client(api)
    scenario(api, cid)
    codes = {a["code"]: a for a in api.get("/dashboard", client_id=cid, **PERIOD).json()["alerts"]}
    assert codes["missing_ncf"]["count"] == 1 and codes["missing_ncf"]["level"] == "warning"
    assert "balance_gap" in codes and "isr_rate_missing" in codes
    api.put("/settings/tax", json={"itbis_default_rate": "18", "isr_rate": "25"})
    assert "isr_rate_missing" not in {a["code"] for a in api.get("/dashboard", client_id=cid, **PERIOD).json()["alerts"]}


def test_empty_client_and_default_period(api):
    cid = mk_client(api)
    d = api.get("/dashboard", client_id=cid).json()
    assert d["has_data"] is False and d["monthly"] and d["recent_documents"] == []
    eq(d["kpis"]["sales"]["value"], "0.00"); assert d["kpis"]["margin_pct"]["value"] is None
    assert api.get("/dashboard", client_id=cid, date_from="2026-05-01", date_to="2026-01-01").status_code == 422


def test_all_history_uses_first_activity_and_yearly_buckets(api):
    cid = mk_client(api)
    tx(api, cid, "sale", "2021-03-10", "100.00", ncf="B0100000001")
    d = api.get("/dashboard", client_id=cid, date_to="2026-06-30").json()
    assert d["period"]["date_from"] == "2021-03-10" and d["period"]["granularity"] == "year"
    assert d["keys"][0] == "2021" and d["keys"][-1] == "2026"


def test_dashboard_is_isolated_between_clients(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    scenario(api, a)
    d = api.get("/dashboard", client_id=b, **PERIOD).json()
    assert d["has_data"] is False
    eq(d["kpis"]["sales"]["value"], "0.00"); assert d["alerts"] == []
    assert all(a["entity_type"] == "client" for a in d["recent_activity"])  # solo el alta del propio cliente B
    assert api.get("/dashboard", client_id="00000000-0000-0000-0000-000000000000").status_code == 404


def test_recent_activity_lists_this_clients_audit(api):
    cid = mk_client(api)
    tx(api, cid, "sale", "2026-01-15", "1000.00", ncf="B0100000001")
    acts = api.get("/dashboard", client_id=cid, **PERIOD).json()["recent_activity"]
    assert {"action": "create", "entity_type": "transaction"}.items() <= {k: acts[0][k] for k in ("action", "entity_type")}.items()


def test_top_ten_customers(api):
    cid = mk_client(api)

    def sell(name, amount, rnc=None, day="2026-02-01", ncf=None):
        r = api.post("/transactions", json=dict(type="sale", transaction_date=day, third_party_name=name, third_party_rnc=rnc, taxable_amount=amount, ncf=ncf), client_id=cid)
        assert r.status_code == 201, r.text

    for i in range(11):
        sell(f"Cliente {i:02}", f"{100 + i}.00")
    sell("Colmado Uno", "1000.00", "131313131")
    sell("COLMADO UNO SRL", "500.00", "131313131", day="2026-02-10")                       # mismo RNC, otro nombre
    sell("colmado  uno", "100.00")                                                          # sin RNC, nombre conocido
    sell("Colmado Uno", "-300.00", "131313131", ncf="B0400000001", day="2026-02-05")       # nota de crédito: resta
    sell("Consumidor Final", "9000.00")
    sell("Fuera", "8000.00", day="2025-12-31")
    top = api.get("/dashboard", client_id=cid, **PERIOD).json()["top_customers"]
    assert len(top) == 10 and [c["name"] for c in top[:2]] == ["COLMADO UNO SRL", "Cliente 10"]
    eq(top[0]["amount"], "1300.00"); assert top[0]["invoices"] == 3 and top[0]["rnc"] == "131313131"
    assert not {"Consumidor Final", "Fuera", "Cliente 00", "Cliente 01"} & {c["name"] for c in top}
