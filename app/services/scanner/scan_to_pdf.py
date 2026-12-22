"""Unión de páginas (imágenes) en un único PDF. Solo depende de Pillow.

La rotación y el recorte los aplica el navegador (WYSIWYG); aquí se normaliza cada página:
orientación EXIF, fondo blanco para transparencias, tamaño máximo equivalente a A4 a 200 ppp y
recompresión JPEG. Si no hay una imagen válida, se rechaza todo el lote con un mensaje claro.
"""
import io

from PIL import Image, ImageOps

from app.services.documents.file_types import MAX_IMAGE_PIXELS, InvalidFile

A4_LONG_SIDE_PX = 2339  # A4 a 200 ppp
RESOLUTION = 200.0
JPEG_QUALITY = 85
THUMBNAIL_PX = 320


def normalize_page(data: bytes, number: int = 1) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.width * src.height > MAX_IMAGE_PIXELS:
                raise InvalidFile(f"La página {number} es demasiado grande.")
            img = ImageOps.exif_transpose(src)
            img.load()
    except InvalidFile:
        raise
    except Exception as exc:
        raise InvalidFile(f"La página {number} está dañada o no es una imagen válida.") from exc
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((A4_LONG_SIDE_PX, A4_LONG_SIDE_PX), Image.LANCZOS)
    return img


def thumbnail(page: bytes) -> bytes:
    """Foto pequeña (JPEG) de una página, para el listado del archivo documental."""
    img = normalize_page(page)
    img.thumbnail((THUMBNAIL_PX, THUMBNAIL_PX), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=80)
    return out.getvalue()


def build_pdf(pages: list[bytes]) -> bytes:
    if not pages:
        raise InvalidFile("Agrega al menos una página.")
    images = [normalize_page(data, n) for n, data in enumerate(pages, start=1)]
    out = io.BytesIO()
    images[0].save(out, format="PDF", save_all=True, append_images=images[1:], resolution=RESOLUTION, quality=JPEG_QUALITY)
    return out.getvalue()
