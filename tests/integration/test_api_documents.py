"""Documentos y escáner vía API: validación, aislamiento, vista previa, descarga, vínculos y borrado."""
from urllib.parse import unquote
import io
import json
import uuid
import zipfile
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import select

from app.core.config import get_settings
from app.models import AuditLog, Document, DocumentScan, DocumentTransaction
from app.services.documents.storage import get_storage
from tests.integration.test_api_modules import SALE, eq, mk_client
from tests.unit.test_documents_core import jpg, ooxml, pdf_bytes, png


@pytest.fixture
def cid(api):
    return mk_client(api)


@pytest.fixture
def cats(api):
    out = {}
    for name in ("Facturas", "Contratos", "Cotizaciones"):
        r = api.post("/document-categories", json={"name": name})
        assert r.status_code == 201
        out[r.json()["slug"]] = r.json()["id"]
    return out


def up(api, cid, name="documento.pdf", data=None, **form):
    files = [("file", (name, data if data is not None else pdf_bytes(), "application/octet-stream"))]
    return api.post_files("/documents", files=files, data={k: str(v) for k, v in form.items()}, client_id=cid)


def disk(db, doc_id):
    doc = db.get(Document, uuid.UUID(doc_id))
    return get_storage().path_for(doc.storage_key), doc


# ------------------------------------------------------------------ subida y validación
def test_upload_pdf_with_category_is_classified_and_stored_privately(api, cid, cats, db):
    data = pdf_bytes()          # una sola vez: el PDF de prueba lleva la hora de creación
    r = up(api, cid, "factura enero.pdf", data=data, category_id=cats["facturas"], notes=" nota ")
    assert r.status_code == 201
    item = r.json()["item"]
    assert item["kind"] == "pdf" and item["previewable"] is True and item["mime_type"] == "application/pdf"
    assert item["classification_status"] == "classified" and item["classification_source"] == "manual"
    assert item["category_name"] == "Facturas" and item["notes"] == "nota"
    assert "storage_key" not in r.text  # la ruta física nunca se expone
    path, doc = disk(db, item["id"])
    assert path.is_file() and str(doc.client_id) in str(path) and path.name == f"{doc.id}.pdf"
    assert path.read_bytes() == data


def test_rules_only_suggest_never_classify(api, cid, cats):
    r = up(api, cid, "Factura_Enero.pdf").json()["item"]
    assert r["classification_status"] == "needs_review" and r["classification_source"] == "rule" and r["category_name"] == "Facturas"
    u = up(api, cid, "IMG_0001.png", data=png()).json()["item"]
    assert u["classification_status"] == "pending" and u["category_id"] is None
    # el usuario manda: si elige categoría, la regla no interviene
    m = up(api, cid, "Factura_Enero.pdf", data=pdf_bytes(2), category_id=cats["contratos"]).json()["item"]
    assert m["category_name"] == "Contratos" and m["classification_status"] == "classified"


def test_confirming_or_changing_classification(api, cid, cats):
    doc = up(api, cid, "factura_x.pdf").json()["item"]
    assert doc["classification_status"] == "needs_review"
    ok = api.patch(f"/documents/{doc['id']}", json={"category_id": doc["category_id"]}, client_id=cid).json()
    assert ok["classification_status"] == "classified" and ok["classification_source"] == "manual"
    cleared = api.patch(f"/documents/{doc['id']}", json={"category_id": None}, client_id=cid).json()
    assert cleared["classification_status"] == "pending" and cleared["category_id"] is None
    assert api.patch(f"/documents/{doc['id']}", json={"category_id": str(uuid.uuid4())}, client_id=cid).status_code == 422


@pytest.mark.parametrize("name,data", [
    ("virus.exe", b"MZ\x90"), ("falso.pdf", b"no soy pdf"), ("falso.png", jpg()), ("vacio.pdf", b""),
    ("pagina.html", b"<script>"), ("rota.docx", b"PK\x03\x04xx"),
])
def test_invalid_files_are_rejected_and_nothing_is_stored(api, cid, db, name, data):
    r = up(api, cid, name, data=data)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "file"
    assert db.scalars(select(Document)).all() == []


