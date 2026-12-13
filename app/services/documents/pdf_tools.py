"""Lectura y renderizado de PDF con PyMuPDF (importación diferida: solo se exige al usarlo)."""
from app.services.documents.file_types import InvalidFile


def _fitz():
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("PyMuPDF no está instalado (pip install -r requirements.txt).") from exc
    return fitz


def _open(data: bytes | None = None, path: str | None = None):
    fitz = _fitz()
    try:
        doc = fitz.open(stream=data, filetype="pdf") if data is not None else fitz.open(path)
    except Exception as exc:
        raise InvalidFile("El PDF está dañado o no se puede leer.") from exc
    if doc.needs_pass or doc.is_encrypted:
        doc.close()
        raise InvalidFile("El PDF está protegido con contraseña. Quítale la protección y vuelve a subirlo.")
    if doc.page_count < 1:
        doc.close()
        raise InvalidFile("El PDF no tiene páginas.")
    return doc


def page_count(data: bytes) -> int:
    doc = _open(data=data)
    try:
        return doc.page_count
    finally:
        doc.close()


def render_page_png(source: bytes | str, page_index: int, zoom: float = 1.6) -> tuple[bytes, int]:
    """Devuelve (PNG de la página, total de páginas). `source`: contenido del PDF (bytes) o ruta en disco."""
    fitz = _fitz()
    doc = _open(data=source) if isinstance(source, (bytes, bytearray)) else _open(path=source)
    try:
        if not 0 <= page_index < doc.page_count:
            raise InvalidFile("La página no existe.")
        pix = doc.load_page(page_index).get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png"), doc.page_count
    finally:
        doc.close()


def pdf_to_jpegs(data: bytes, max_pages: int, dpi: int = 150) -> list[bytes]:
    """Convierte un PDF importado al escáner en una imagen por página."""
    fitz = _fitz()
    doc = _open(data=data)
    try:
        if doc.page_count > max_pages:
            raise InvalidFile(f"El PDF tiene {doc.page_count} páginas y el máximo por escaneo es {max_pages}.")
        zoom = dpi / 72
        return [doc.load_page(i).get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("jpeg", jpg_quality=88)
                for i in range(doc.page_count)]
    finally:
        doc.close()
