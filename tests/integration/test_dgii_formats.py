"""Formatos DGII 606/607/608 (v1.6): campos oficiales, 608, directorio de contribuyentes e importación desde Excel."""
import io
import os
from pathlib import Path

import pytest
from openpyxl import Workbook

from tests.integration.test_api_modules import SALE, eq, mk_client  # noqa: F401

BUY = {**SALE, "type": "expense", "third_party_rnc": "131313131", "third_party_name": "Proveedor SRL",
       "purchase_class": "02", "payment_method": "02"}
FEB = dict(date_from="2026-02-01", date_to="2026-02-28")


@pytest.fixture
def cid(api):
    return mk_client(api)


def _txt(api, cid, kind):
    r = api.get(f"/taxes/{kind}/download", client_id=cid, **FEB)
    assert r.status_code == 200, r.text
    return r.content.decode("ascii").strip().split("\r\n")


def test_catalogs_are_the_official_ones(api):
    c = api.get("/dgii/catalogs").json()
    assert len(c["purchase_classes"]) == 11 and len(c["isr_withholding_types"]) == 9 and len(c["void_types"]) == 10
    assert c["purchase_payment_methods"][6]["value"] == "07" and len(c["income_types"]) == 6


def test_codes_are_validated_against_the_catalog_and_the_type(api, cid):
    assert api.post("/transactions", json={**BUY, "purchase_class": "12"}, client_id=cid).status_code == 422
    assert api.post("/transactions", json={**BUY, "income_type": "01"}, client_id=cid).status_code == 422     # no aplica a gastos
    assert api.post("/transactions", json={**SALE, "purchase_class": "01"}, client_id=cid).status_code == 422
    assert api.post("/transactions", json={**BUY, "services_amount": "5000"}, client_id=cid).status_code == 422  # > facturado


def test_withholdings_split_total_and_606_line(api, cid):
    body = {**BUY, "services_amount": "1000.00", "itbis_withheld": "54.00", "isr_withheld": "100.00",
            "isr_withholding_type": "02", "payment_date": "2026-02-20", "legal_tip": "100.00", "itbis_to_cost": "30.00"}
    item = api.post("/transactions", json=body, client_id=cid).json()["item"]
    eq(item["withheld_amount"], "154.00"); eq(item["total_amount"], "1280.00")      # 1000 + 180 + 100 de propina
    line = _txt(api, cid, "606")[1].split("|")
    assert len(line) == 23
    assert line[:7] == ["131313131", "1", "02", "B0100000001", "", "20260210", "20260220"]
    assert line[7:15] == ["1000.00", "0.00", "1000.00", "180.00", "54.00", "", "30.00", "150.00"]   # adelantar = 180 − 30
    assert line[16:18] == ["02", "100.00"] and line[21] == "100.00" and line[22] == "02"


def test_606_rules_from_the_instructivo(api, cid):
    api.post("/transactions", json={**BUY, "isr_withheld": "10", "isr_withholding_type": "02"}, client_id=cid)          # sin fecha de pago
    api.post("/transactions", json={**BUY, "ncf": "B0400000001", "taxable_amount": "-100"}, client_id=cid)              # nota sin NCF modificado
    api.post("/transactions", json={**BUY, "ncf": "B1300000001", "third_party_rnc": None}, client_id=cid)               # gasto menor: RNC del informante
    api.post("/transactions", json={**BUY, "ncf": "B0100000009", "purchase_class": None, "payment_method": None}, client_id=cid)
    check = api.get("/taxes/606/check", client_id=cid, **FEB).json()
    reasons = {i["ncf"]: i["reason"] for i in check["issues"]}
    assert "fecha de pago es obligatoria" in reasons["B0100000001"]
    assert "NCF modificado" in reasons["B0400000001"]
    assert "tipo de bienes" in reasons["B0100000009"] and "forma de pago" in reasons["B0100000009"]
    assert check["rows_included"] == 1
    assert _txt(api, cid, "606")[1].startswith("101010101|1|02|B1300000001|")


def test_credit_note_is_reported_with_positive_amounts(api, cid):
    api.post("/transactions", json={**BUY, "ncf": "B0400000001", "taxable_amount": "-100", "modified_ncf": "B0100000001"}, client_id=cid)
    line = _txt(api, cid, "606")[1].split("|")
    assert line[3:5] == ["B0400000001", "B0100000001"] and line[9] == "100.00" and line[10] == "18.00"


def test_607_collections_follow_the_payment_method(api, cid):
    api.post("/transactions", json={**SALE, "third_party_rnc": "101010101", "income_type": "01", "payment_method": "03"}, client_id=cid)
    mixed = {**SALE, "ncf": "B0200000001", "income_type": "01", "payment_method": "08", "paid_cash": "500", "paid_credit": "680"}
    api.post("/transactions", json=mixed, client_id=cid)
    api.post("/transactions", json={**mixed, "ncf": "B0200000002", "paid_credit": "1"}, client_id=cid)            # no cuadra
    check = api.get("/taxes/607/check", client_id=cid, **FEB).json()
    assert check["rows_included"] == 2 and "suman" in check["issues"][0]["reason"]
    lines = _txt(api, cid, "607")
    assert lines[0] == "607|101010101|202602|2"
    first = lines[1].split("|")
    assert len(first) == 23 and first[:5] == ["101010101", "1", "B0100000001", "", "01"] and first[18] == "1180.00"
    second = lines[2].split("|")
    assert second[16] == "500.00" and second[19] == "680.00" and second[0] == "" and second[1] == ""


