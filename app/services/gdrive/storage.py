"""Almacenamiento de documentos con Google Drive.

`HybridStorage` envuelve el almacenamiento de siempre (disco en el servidor local, PostgreSQL en Vercel):
- Con Drive conectado, los archivos NUEVOS se suben a Drive, a «<carpeta>/Clientes/<cliente>/<año>/<categoría>».
- Al leer o borrar, la tabla drive_files dice si el archivo está en Drive o en el almacenamiento original. Así los
  documentos anteriores siguen funcionando y se pueden mover a Drive cuando se quiera (Configuración → Google Drive).
La clave privada (`storage_key`) no cambia y sigue sin exponerse al navegador."""
import time
import uuid

from sqlalchemy import select

from app.services.documents.storage import StorageError, _KeyMaker, _KEY_RE


def _session():
    from app.core.database import SessionLocal

    return SessionLocal()


def _folder_path(db, key: str) -> list[tuple[str, str]]:
    """clients/<cliente>/<año>/<categoría>/<archivo> → carpetas legibles en Drive, con claves estables."""
    from app.models.client import Client
    from app.models.document import DocumentCategory
    from app.services.gdrive.connection import CLIENTS_FOLDER

    _, client_id, year, slug, _name = key.split("/")
    client = db.get(Client, uuid.UUID(client_id))
    label = client.legal_name if client else client_id
    if client and getattr(client, "rnc", None):
        label = f"{label} ({client.rnc})"
    category = db.scalar(select(DocumentCategory).where(DocumentCategory.slug == slug))
    cat_name = category.name if category else ("Sin categoría" if slug == "sin-categoria" else slug)
    base = f"clients/{client_id}"
    return [("clients", CLIENTS_FOLDER), (base, label[:120]), (f"{base}/{year}", year), (f"{base}/{year}/{slug}", cat_name)]


def upload_to_drive(db, drive, state: dict, key: str, data: bytes, *, filename: str | None, mime: str | None) -> str:
    from app.models.drive_file import DriveFile
    from app.services.gdrive import connection
    from app.services.gdrive.client import DriveError

    if not _KEY_RE.match(key):
        raise StorageError("Clave de almacenamiento no válida.")
    path = _folder_path(db, key)
    name = filename or key.rsplit("/", 1)[1]
    props = {"phr_key": key}
    try:
        folder = connection.ensure_folder(db, drive, state, path)
        meta = drive.upload(name, folder, data, mime or "application/octet-stream", props)
    except DriveError as exc:
        if exc.status != 404:
            raise
        # Una carpeta en caché ya no existe (la borraron en Drive): se olvidan las del cliente y se recrean.
        connection.forget_folders(db, state, prefix=f"clients/{key.split('/')[1]}")
        folder = connection.ensure_folder(db, drive, connection.get_state(db), path)
        meta = drive.upload(name, folder, data, mime or "application/octet-stream", props)
    db.merge(DriveFile(storage_key=key, file_id=meta["id"], size_bytes=len(data)))
    db.commit()
    return meta["id"]


from app.core.errors import AppError  # noqa: E402


class DriveRequired(AppError):
    """Sin Drive conectado no se guarda ningún archivo en la base de datos de la nube (espacio limitado, ~1 GB)."""
    status_code = 409
    code = "drive_required"
    message = ("Los archivos se guardan en Google Drive y no está conectado. Pide al propietario que lo conecte en "
               "Configuración → Google Drive; hasta entonces no se pueden subir documentos ni escaneos.")


