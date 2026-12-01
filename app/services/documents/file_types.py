"""Validación de archivos subidos. Sin dependencias del resto de la app (se prueba de forma aislada).

Reglas: lista blanca de extensiones; el CONTENIDO real debe coincidir con la extensión (firma del archivo);
imágenes verificadas con Pillow; OOXML (docx/xlsx) verificado como zip con su estructura mínima.
Nunca se confía en el MIME ni en el nombre que envía el navegador.
"""
import io
import os
import re
import unicodedata
import zipfile
from dataclasses import dataclass

ALLOWED = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ALIASES = {"jpeg": "jpg"}
IMAGE_EXTENSIONS = {"jpg", "png", "webp"}
MAX_IMAGE_PIXELS = 80_000_000
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_UNCOMPRESSED = 300 * 1024 * 1024
ALLOWED_TEXT = "PDF, JPG, PNG, WEBP, DOCX y XLSX"


class InvalidFile(ValueError):
    """El archivo no es aceptable; el mensaje se muestra al usuario."""


@dataclass(frozen=True)
class FileInfo:
    extension: str
    mime: str
    kind: str  # pdf | image | office

    @property
    def previewable(self) -> bool:
        return self.kind in ("pdf", "image")


def kind_of(extension: str) -> str:
    return "pdf" if extension == "pdf" else "image" if extension in IMAGE_EXTENSIONS else "office"


def clean_filename(name: str | None, default: str = "documento") -> str:
    """Quita rutas, caracteres de control y longitudes excesivas. El nombre solo se guarda como metadato."""
    base = os.path.basename((name or "").replace("\\", "/"))
    base = "".join(c for c in unicodedata.normalize("NFC", base) if c.isprintable() and c not in '<>:"|?*')
    base = base.strip(" .")
    if not base:
        return default
    if len(base) > 255:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: 250 - len(ext)] + dot + ext) if dot else base[:255]
    return base


def split_ext(filename: str) -> tuple[str, str]:
    stem, dot, ext = filename.rpartition(".")
    if not dot:
        return filename, ""
    ext = ext.lower()
    return stem, ALIASES.get(ext, ext)


def _check_image(data: bytes) -> None:
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > MAX_IMAGE_PIXELS:
                raise InvalidFile("La imagen es demasiado grande (más de 80 megapíxeles).")
            im.verify()
    except InvalidFile:
        raise
    except Exception as exc:  # Pillow lanza varios tipos según el daño
        raise InvalidFile("La imagen está dañada o no es válida.") from exc


def _check_ooxml(data: bytes, ext: str) -> None:
    required = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
                raise InvalidFile("El archivo comprimido es demasiado grande o sospechoso.")
            names = {i.filename for i in infos}
    except zipfile.BadZipFile as exc:
        raise InvalidFile("El archivo está dañado o no es un documento válido.") from exc
    if required not in names:
        raise InvalidFile(f"El contenido no corresponde a un archivo .{ext}.")


def validate_content(filename: str, data: bytes) -> FileInfo:
    _, ext = split_ext(filename)
    if ext not in ALLOWED:
        raise InvalidFile(f"Tipo de archivo no permitido. Se aceptan: {ALLOWED_TEXT}.")
    if not data:
        raise InvalidFile("El archivo está vacío.")
    signatures = {
        "pdf": data.startswith(b"%PDF-"),
        "jpg": data[:3] == b"\xff\xd8\xff",
        "png": data[:8] == b"\x89PNG\r\n\x1a\n",
        "webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP",
        "docx": data[:4] == b"PK\x03\x04",
        "xlsx": data[:4] == b"PK\x03\x04",
    }
    if not signatures[ext]:
        raise InvalidFile(f"El contenido no coincide con la extensión .{ext}.")
    if ext in IMAGE_EXTENSIONS:
        _check_image(data)
    elif ext in ("docx", "xlsx"):
        _check_ooxml(data, ext)
    return FileInfo(extension=ext, mime=ALLOWED[ext], kind=kind_of(ext))


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
