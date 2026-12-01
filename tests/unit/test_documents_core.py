"""Validación de archivos, almacenamiento seguro, clasificación por reglas y generación de PDF."""
import io
import uuid
import zipfile

import pytest
from PIL import Image

from app.services.documents.classification import DEFAULT_RULES, suggest_category, validate_rules
from app.services.documents.file_types import InvalidFile, clean_filename, slugify, split_ext, validate_content
from app.services.documents.storage import DocumentStorage, StorageError
from app.services.scanner.scan_to_pdf import A4_LONG_SIDE_PX, build_pdf, normalize_page


def png(size=(40, 30), color=(200, 30, 30), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, "PNG")
    return buf.getvalue()


def jpg(size=(40, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (10, 120, 200)).save(buf, "JPEG")
    return buf.getvalue()


def pdf_bytes(pages=1) -> bytes:
    imgs = [Image.new("RGB", (100, 140), (255, 255, 255)) for _ in range(pages)]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:])
    return buf.getvalue()


def ooxml(kind: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml" if kind == "docx" else "xl/workbook.xml", "<x/>")
    return buf.getvalue()


# ------------------------------------------------------------------ tipos de archivo
@pytest.mark.parametrize("name,data,kind", [
    ("factura.pdf", pdf_bytes(), "pdf"), ("foto.PNG", png(), "image"), ("foto.jpeg", jpg(), "image"),
    ("hoja.xlsx", ooxml("xlsx"), "office"), ("carta.docx", ooxml("docx"), "office"),
])
def test_valid_files_are_accepted(name, data, kind):
    info = validate_content(name, data)
    assert info.kind == kind and info.previewable == (kind != "office")


def test_jpeg_alias_is_normalized():
    assert validate_content("a.jpeg", jpg()).extension == "jpg"
    assert split_ext("A.JPEG") == ("A", "jpg")


@pytest.mark.parametrize("name,data", [
    ("virus.exe", b"MZ\x90\x00"), ("script.js", b"alert(1)"), ("pagina.html", b"<html>"), ("macro.xlsm", ooxml("xlsx")),
    ("sin_extension", pdf_bytes()), ("doble.pdf.exe", pdf_bytes()),
])
def test_disallowed_extensions_are_rejected(name, data):
    with pytest.raises(InvalidFile):
        validate_content(name, data)


def test_content_must_match_extension():
    for name, data in [("falso.pdf", b"esto no es un pdf"), ("falso.png", jpg()), ("falso.jpg", png()),
                       ("falso.docx", ooxml("xlsx")), ("falso.xlsx", ooxml("docx")), ("vacio.pdf", b"")]:
        with pytest.raises(InvalidFile):
            validate_content(name, data)


def test_corrupt_image_and_zip_are_rejected():
    with pytest.raises(InvalidFile):
        validate_content("rota.png", png()[:30])
    with pytest.raises(InvalidFile):
        validate_content("rota.docx", b"PK\x03\x04basura")


def test_filename_cleaning_strips_paths_and_controls():
    assert clean_filename("../../etc/passwd") == "passwd"
    assert clean_filename("C:\\Users\\x\\factura.pdf") == "factura.pdf"
    assert clean_filename("  ..  ") == "documento"
    assert clean_filename("a\x00b\n.pdf") == "ab.pdf"
    assert clean_filename("x" * 400 + ".pdf").endswith(".pdf") and len(clean_filename("x" * 400 + ".pdf")) <= 255
    assert slugify("Estados Bancarios ñ") == "estados-bancarios-n"


# ------------------------------------------------------------------ almacenamiento
def test_storage_save_read_delete_and_atomic(tmp_path):
    st = DocumentStorage(tmp_path)
    cid, did = uuid.uuid4(), uuid.uuid4()
    key = st.make_key(client_id=cid, doc_id=did, extension="pdf", category_slug="facturas", year=2026)
    assert key == f"clients/{cid}/2026/facturas/{did}.pdf"
    st.save(key, b"hola")
    assert st.read(key) == b"hola" and st.exists(key)
    assert not list(tmp_path.rglob("*.part"))
    st.delete(key)
    assert not st.exists(key)
    st.delete(key)  # borrar dos veces no falla


def test_storage_blocks_path_traversal(tmp_path):
    st = DocumentStorage(tmp_path / "root")
    for bad in ("../fuera.txt", "clients/../../fuera.txt", "/etc/passwd", "clients/x/../../../y"):
        with pytest.raises(StorageError):
            st.path_for(bad)
    with pytest.raises(StorageError):
        st.save("../escape.pdf", b"x")
    assert not (tmp_path / "escape.pdf").exists()


def test_storage_key_sanitizes_category_and_extension(tmp_path):
    st = DocumentStorage(tmp_path)
    cid, did = uuid.uuid4(), uuid.uuid4()
    assert "/sin-categoria/" in st.make_key(client_id=cid, doc_id=did, extension="pdf", category_slug="../../x")
    with pytest.raises(StorageError):
        st.make_key(client_id=cid, doc_id=did, extension="../x", category_slug=None)


def test_clients_files_live_in_separate_trees_and_can_be_removed(tmp_path):
    st = DocumentStorage(tmp_path)
    a, b = uuid.uuid4(), uuid.uuid4()
    ka = st.make_key(client_id=a, doc_id=uuid.uuid4(), extension="pdf", category_slug=None)
    kb = st.make_key(client_id=b, doc_id=uuid.uuid4(), extension="pdf", category_slug=None)
    st.save(ka, b"a"); st.save(kb, b"b")
    st.delete_client_tree(a)
    assert not st.exists(ka) and st.exists(kb)


# ------------------------------------------------------------------ clasificación por reglas
def test_rules_suggest_by_keyword_ignoring_case_and_accents():
    assert suggest_category("Factura_Enero.PDF", "pdf", DEFAULT_RULES) == "facturas"
    assert suggest_category("COTIZACIÓN 55.pdf", "pdf", DEFAULT_RULES) == "cotizaciones"
    assert suggest_category("Estado de cuenta banco.pdf", "pdf", DEFAULT_RULES) == "estados-bancarios"
    assert suggest_category("IMG_0001.jpg", "jpg", DEFAULT_RULES) is None


def test_rules_can_match_by_extension_and_combine():
    rules = [{"category": "reportes", "keywords": [], "extensions": ["xlsx"]}, {"category": "facturas", "keywords": ["fac"], "extensions": ["pdf"]}]
    assert suggest_category("cualquier.xlsx", "xlsx", rules) == "reportes"
    assert suggest_category("fac1.pdf", "pdf", rules) == "facturas"
    assert suggest_category("fac1.png", "png", rules) is None
    assert suggest_category("x.pdf", "pdf", [{"category": "a", "keywords": [], "extensions": []}]) is None  # regla vacía no coincide


def test_rule_validation():
    assert validate_rules([{"category": "facturas", "keywords": [" Fac "], "extensions": [".PDF"]}]) == [
        {"category": "facturas", "keywords": ["Fac"], "extensions": ["pdf"]}]
    for bad in ("x", [{"category": "", "keywords": ["a"]}], [{"category": "a", "keywords": []}], [{}] * 51):
        with pytest.raises(ValueError):
            validate_rules(bad)


# ------------------------------------------------------------------ escáner → PDF
def _page_count(pdf: bytes) -> int:
    pypdf = pytest.importorskip("pypdf")
    return len(pypdf.PdfReader(io.BytesIO(pdf)).pages)


def test_build_pdf_joins_pages_in_order():
    pdf = build_pdf([png((200, 100), (255, 0, 0)), jpg((100, 200)), png((50, 50), (0, 0, 255), mode="RGBA")])
    assert pdf.startswith(b"%PDF-")
    assert _page_count(pdf) == 3


def test_build_pdf_single_page_and_downscales_large_images():
    big = png((5000, 3000))
    page = normalize_page(big)
    assert max(page.size) == A4_LONG_SIDE_PX and page.mode == "RGB"
    assert _page_count(build_pdf([big])) == 1


def test_transparent_png_is_flattened_on_white():
    page = normalize_page(png((10, 10), (0, 0, 0, 0), mode="RGBA"))
    assert page.getpixel((5, 5)) == (255, 255, 255)


def test_build_pdf_rejects_bad_input():
    with pytest.raises(InvalidFile):
        build_pdf([])
    with pytest.raises(InvalidFile) as e:
        build_pdf([png(), b"no es una imagen"])
    assert "página 2" in str(e.value)


def test_exif_orientation_is_applied():
    img = Image.new("RGB", (60, 20), (255, 0, 0))
    exif = img.getexif()
    exif[0x0112] = 6  # girar 90°
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    assert normalize_page(buf.getvalue()).size == (20, 60)