def test_size_limit_is_enforced(api, cid, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_size", 200)
    r = up(api, cid, "grande.png", data=png((300, 300)))
    assert r.status_code == 413 and "MB" in r.json()["error"]["message"]


def test_office_files_are_accepted_but_not_previewable(api, cid):
    for name, data in (("hoja.xlsx", ooxml("xlsx")), ("carta.docx", ooxml("docx"))):
        item = up(api, cid, name, data=data).json()["item"]
        assert item["kind"] == "office" and item["previewable"] is False
        assert api.get(f"/documents/{item['id']}/preview", client_id=cid).status_code == 415


def test_malicious_filename_cannot_escape_storage(api, cid, db):
    item = up(api, cid, "../../../evil.pdf").json()["item"]
    assert item["original_filename"] == "evil.pdf"
    path, _ = disk(db, item["id"])
    assert get_storage().root in path.parents and not (get_storage().root.parent / "evil.pdf").exists()


def test_requires_session_and_csrf(client, admin, api, cid):
    files = [("file", ("a.pdf", pdf_bytes(), "application/pdf"))]
    assert client.post("/api/v1/documents", files=files, params={"client_id": cid}).status_code == 403
    assert up(api, cid).status_code == 201


def test_duplicate_file_is_a_warning(api, cid):
    data = pdf_bytes()          # los mismos bytes: el PDF de prueba lleva la hora de creación
    up(api, cid, "a.pdf", data=data)
    r = up(api, cid, "copia.pdf", data=data)
    assert r.status_code == 201 and [w["code"] for w in r.json()["warnings"]] == ["duplicate_file"]


# ------------------------------------------------------------------ descarga y vista previa
def test_download_returns_exact_bytes_and_is_audited(api, cid, db):
    data = pdf_bytes(2)
    doc = up(api, cid, "mi factura.pdf", data=data).json()["item"]
    r = api.get(f"/documents/{doc['id']}/download", client_id=cid)
    assert r.status_code == 200 and r.content == data and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment") and "mi factura.pdf" in unquote(r.headers["content-disposition"])
    inline = api.get(f"/documents/{doc['id']}/download", client_id=cid, inline="true")
    assert inline.headers["content-disposition"].startswith("inline")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "download" in {l.action for l in db.scalars(select(AuditLog))}


def test_office_files_are_never_served_inline(api, cid):
    doc = up(api, cid, "x.docx", data=ooxml("docx")).json()["item"]
    r = api.get(f"/documents/{doc['id']}/download", client_id=cid, inline="true")
    assert r.headers["content-disposition"].startswith("attachment")


def test_image_preview_returns_the_image(api, cid):
    data = png((30, 20))
    doc = up(api, cid, "foto.png", data=data).json()["item"]
    r = api.get(f"/documents/{doc['id']}/preview", client_id=cid)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == data


def test_pdf_preview_renders_requested_page(api, cid):
    pytest.importorskip("fitz")
    doc = up(api, cid, "tres.pdf", data=pdf_bytes(3)).json()["item"]
    r = api.get(f"/documents/{doc['id']}/preview", client_id=cid, page=2)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-total-pages"] == "3"
    assert Image.open(io.BytesIO(r.content)).format == "PNG"
    assert api.get(f"/documents/{doc['id']}/preview", client_id=cid, page=9).status_code == 422


# ------------------------------------------------------------------ aislamiento
def test_documents_are_isolated_between_clients(api, db):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    doc = up(api, a, "secreto.pdf").json()["item"]
    for method, path, kw in [("get", "", {}), ("get", "/download", {}), ("get", "/preview", {}),
                             ("patch", "", {"json": {"notes": "x"}}), ("delete", "", {})]:
        res = getattr(api, method)(f"/documents/{doc['id']}{path}", client_id=b, **kw)
        assert res.status_code == 404, (method, path)
    assert api.get("/documents", client_id=b).json()["total"] == 0
    assert api.get("/documents", client_id=a).json()["total"] == 1
    path, _ = disk(db, doc["id"])
    assert path.is_file()  # el intento ajeno no tocó el archivo


# ------------------------------------------------------------------ metadatos, listado y vínculos
def test_rename_keeps_extension_and_rejects_unknown_fields(api, cid):
    doc = up(api, cid, "a.pdf").json()["item"]
    assert api.patch(f"/documents/{doc['id']}", json={"original_filename": "Nuevo nombre"}, client_id=cid).json()["original_filename"] == "Nuevo nombre.pdf"
    assert api.patch(f"/documents/{doc['id']}", json={"original_filename": "x.exe"}, client_id=cid).json()["original_filename"] == "x.exe.pdf"
    assert api.patch(f"/documents/{doc['id']}", json={"storage_key": "x"}, client_id=cid).status_code == 422
    d = api.patch(f"/documents/{doc['id']}", json={"document_date": "2026-03-05"}, client_id=cid).json()
    assert d["document_date"] == "2026-03-05"


def test_list_filters_and_totals(api, cid, cats):
    up(api, cid, "factura_a.pdf", category_id=cats["facturas"])
    up(api, cid, "foto.png", data=png())
    up(api, cid, "hoja.xlsx", data=ooxml("xlsx"))
    lst = api.get("/documents", client_id=cid).json()
    assert lst["total"] == 3 and lst["totals"]["size_bytes"] > 0 and {c["name"] for c in lst["categories"]} >= {"Facturas"}
    assert api.get("/documents", client_id=cid, q="factura").json()["total"] == 1
    assert api.get("/documents", client_id=cid, kind="image").json()["total"] == 1
    assert api.get("/documents", client_id=cid, kind="office").json()["total"] == 1
    assert api.get("/documents", client_id=cid, category_id=cats["facturas"]).json()["total"] == 1
    assert api.get("/documents", client_id=cid, status="pending").json()["total"] == 2
    assert api.get("/documents", client_id=cid, unlinked="true").json()["total"] == 3
    assert api.get("/documents", client_id=cid, date_from="2999-01-01").json()["total"] == 0
    assert api.get("/documents", client_id=cid, date_from="2026-05-01", date_to="2026-01-01").status_code == 422


def test_link_and_unlink_transactions(api, cid):
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    doc = up(api, cid, "f.pdf", transaction_id=tx["id"]).json()["item"]
    assert [t["ncf"] for t in doc["transactions"]] == ["B0100000001"]
    assert api.get("/documents", client_id=cid, unlinked="true").json()["total"] == 0

    tx2 = api.post("/transactions", json={**SALE, "ncf": "B0100000002"}, client_id=cid).json()["item"]
    linked = api.post(f"/documents/{doc['id']}/transactions", json={"transaction_id": tx2["id"]}, client_id=cid)
    assert linked.status_code == 201 and len(linked.json()["transactions"]) == 2
    assert api.post(f"/documents/{doc['id']}/transactions", json={"transaction_id": tx2["id"]}, client_id=cid).status_code == 409
    assert api.delete(f"/documents/{doc['id']}/transactions/{tx['id']}", client_id=cid).status_code == 204
    assert api.delete(f"/documents/{doc['id']}/transactions/{tx['id']}", client_id=cid).status_code == 404
    assert [t["id"] for t in api.get(f"/documents/{doc['id']}", client_id=cid).json()["transactions"]] == [tx2["id"]]


def test_cannot_link_another_clients_transaction(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    tx_b = api.post("/transactions", json=SALE, client_id=b).json()["item"]
    assert up(api, a, "f.pdf", transaction_id=tx_b["id"]).status_code == 422
    doc = up(api, a, "f.pdf").json()["item"]
    assert api.post(f"/documents/{doc['id']}/transactions", json={"transaction_id": tx_b["id"]}, client_id=a).status_code == 422


def test_transaction_search_for_linking(api, cid):
    api.post("/transactions", json=SALE, client_id=cid)
    api.post("/transactions", json={**SALE, "type": "purchase", "ncf": "B0100000077", "third_party_name": "Ferretería Sol"}, client_id=cid)
    assert len(api.get("/transactions/search", client_id=cid).json()["items"]) == 2
    found = api.get("/transactions/search", client_id=cid, q="sol").json()["items"]
    assert [t["ncf"] for t in found] == ["B0100000077"] and found[0]["type"] == "purchase"


# ------------------------------------------------------------------ borrado
def test_delete_removes_record_links_and_file(api, cid, db):
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    doc = up(api, cid, "f.pdf", transaction_id=tx["id"]).json()["item"]
    path, _ = disk(db, doc["id"])
    assert api.delete(f"/documents/{doc['id']}", client_id=cid).status_code == 204
    assert not path.exists() and api.get(f"/documents/{doc['id']}", client_id=cid).status_code == 404
    db.expire_all()
    assert db.scalars(select(DocumentTransaction)).all() == [] and db.scalars(select(Document)).all() == []
    assert api.get("/transactions", type="sale", client_id=cid).json()["total"] == 1  # la transacción se conserva
    assert "delete" in {l.action for l in db.scalars(select(AuditLog).where(AuditLog.entity_type == "document"))}


def test_deleting_a_transaction_keeps_its_documents(api, cid, db):
    tx = api.post("/transactions", json=SALE, client_id=cid).json()["item"]
    doc = up(api, cid, "f.pdf", transaction_id=tx["id"]).json()["item"]
    assert api.delete(f"/transactions/{tx['id']}", client_id=cid).status_code == 204
    assert api.get(f"/documents/{doc['id']}", client_id=cid).json()["transactions"] == []


def test_deleting_a_client_removes_documents_and_files(api, db):
    cid = mk_client(api)
    doc = up(api, cid, "f.pdf").json()["item"]
    path, _ = disk(db, doc["id"])
    assert api.delete(f"/clients/{cid}").status_code == 409  # pide confirmación
    assert path.exists()
    assert api.delete(f"/clients/{cid}", cascade="true").status_code == 204
    assert not path.exists() and not path.parent.parent.parent.exists()
    db.expire_all()
    assert db.scalars(select(Document)).all() == []


# ------------------------------------------------------------------ escáner
def scan(api, cid, pages, **form):
    files = [("pages", (n, d, "application/octet-stream")) for n, d in pages]
    return api.post_files("/documents/scan", files=files, data={k: str(v) for k, v in form.items()}, client_id=cid)


def test_scan_joins_images_into_one_pdf_in_order(api, cid, cats, db):
    pypdf = pytest.importorskip("pypdf")
    r = scan(api, cid, [("p1.png", png((300, 100))), ("p2.jpg", jpg((100, 300))), ("p3.png", png((200, 200)))], name="Contrato firmado", category_id=cats["contratos"])
    assert r.status_code == 201
    item = r.json()["item"]
    assert item["original_filename"] == "Contrato firmado.pdf" and item["kind"] == "pdf" and item["pages"] == 3
    assert item["classification_status"] == "classified"
    path, _ = disk(db, item["id"])
    pages = pypdf.PdfReader(str(path)).pages
    assert len(pages) == 3
    sizes = [(float(p.mediabox.width), float(p.mediabox.height)) for p in pages]
    assert sizes[0][0] > sizes[0][1] and sizes[1][0] < sizes[1][1]  # horizontal, vertical: el orden se respeta
    created = db.scalars(select(AuditLog).where(AuditLog.entity_type == "document", AuditLog.action == "create")).all()
    assert created[0].after_data["origin"] == "scan" and created[0].after_data["pages"] == 3


def test_scan_default_name_and_rule_suggestion(api, cid, cats):
    item = scan(api, cid, [("p.png", png())]).json()["item"]
    assert item["original_filename"].startswith("Escaneo ") and item["original_filename"].endswith(".pdf")
    sug = scan(api, cid, [("p.png", png())], name="Factura 123").json()["item"]
    assert sug["classification_status"] == "needs_review"


def test_scan_page_limit_and_validation(api, cid):
    ok = scan(api, cid, [(f"{i}.png", png((20, 20))) for i in range(20)])
    assert ok.status_code == 201 and ok.json()["item"]["pages"] == 20
    too_many = scan(api, cid, [(f"{i}.png", png((20, 20))) for i in range(21)])
    assert too_many.status_code == 422 and too_many.json()["error"]["details"][0]["field"] == "pages" and "20" in too_many.text
    bad = scan(api, cid, [("ok.png", png()), ("rota.png", b"no es imagen")])
    assert bad.status_code == 422 and "rota.png" in bad.text
    assert scan(api, cid, [("hoja.xlsx", ooxml("xlsx"))]).status_code == 422
    assert api.post_files("/documents/scan", files=[], client_id=cid).status_code == 422


def test_scan_can_attach_to_a_transaction_and_is_isolated(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    tx = api.post("/transactions", json=SALE, client_id=a).json()["item"]
    item = scan(api, a, [("p.png", png())], transaction_id=tx["id"]).json()["item"]
    assert len(item["transactions"]) == 1
    assert scan(api, b, [("p.png", png())], transaction_id=tx["id"]).status_code == 422


def test_scan_accepts_imported_pdfs_and_expands_pages(api, cid):
    pytest.importorskip("fitz")
    r = scan(api, cid, [("a.pdf", pdf_bytes(3)), ("b.png", png())])
    assert r.status_code == 201 and r.json()["item"]["pages"] == 4
    assert scan(api, cid, [("big.pdf", pdf_bytes(21))]).status_code == 422


# ------------------------------------------------------------------ categorías y reglas
def test_categories_crud(api, cid):
    c = api.post("/document-categories", json={"name": "Nómina y RR. HH."}).json()
    assert c["slug"] == "nomina-y-rr-hh" and c["is_active"] is True
    assert api.post("/document-categories", json={"name": "nómina y rr. hh."}).status_code == 422
    assert api.post("/document-categories", json={"name": "???"}).status_code == 422
    renamed = api.patch(f"/document-categories/{c['id']}", json={"name": "Recursos humanos", "description": "Contratos laborales"}).json()
    assert renamed["name"] == "Recursos humanos" and renamed["slug"] == "nomina-y-rr-hh"
    assert up(api, cid, "a.pdf", category_id=c["id"]).status_code == 201
    api.patch(f"/document-categories/{c['id']}", json={"is_active": False})
    assert up(api, cid, "b.pdf", data=pdf_bytes(2), category_id=c["id"]).status_code == 422  # desactivada
    assert api.get("/document-categories").json()["items"][0]["name"] == "Recursos humanos"
    assert api.patch(f"/document-categories/{uuid.uuid4()}", json={"name": "x"}).status_code == 404


def test_classification_rules_are_configurable(api, cid, cats):
    default = api.get("/settings/document-rules").json()["rules"]
    assert any(r["category"] == "facturas" for r in default)
    custom = [{"category": "contratos", "keywords": ["xyz"], "extensions": []}]
    assert api.put("/settings/document-rules", json={"rules": custom}).json()["rules"] == custom
    assert up(api, cid, "mi_xyz.pdf").json()["item"]["category_name"] == "Contratos"
    assert up(api, cid, "factura.pdf", data=pdf_bytes(2)).json()["item"]["category_id"] is None  # ya no aplica la regla por defecto
    assert api.put("/settings/document-rules", json={"rules": [{"category": "", "keywords": []}]}).status_code == 422


def test_dashboard_counts_documents_pending(api, cid):
    up(api, cid, "a.pdf"); up(api, cid, "b.png", data=png())
    alerts = {a["code"]: a for a in api.get("/dashboard", client_id=cid).json()["alerts"]}
    assert alerts["documents_unclassified"]["count"] == 2 and alerts["documents_unlinked"]["count"] == 2
    assert len(api.get("/dashboard", client_id=cid).json()["recent_documents"]) == 2


SCAN = {"fields": {"name": "FERRETERÍA EL MARTILLO SRL", "rnc": "101541377", "ncf": "B0100012345", "date": "2026-03-15", "subtotal": "2000.00",
                   "itbis": "360.00", "total": "2360.00", "isr_withheld": "20.00"},
        "items": [{"description": "Cemento gris <50 kg>", "quantity": "2", "unit_price": "1000.00"}], "text": "FERRETERÍA\x00 texto completo"}


def test_scan_appears_in_the_archive_with_photo_and_data(api, cid, db):
    r = scan(api, cid, [("p1.png", png((900, 1200))), ("p2.png", png())], name="Factura marzo", scan_data=json.dumps(SCAN))
    assert r.status_code == 201
    item = r.json()["item"]
    up(api, cid, "contrato.pdf")
    rows = {d["original_filename"]: d for d in api.get("/documents", client_id=cid).json()["items"]}
    assert rows["contrato.pdf"]["scan"] is None
    listed = rows["Factura marzo.pdf"]["scan"]
    assert listed == item["scan"] and listed["fields"]["ncf"] == "B0100012345" and listed["items"] == SCAN["items"]
    photo = api.get(f"/documents/{item['id']}/thumbnail", client_id=cid)
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(photo.content)).size == (240, 320)      # la primera página, proporcionada


@pytest.mark.parametrize("fmt", ["pdf", "docx", "xlsx", "csv", "json", "txt"])
def test_scan_data_document_has_fields_and_items(api, cid, fmt):
    item = scan(api, cid, [("p.png", png())], name="Factura marzo", scan_data=json.dumps(SCAN)).json()["item"]
    r = api.get(f"/documents/{item['id']}/data", format=fmt, inline=True, client_id=cid)
    assert r.status_code == 200
    disposition = r.headers["content-disposition"]
    assert disposition.startswith("inline" if fmt == "pdf" else "attachment") and f"Datos de Factura marzo.{fmt}" in unquote(disposition)
    if fmt == "pdf":
        body = "".join(p.extract_text() for p in pytest.importorskip("pypdf").PdfReader(io.BytesIO(r.content)).pages)
    elif fmt == "docx":
        body = "".join(ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml")).itertext())
    elif fmt == "xlsx":
        body = " ".join(str(c) for ws in load_workbook(io.BytesIO(r.content)) for row in ws.iter_rows(values_only=True) for c in row)
    else:
        body = r.content.decode("utf-8")
    for expected in ("B0100012345", "2360.00", "20.00", "Cemento gris <50 kg>", "texto completo"):
        assert expected in body, expected


def test_scan_without_data_keeps_the_photo_and_bad_data_is_rejected(api, cid):
    item = scan(api, cid, [("p.png", png())]).json()["item"]
    assert item["scan"] == {"fields": None, "items": []}
    assert api.get(f"/documents/{item['id']}/thumbnail", client_id=cid).status_code == 200
    assert api.get(f"/documents/{item['id']}/data", client_id=cid).status_code == 404
    for bad in ("no es json", '{"fields": {"otro": "x"}}', '{"items": []}'):
        assert scan(api, cid, [("p.png", png())], scan_data=bad).status_code == 422
    # un dato mal leído no impide guardar la foto
    assert scan(api, cid, [("p.png", png())], scan_data='{"fields": {"rnc": "12", "total": "2,36O"}}').status_code == 201


def test_scan_data_is_isolated_and_deleted_with_the_document(api, db):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    item = scan(api, a, [("p.png", png())], scan_data=json.dumps(SCAN)).json()["item"]
    for path in ("thumbnail", "data"):
        assert api.get(f"/documents/{item['id']}/{path}", client_id=b).status_code == 404
    assert api.delete(f"/documents/{item['id']}", client_id=a).status_code == 204
    assert db.scalars(select(DocumentScan)).all() == []
    scan(api, a, [("p.png", png())], scan_data=json.dumps(SCAN))
    assert api.delete(f"/clients/{a}", cascade=True).status_code == 204
    assert db.scalars(select(DocumentScan)).all() == []


def test_space_used_only_adds_the_listed_documents(api):
    a, b = mk_client(api, "A", "101010101"), mk_client(api, "B", "202020202")
    sizes = [up(api, a, f"{n}.pdf", data=pdf_bytes(n)).json()["item"]["size_bytes"] for n in (1, 2)]
    up(api, b, "ajeno.pdf", data=pdf_bytes(3))
    assert api.get("/documents", client_id=a).json()["totals"] == {"count": 2, "size_bytes": sum(sizes)}
