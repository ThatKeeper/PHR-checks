"""Almacenamiento privado de archivos, FUERA del directorio público.

El nombre físico lo genera el servidor (UUID); el nombre original es solo metadato. Toda ruta se resuelve
y se verifica que quede dentro de la raíz: no hay forma de leer ni escribir fuera de `storage_root`
ni de construir la ubicación de archivos de otro cliente a partir de datos del navegador.
"""
import os
import re
import shutil
import uuid
from datetime import date
from functools import lru_cache
from pathlib import Path

_SAFE_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9-]{0,98}$")


class StorageError(RuntimeError):
    pass


class _KeyMaker:
    def make_key(self, *, client_id: uuid.UUID, doc_id: uuid.UUID, extension: str, category_slug: str | None, year: int | None = None) -> str:
        category = category_slug if category_slug and _SAFE_SEGMENT.match(category_slug) else "sin-categoria"
        if not re.fullmatch(r"[a-z0-9]{1,8}", extension):
            raise StorageError("Extensión no válida.")
        return f"clients/{client_id}/{year or date.today().year}/{category}/{doc_id}.{extension}"


class DocumentStorage(_KeyMaker):
    """Archivos en disco (servidor local con Docker)."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, storage_key: str) -> Path:
        path = (self.root / storage_key).resolve()
        if self.root != path and self.root not in path.parents:
            raise StorageError("Ruta de almacenamiento no válida.")
        return path

    def save(self, storage_key: str, data: bytes, **_meta) -> None:
        path = self.path_for(storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)  # escritura atómica: nunca queda un archivo a medias

    def read(self, storage_key: str) -> bytes:
        return self.path_for(storage_key).read_bytes()

    def exists(self, storage_key: str) -> bool:
        return self.path_for(storage_key).is_file()

    def delete(self, storage_key: str) -> None:
        try:
            self.path_for(storage_key).unlink(missing_ok=True)
        except OSError:
            pass

    def delete_client_tree(self, client_id: uuid.UUID) -> None:
        tree = self.path_for(f"clients/{client_id}")
        if tree.is_dir():
            shutil.rmtree(tree, ignore_errors=True)


_KEY_RE = re.compile(r"^clients/[0-9a-f-]{36}/\d{4}/[a-z0-9-]{1,99}/[0-9a-f-]{36}\.[a-z0-9]{1,8}$")


class DatabaseStorage(_KeyMaker):
    """Archivos dentro de PostgreSQL (tabla document_files), para entornos sin disco permanente como Vercel.

    Cada operación usa su propia sesión y confirma en el acto, igual que escribir un archivo en disco: el servicio de
    documentos ya compensa (borra el contenido) si después falla el registro del documento."""

    def _check(self, storage_key: str) -> str:
        if not _KEY_RE.match(storage_key):
            raise StorageError("Clave de almacenamiento no válida.")
        return storage_key

    def save(self, storage_key: str, data: bytes, **_meta) -> None:
        from app.core.database import SessionLocal
        from app.models.document_file import DocumentFile

        with SessionLocal() as db:
            db.merge(DocumentFile(storage_key=self._check(storage_key), data=data))
            db.commit()

    def read(self, storage_key: str) -> bytes:
        from app.core.database import SessionLocal
        from app.models.document_file import DocumentFile

        with SessionLocal() as db:
            row = db.get(DocumentFile, self._check(storage_key))
            if row is None:
                raise FileNotFoundError(storage_key)
            return bytes(row.data)

    def exists(self, storage_key: str) -> bool:
        from sqlalchemy import select

        from app.core.database import SessionLocal
        from app.models.document_file import DocumentFile

        with SessionLocal() as db:
            return db.scalar(select(DocumentFile.storage_key).where(DocumentFile.storage_key == self._check(storage_key))) is not None

    def delete(self, storage_key: str) -> None:
        from sqlalchemy import delete

        from app.core.database import SessionLocal
        from app.models.document_file import DocumentFile

        with SessionLocal() as db:
            db.execute(delete(DocumentFile).where(DocumentFile.storage_key == self._check(storage_key)))
            db.commit()

    def delete_client_tree(self, client_id: uuid.UUID) -> None:
        from sqlalchemy import delete

        from app.core.database import SessionLocal
        from app.models.document_file import DocumentFile

        prefix = f"clients/{uuid.UUID(str(client_id))}/"   # el UUID validado evita comodines en el LIKE
        with SessionLocal() as db:
            db.execute(delete(DocumentFile).where(DocumentFile.storage_key.startswith(prefix, autoescape=True)))
            db.commit()


@lru_cache
def get_base_storage() -> DocumentStorage | DatabaseStorage:
    """El almacenamiento propio del servidor: disco (servidor local) o PostgreSQL (Vercel)."""
    from app.core.config import get_settings

    settings = get_settings()
    if settings.effective_storage_backend == "database":
        return DatabaseStorage()
    return DocumentStorage(settings.storage_root)


@lru_cache
def get_storage():
    """Almacenamiento de documentos: el propio del servidor y, si está conectado, Google Drive (ver gdrive/storage.py)."""
    from app.services.gdrive.storage import HybridStorage

    return HybridStorage(get_base_storage())
