"""Preparación automática para despliegues sin terminal (Vercel).

En el servidor local esto lo hace scripts/entrypoint.sh (`alembic upgrade head`) y el administrador se crea con
scripts/create_admin.py. En Vercel no hay terminal: la primera petición de cada instancia aplica las migraciones
pendientes y, si todavía no existe ningún administrador, lo crea con BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD.
Varias instancias pueden arrancar a la vez: un bloqueo consultivo de PostgreSQL hace que solo una migre."""
import logging
import threading
from pathlib import Path

from sqlalchemy import func, select, text

from app.core.config import get_settings

logger = logging.getLogger("phr.bootstrap")
ROOT = Path(__file__).resolve().parents[2]
_LOCK_ID = 7_406_214_001   # identificador arbitrario y fijo del bloqueo consultivo
_done = False
_guard = threading.Lock()


def _migrate(engine) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()   # sin alembic.ini: así no se reconfigura el registro (logging) de la aplicación
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def _bootstrap_admin() -> None:
    settings = get_settings()
    if not (settings.bootstrap_admin_email and settings.bootstrap_admin_password):
        return
    from app.core.database import SessionLocal
    from app.models.admin_user import AdminUser
    from app.services import auth as auth_service

    with SessionLocal() as db:
        if db.get_bind().dialect.name == "postgresql":   # misma exclusión que las migraciones: una sola instancia lo crea
            db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
        if db.scalar(select(func.count()).select_from(AdminUser)):
            return   # ya hay administrador: las variables se ignoran (conviene borrarlas)
        try:
            auth_service.create_admin(db, email=settings.bootstrap_admin_email.strip(), password=settings.bootstrap_admin_password)
            logger.warning("Administrador inicial creado. Borra BOOTSTRAP_ADMIN_PASSWORD de las variables del proyecto.")
        except ValueError as exc:   # contraseña corta, correo inválido…: se informa en el registro, sin tumbar la app
            logger.error("No se pudo crear el administrador inicial: %s", exc)


def ensure_ready() -> None:
    """Idempotente y barata después de la primera vez (un indicador en memoria)."""
    global _done
    if _done:
        return
    with _guard:
        if _done:
            return
        from app.core.database import engine

        _migrate(engine)
        _bootstrap_admin()
        _done = True
