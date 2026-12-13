"""Estado del sistema para Configuración: base de datos, migraciones, almacenamiento y última copia de seguridad.

Solo lectura. El servicio `backup` (compose.yaml) escribe `last_backup.json` en un volumen que la aplicación monta
en SOLO LECTURA (STATUS_DIR): la aplicación nunca tiene acceso a las copias de seguridad en sí.
"""
import json
import logging
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings

logger = logging.getLogger("phr.system")
BACKUP_STATUS_FILE = "last_backup.json"


def _migrations(db: Session) -> dict:
    current = head = None
    try:
        current = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # sin tabla (pruebas con create_all) o sin permisos
        db.rollback()
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parents[2]
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:
        logger.debug("No se pudo leer la cabeza de migraciones", exc_info=True)
    return {"current": current, "head": head, "up_to_date": (current == head) if current and head else None}


def _storage() -> dict:
    if get_settings().effective_storage_backend == "database":
        # Sin disco propio (Vercel): los archivos viven en PostgreSQL y el espacio lo administra el proveedor.
        return {"ok": True, "backend": "database", "free_bytes": None, "total_bytes": None, "used_percent": None}
    root = Path(get_settings().storage_root)
    try:
        usage = shutil.disk_usage(root)
        return {
            "ok": os.access(root, os.W_OK), "free_bytes": usage.free, "total_bytes": usage.total,
            "used_percent": round(100 * (usage.total - usage.free) / usage.total, 1) if usage.total else None,
        }
    except OSError:
        return {"ok": False, "free_bytes": None, "total_bytes": None, "used_percent": None}


def read_backup_status(status_dir: str, stale_hours: int, now: datetime | None = None) -> dict:
    """Interpreta last_backup.json. Nunca lanza: un archivo ausente o dañado es un estado, no un error."""
    now = now or datetime.now(timezone.utc)
    if not status_dir:
        if get_settings().serverless:
            return {"state": "not_configured", "message": "En Vercel no se ejecutan las copias por Docker: la protección de los datos es la del proveedor de la base de datos (en Neon, restauración a un punto en el tiempo desde su panel)."}
        return {"state": "not_configured", "message": "No se configuró STATUS_DIR: la aplicación no puede ver el estado de las copias."}
    path = Path(status_dir) / BACKUP_STATUS_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        finished = datetime.fromisoformat(str(raw["finished_at"]).replace("Z", "+00:00"))
        if finished.tzinfo is None:
            finished = finished.replace(tzinfo=timezone.utc)
        ok = bool(raw.get("ok"))
    except FileNotFoundError:
        return {"state": "never", "message": "Todavía no hay ninguna copia de seguridad registrada."}
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "unreadable", "message": "El registro de la última copia existe pero no se puede leer."}

    age_hours = max(0.0, (now - finished).total_seconds() / 3600)
    state = "failed" if not ok else ("stale" if age_hours > stale_hours else "ok")
    size = raw.get("size_bytes")
    return {
        "state": state, "finished_at": finished.isoformat(), "age_hours": round(age_hours, 1),
        "file": str(raw.get("file", ""))[:200] or None, "size_bytes": size if isinstance(size, int) else None,
        "encrypted": bool(raw.get("encrypted")), "kept": raw.get("kept") if isinstance(raw.get("kept"), int) else None,
        "message": {
            "ok": "Última copia correcta.", "stale": f"La última copia tiene más de {stale_hours} h: revisa la tarea programada.",
            "failed": "La última copia FALLÓ. Revisa los registros del servicio de respaldo.",
        }[state],
    }


def _drive_backup_status(db: Session, stale_hours: int) -> dict | None:
    """Con Google Drive conectado, el estado es el de las copias en Drive (Configuración → Google Drive)."""
    from app.services.gdrive import connection

    try:
        state = connection.get_state(db)
    except Exception:
        db.rollback()
        return None
    if not connection.is_connected(state):
        return None
    last = state.get("last_backup")
    if not last:
        return {"state": "never", "message": "Google Drive está conectado pero todavía no hay copias. Crea la primera en Configuración → Google Drive."}
    finished = datetime.fromisoformat(last["at"])
    age = max(0.0, (datetime.now(timezone.utc) - finished).total_seconds() / 3600)
    if not last.get("ok"):
        return {"state": "failed", "finished_at": finished.isoformat(), "age_hours": round(age, 1),
                "message": f"La última copia en Google Drive falló: {last.get('error', 'motivo desconocido')}"}
    return {"state": "stale" if age > stale_hours else "ok", "finished_at": finished.isoformat(), "age_hours": round(age, 1),
            "size_bytes": last.get("size_bytes"), "encrypted": last.get("encrypted"),
            "message": f"Copia en Google Drive ({state.get('email')}): {last.get('name')}."}


def system_status(db: Session) -> dict:
    s = get_settings()
    database_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        database_ok = False
        db.rollback()
    return {
        "app_version": __version__, "environment": s.app_env, "checked_at": datetime.now(timezone.utc).isoformat(),
        "database": {"ok": database_ok, "migrations": _migrations(db) if database_ok else None},
        "storage": _storage(),
        "backup": _drive_backup_status(db, s.backup_stale_hours) or read_backup_status(s.status_dir, s.backup_stale_hours),
        "https": {"secure_cookies": s.session_cookie_secure},
    }
