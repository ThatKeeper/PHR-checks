"""Copias de seguridad de la base de datos en Google Drive (en «<carpeta>/Copias de seguridad»).

Formato: JSON comprimido (gzip) con todas las tablas de datos y, si hay BACKUP_PASSPHRASE, cifrado con AES-256-GCM.
No incluye sesiones ni intentos de inicio de sesión (datos efímeros) ni el contenido de los documentos: los documentos
en Drive ya están en Drive, y los que sigan en la base de datos conviene moverlos a Drive (Configuración).

Se ejecuta a mano desde Configuración y cada día con Vercel Cron (vercel.json → /api/v1/drive/backup/cron)."""
import base64
import gzip
import json
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, LargeBinary, Numeric, Uuid, delete, select, text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.core.database import Base
from app.core.errors import NotFound, ValidationFailed
from app.models.mixins import utcnow
from app.services import audit
from app.services.gdrive import connection
from app.services.gdrive.crypto import decrypt_backup, encrypt_backup, is_encrypted_backup

logger = logging.getLogger("phr.backup")
FORMAT = "phr-contable-backup"
SKIP_TABLES = {"sessions", "login_attempts", "document_files"}
PREFIX = "phr-copia-"


# ------------------------------------------------------------------ serialización
def _encode(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$b64": base64.b64encode(bytes(value)).decode()}
    if isinstance(value, (dict, list)):
        return value
    return str(value)


def _decode(column, value):
    if value is None:
        return None
    t = column.type
    if isinstance(value, dict) and "$b64" in value and isinstance(t, LargeBinary):
        return base64.b64decode(value["$b64"])
    if isinstance(t, Uuid):
        return uuid.UUID(value)
    if isinstance(t, DateTime):
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo or not t.timezone else dt.replace(tzinfo=timezone.utc)
    if isinstance(t, Date):
        return date.fromisoformat(value)
    if isinstance(t, Numeric):
        return Decimal(value)
    if isinstance(t, Boolean):
        return bool(value)
    return value


def _tables():
    import app.models  # noqa: F401  (registra todas las tablas)

    return [t for t in Base.metadata.sorted_tables if t.name not in SKIP_TABLES]


def _revision(db: Session) -> str | None:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        db.rollback()
        return None


def dump(db: Session) -> dict:
    tables = {}
    for table in _tables():
        cols = [c.name for c in table.columns]
        rows = db.execute(select(table)).all()
        tables[table.name] = {"columns": cols, "rows": [[_encode(v) for v in row] for row in rows]}
    return {"format": FORMAT, "version": 1, "app_version": __version__, "revision": _revision(db),
            "created_at": utcnow().isoformat(), "tables": tables}


def pack(payload: dict) -> tuple[bytes, bool]:
    raw = gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(), compresslevel=6)
    passphrase = get_settings().backup_passphrase
    if passphrase and "CAMBIAR" not in passphrase:
        return encrypt_backup(raw, passphrase), True
    return raw, False


def unpack(data: bytes) -> dict:
    if is_encrypted_backup(data):
        data = decrypt_backup(data, get_settings().backup_passphrase)
    try:
        payload = json.loads(gzip.decompress(data))
    except (OSError, ValueError) as exc:
        raise ValidationFailed("file", "El archivo no es una copia de seguridad válida de PHR Consultas.") from exc
    if payload.get("format") != FORMAT:
        raise ValidationFailed("file", "El archivo no es una copia de seguridad de PHR Consultas.")
    return payload


# ------------------------------------------------------------------ crear, listar, descargar
def _backups_folder(db: Session, drive, state: dict) -> str:
    return connection.ensure_folder(db, drive, state, [("backups", connection.BACKUPS_FOLDER)])


def _record(db: Session, info: dict) -> None:
    state = connection.get_state(db)
    state["last_backup"] = info
    connection.save_state(db, state)
    db.commit()


def create_backup(db: Session, *, actor_id: uuid.UUID | None, ip: str | None, origin: str) -> dict:
    drive, state = connection.require_drive(db)
    started = utcnow()
    try:
        data, encrypted = pack(dump(db))
        name = f"{PREFIX}{started.strftime('%Y-%m-%d_%H%M')}.json.gz{'.enc' if encrypted else ''}"
        folder = _backups_folder(db, drive, state)
        meta = drive.upload(name, folder, data, "application/octet-stream", {"phr_backup": "1"})
    except Exception as exc:
        db.rollback()
        logger.error("La copia de seguridad en Drive falló: %s", exc.__class__.__name__)
        _record(db, {"ok": False, "at": started.isoformat(), "error": str(exc)[:300], "origin": origin})
        raise
    removed = prune(db, drive, folder)
    info = {"ok": True, "at": utcnow().isoformat(), "name": name, "file_id": meta["id"], "size_bytes": len(data),
            "encrypted": encrypted, "origin": origin, "removed": removed}
    _record(db, info)
    audit.record(db, action="create", entity_type="backup", admin_user_id=actor_id, ip_address=ip,
                 after={"name": name, "size_bytes": len(data), "encrypted": encrypted, "origin": origin})
    db.commit()
    return info


