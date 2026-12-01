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


class DocumentStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, storage_key: str) -> Path:
        path = (self.root / storage_key).resolve()
        if self.root != path and self.root not in path.parents:
            raise StorageError("Ruta de almacenamiento no válida.")
        return path

    def make_key(self, *, client_id: uuid.UUID, doc_id: uuid.UUID, extension: str, category_slug: str | None, year: int | None = None) -> str:
        category = category_slug if category_slug and _SAFE_SEGMENT.match(category_slug) else "sin-categoria"
        if not re.fullmatch(r"[a-z0-9]{1,8}", extension):
            raise StorageError("Extensión no válida.")
        return f"clients/{client_id}/{year or date.today().year}/{category}/{doc_id}.{extension}"

    def save(self, storage_key: str, data: bytes) -> None:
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


@lru_cache
def get_storage() -> DocumentStorage:
    from app.core.config import get_settings

    return DocumentStorage(get_settings().storage_root)