class HybridStorage(_KeyMaker):
    def __init__(self, base):
        self.base = base

    def __getattr__(self, name):          # root, path_for… del almacenamiento en disco (pruebas y herramientas)
        return getattr(self.base, name)

    @staticmethod
    def _mapped(db, key: str):
        from app.models.drive_file import DriveFile

        return db.get(DriveFile, key)

    def save(self, storage_key: str, data: bytes, *, filename: str | None = None, mime: str | None = None) -> None:
        from app.services.gdrive import connection

        with _session() as db:
            state = connection.get_state(db)
            drive = connection.drive_for(db, state)
            if drive is None:
                from app.core.config import get_settings

                if get_settings().files_require_drive:
                    raise DriveRequired()
                self.base.save(storage_key, data)
                return
            upload_to_drive(db, drive, state, storage_key, data, filename=filename, mime=mime)

    def read(self, storage_key: str) -> bytes:
        from app.services.gdrive import connection

        with _session() as db:
            row = self._mapped(db, storage_key)
            if row is None:
                return self.base.read(storage_key)
            drive = connection.drive_for(db)
            if drive is None:
                raise connection.DriveUnavailable("Este documento está en Google Drive, que no está conectado. Vuelve a conectarlo en Configuración.")
            return drive.download(row.file_id)

    def exists(self, storage_key: str) -> bool:
        with _session() as db:
            return self._mapped(db, storage_key) is not None or self.base.exists(storage_key)

    def delete(self, storage_key: str) -> None:
        from app.services.gdrive import connection

        with _session() as db:
            row = self._mapped(db, storage_key)
            if row is None:
                self.base.delete(storage_key)
                return
            drive = connection.drive_for(db)
            if drive is not None:
                drive.delete(row.file_id)   # se borra definitivamente, igual que en disco
            db.delete(row)
            db.commit()

    def delete_client_tree(self, client_id: uuid.UUID) -> None:
        from app.models.drive_file import DriveFile
        from app.services.gdrive import connection

        prefix = f"clients/{uuid.UUID(str(client_id))}/"
        with _session() as db:
            rows = db.scalars(select(DriveFile).where(DriveFile.storage_key.startswith(prefix, autoescape=True))).all()
            if rows:
                state = connection.get_state(db)
                drive = connection.drive_for(db, state)
                folder = state.get("folders", {}).get(prefix.rstrip("/"))
                if drive is not None:
                    if folder:
                        drive.delete(folder)       # borra la carpeta del cliente con todo su contenido
                    else:
                        for r in rows:
                            drive.delete(r.file_id)
                for r in rows:
                    db.delete(r)
                if folder:
                    connection.forget_folders(db, state, prefix=prefix.rstrip("/"))
                db.commit()
        self.base.delete_client_tree(client_id)


# ------------------------------------------------------------------ mover los documentos existentes a Drive
def pending_count(db) -> int:
    from sqlalchemy import func

    from app.models.document import Document
    from app.models.drive_file import DriveFile

    return db.scalar(select(func.count()).select_from(Document).where(~Document.storage_key.in_(select(DriveFile.storage_key)))) or 0


def migrate_batch(db, *, base, max_seconds: float = 40.0, max_files: int = 40) -> dict:
    """Sube a Drive documentos que todavía están en el almacenamiento original y los borra de allí (libera espacio en
    la base de datos). Se hace por tandas para no pasar el tiempo máximo de una petición en Vercel."""
    from app.models.document import Document
    from app.models.drive_file import DriveFile
    from app.services.gdrive import connection

    drive, state = connection.require_drive(db)
    started, moved, missing = time.monotonic(), 0, 0
    docs = db.scalars(select(Document).where(~Document.storage_key.in_(select(DriveFile.storage_key)))
                      .order_by(Document.uploaded_at).limit(max_files)).all()
    for doc in docs:
        if time.monotonic() - started > max_seconds:
            break
        try:
            data = base.read(doc.storage_key)
        except (FileNotFoundError, IsADirectoryError, StorageError):
            missing += 1
            continue
        upload_to_drive(db, drive, connection.get_state(db), doc.storage_key, data, filename=doc.original_filename, mime=doc.mime_type)
        base.delete(doc.storage_key)
        moved += 1
    return {"moved": moved, "missing": missing, "remaining": max(0, pending_count(db) - missing)}