def test_608_voided_vouchers(api, cid):
    assert api.post("/voided-ncfs", json={"ncf": "B0100000050", "voucher_date": "2026-02-03", "void_type": "04"}, client_id=cid).status_code == 201
    assert api.post("/voided-ncfs", json={"ncf": "B0100000050", "voucher_date": "2026-02-03", "void_type": "04"}, client_id=cid).status_code == 422
    assert api.post("/voided-ncfs", json={"ncf": "B0100000051", "voucher_date": "2026-02-03", "void_type": "11"}, client_id=cid).status_code == 422
    other = mk_client(api, "Otra", "202020202")
    assert api.get("/voided-ncfs", client_id=other).json()["total"] == 0                       # aislamiento por cliente
    assert _txt(api, cid, "608") == ["608|101010101|202602|1", "B0100000050|20260203|04"]


def test_taxpayer_directory_learns_and_respects_manual_names(api, cid):
    api.post("/transactions", json=BUY, client_id=cid)
    assert api.get("/taxpayers/131313131").json()["name"] == "Proveedor SRL"
    assert api.patch("/taxpayers/131-31313-1", json={"name": "Proveedor Correcto SRL"}).status_code == 200
    assert api.post("/taxpayers", json={"rnc": "12345", "name": "x"}).status_code == 422
    api.post("/transactions", json={**BUY, "ncf": "B0100000002", "third_party_name": "Otro nombre"}, client_id=cid)
    assert api.get("/taxpayers/131313131").json()["name"] == "Proveedor Correcto SRL"
    assert api.get("/taxpayers", q="correcto").json()["items"][0]["rnc"] == "131313131"
    listing = "\n".join(["101010101|EMPRESA UNO SRL|UNO|COMERCIO", "131313131|NO DEBE PISAR|X|Y"]).encode("latin-1")
    r = api.post_files("/taxpayers/import", files={"file": ("DGII_RNC.TXT", listing, "text/plain")})
    assert r.status_code == 200 and r.json()["added"] == 1
    assert api.get("/taxpayers/131313131").json()["name"] == "Proveedor Correcto SRL"


def _workbook_like_the_office_control() -> bytes:
    """Reproduce la hoja «RELACION 606» y la hoja «BD» del control de la oficina."""
    wb = Workbook()
    ws = wb.active
    ws.title = "RELACION 606"
    headers = ["REG.", "RNC", "CONTRIBUYENTE", "TIPO", "NCF", "NCF Ó DOCUMENTO MODIFICADO", "FECHA COMPROBANTE", "Dia",
               "FECHA DE PAGO", "Dia2", "MONTO FACTURADO EN SERVICIOS", "MONTO FACTURADO EN BIENES", "TOTAL MONTO FACTURADO",
               "ITBIS FACTURADO", "ITBIS RETENIDO", "ITBIS SUJETO  PROPORCIONALIDAD (ART. 349)", "ITBIS LLEVADO AL COSTO",
               "ITBIS POR ADELANTAR", "ITBIS PERCIBIDO EN COMPRAS", "TIPO DE RETENCION EN ISR", "MONTO RETENCION RENTA",
               "ISR PERCIBIDO EN COMPRAS", "IMPUESTOS SELECTIVO AL CONSUMO", "OTROS IMP/TASA", "MONTO PROPINA LEGAL", "FORMA DE PAGO"]
    ws.append(["", "", "", "", "CONTROL FORMATO DE ENVIO 606 V. 2023.1.0"])
    ws.append(headers)
    ws.append([1, 130285179, None, "02-GASTOS POR TRABAJOS, SUMINISTROS Y SERVICIOS", "E310000005995", None, 202603, 5, 202603,
               None, None, 2000, 2000, None, 0, 0, 0, None, 0, None, None, None, None, None, None, "03-TARJETA DE CREDITO/DEBITO"])
    ws.append([2, 101001577, "NOMBRE EN LA FILA", "09- COMPRAS Y GASTOS QUE FORMAN PARTE DEL COSTO DE VENTA", "E310013356799", None,
               202603, 16, 202603, None, None, 3008.25, 3008.25, 541.49, 0, 0, 0, 541.49, 0, None, None, None, 300.83, 60.17, None, "01-EFECTIVO"])
    ws.append([3, 101001577, None, "02-GASTOS", "XX", None, 202603, 2, None, None, None, 10, 10, None, 0, 0, 0, None, 0, None, None, None, None, None, None, "01-EFECTIVO"])
    bd = wb.create_sheet("BD")
    bd.append([None, None])
    bd.append(["RNC", "NOMBRES CONTRIBUYENTES"])
    bd.append([130285179, "FERRETERIA DEL BD SRL"])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_import_office_control_preview_then_commit(api, cid):
    content = _workbook_like_the_office_control()
    files = {"file": ("CTRL_REGISTROS_606.xlsm", content, "application/octet-stream")}
    preview = api.post_files("/dgii/import", files=files, data={"dry_run": "true"}, client_id=cid).json()
    assert preview["kind"] == "606" and preview["rows_read"] == 3 and preview["rows_valid"] == 2 and preview["rows_error"] == 1
    assert preview["directory_rows"] == 1 and "created" not in preview
    assert api.get("/transactions", client_id=cid, type="expense").json()["total"] == 0          # la vista previa no guarda

    done = api.post_files("/dgii/import", files={"file": ("c.xlsx", content, "application/octet-stream")}, data={"dry_run": "false"}, client_id=cid).json()
    assert done["created"] == 2
    expense = api.get("/transactions", client_id=cid, type="expense").json()["items"][0]
    assert expense["third_party_name"] == "FERRETERIA DEL BD SRL" and expense["transaction_date"] == "2026-03-05"
    eq(expense["exempt_amount"], "2000.00"); assert expense["payment_method"] == "03" and expense["purchase_class"] == "02"
    purchase = api.get("/transactions", client_id=cid, type="purchase").json()["items"][0]
    eq(purchase["itbis_amount"], "541.49"); eq(purchase["selective_tax"], "300.83"); eq(purchase["total_amount"], "3910.74")
    assert purchase["third_party_name"] == "NOMBRE EN LA FILA"

    again = api.post_files("/dgii/import", files={"file": ("c.xlsx", content, "application/octet-stream")}, data={"dry_run": "false"}, client_id=cid).json()
    assert again["created"] == 0 and again["rows_duplicate"] == 2                                 # no duplica al reimportar
    lines = api.get("/taxes/606/download", client_id=cid, date_from="2026-03-01", date_to="2026-03-31").content.decode().split("\r\n")
    assert lines[0] == "606|101010101|202603|2"