def prune(db: Session, drive, folder: str) -> int:
    keep = max(1, get_settings().backup_keep)
    files = list_files(drive, folder)
    old = files[keep:]
    for f in old:
        drive.delete(f["id"])
    return len(old)


def list_files(drive, folder: str) -> list[dict]:
    files = drive.list(f"'{folder}' in parents and trashed = false and name contains '{PREFIX}'",
                       fields="files(id,name,size,createdTime)", order_by="createdTime desc")
    return sorted(files, key=lambda f: f.get("createdTime", ""), reverse=True)


def list_backups(db: Session) -> list[dict]:
    drive, state = connection.require_drive(db)
    folder = _backups_folder(db, drive, state)
    return [{"id": f["id"], "name": f["name"], "size_bytes": int(f.get("size") or 0), "created_at": f.get("createdTime"),
             "encrypted": f["name"].endswith(".enc")} for f in list_files(drive, folder)]


def download_backup(db: Session, file_id: str) -> tuple[str, bytes]:
    drive, state = connection.require_drive(db)
    folder = _backups_folder(db, drive, state)
    info = drive.get(file_id, "id,name,parents,trashed")
    if not info or info.get("trashed") or folder not in (info.get("parents") or []) or not info["name"].startswith(PREFIX):
        raise NotFound("La copia no existe.")
    return info["name"], drive.download(file_id)


# ------------------------------------------------------------------ restaurar
# Migraciones que solo AÑADEN tablas o columnas con valor por defecto: una copia de la revisión anterior se puede
# restaurar en la nueva (lo que falta toma su valor por defecto). Así los datos de la v1.5 entran en la v1.6.
_REVISIONS = ("0006", "0007", "0008", "0009", "0010", "0011")
ADDITIVE_UPGRADES = {old: set(_REVISIONS[i + 1:]) for i, old in enumerate(_REVISIONS)}


def revision_compatible(backup_rev: str | None, current_rev: str | None) -> bool:
    if not backup_rev or not current_rev or backup_rev == current_rev:
        return True
    return current_rev in ADDITIVE_UPGRADES.get(backup_rev, set())


def restore(db: Session, payload: dict, *, actor_id: uuid.UUID | None, ip: str | None) -> dict:
    """Reemplaza TODOS los datos por los de la copia, en una sola transacción (si algo falla, no cambia nada).
    Se conserva la conexión actual con Google Drive y se cierran todas las sesiones (los usuarios pueden cambiar)."""
    current = _revision(db)
    if not revision_compatible(payload.get("revision"), current):
        raise ValidationFailed("file", f"La copia es de otra versión de la base de datos ({payload['revision']}; la actual es {current}). "
                                       "Actualiza la aplicación a la misma versión antes de restaurar.")
    drive_state = connection.get_state(db)
    tables = _tables()
    data = payload.get("tables", {})
    counts = {}
    try:
        from app.models.login_attempt import LoginAttempt
        from app.models.session import UserSession

        db.execute(delete(UserSession))
        db.execute(delete(LoginAttempt))
        for table in reversed(tables):
            db.execute(table.delete())
        db.expunge_all()   # los objetos que la sesión tenía cargados ya no existen en la base de datos
        for table in tables:
            block = data.get(table.name)
            if not block:
                continue
            rows = [{c: _decode(table.c[c], v) for c, v in zip(block["columns"], row) if c in table.c} for row in block["rows"]]
            missing = [c for c in table.columns if rows and c.name not in rows[0]]
            for column in missing:   # copia de una revisión anterior: columnas nuevas con su valor por defecto
                default = column.default.arg if column.default is not None and not callable(column.default.arg) else None
                for r in rows:
                    r[column.name] = default
            if table.name == "app_settings":
                rows = [r for r in rows if r.get("key") != connection.SETTING_KEY]
            for i in range(0, len(rows), 500):
                db.execute(table.insert(), rows[i:i + 500])
            counts[table.name] = len(rows)
        if drive_state:
            connection.save_state(db, drive_state)
        audit.record(db, action="update", entity_type="backup", admin_user_id=None, ip_address=ip,
                     after={"restored_from": payload.get("created_at"), "by": str(actor_id) if actor_id else None,
                            "rows": sum(counts.values())})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"restored_from": payload.get("created_at"), "rows": counts}