def test_exported_template_round_trips(api, cid):
    api.post("/transactions", json={**BUY, "services_amount": "250"}, client_id=cid)
    content = api.get("/taxes/606/download", client_id=cid, format="xlsx", **FEB).content
    other = mk_client(api, "Copia", "202020202")
    done = api.post_files("/dgii/import", files={"file": ("x.xlsx", content, "application/octet-stream")}, data={"dry_run": "false"}, client_id=other).json()
    assert done["created"] == 1
    item = api.get("/transactions", client_id=other, type="expense").json()["items"][0]
    eq(item["services_amount"], "250.00"); eq(item["itbis_amount"], "180.00"); eq(item["total_amount"], "1180.00")


def test_import_rejects_wrong_password_and_non_excel(api, cid):
    assert api.post_files("/dgii/import", files={"file": ("x.txt", b"hola", "text/plain")}, client_id=cid).status_code == 422
    assert api.post_files("/dgii/import", files={"file": ("x.xlsx", b"\xd0\xcf\x11\xe0basura", "x")}, data={"password": "no"}, client_id=cid).status_code == 422


REAL_FILE = os.environ.get("PHR_REAL_606_XLSM")


@pytest.mark.skipif(not REAL_FILE or not Path(REAL_FILE).exists(), reason="archivo real de la oficina no disponible")
def test_import_the_real_encrypted_office_control(api, cid):
    """Con PHR_REAL_606_XLSM y PHR_REAL_606_PASSWORD: el control real, cifrado, se lee completo."""
    content = Path(REAL_FILE).read_bytes()
    r = api.post_files("/dgii/import", files={"file": ("ctrl.xlsm", content, "x")},
                       data={"dry_run": "true", "password": os.environ.get("PHR_REAL_606_PASSWORD", "")}, client_id=cid)
    assert r.status_code == 200, r.text
    body = r.json()
    print(body["rows_read"], body["rows_valid"], body["rows_error"], body["directory_rows"], body["errors"][:5], body["preview"][:3])
    assert body["kind"] == "606" and body["rows_read"] > 0 and body["directory_rows"] > 100


def test_javascript_catalogs_match_the_server():
    import re

    from app.services.exports import dgii_catalogs as cat

    js = (Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "core" / "dgii.js").read_text(encoding="utf-8")
    for name, catalog in (("PURCHASE_CLASSES", cat.PURCHASE_CLASSES), ("PURCHASE_PAYMENT_METHODS", cat.PURCHASE_PAYMENT_METHODS),
                          ("ISR_WITHHOLDING_TYPES", cat.ISR_WITHHOLDING_TYPES), ("INCOME_TYPES", cat.INCOME_TYPES),
                          ("SALE_PAYMENT_METHODS", cat.SALE_PAYMENT_METHODS), ("VOID_TYPES", cat.VOID_TYPES)):
        block = re.search(rf"export const {name} = \{{(.*?)\}};", js, re.S).group(1)
        assert dict(re.findall(r"'(\d\d)': '([^']*)'", block)) == catalog, name
    assert re.findall(r"\['(paid_\w+)'", js) == list(cat.COLLECTION_COLUMNS)
