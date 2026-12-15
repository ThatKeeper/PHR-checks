"""Preparación automática para despliegues sin terminal (Vercel).

En el servidor local esto lo hace scripts/entrypoint.sh (`alembic upgrade head`) y el administrador se crea con
scripts/create_admin.py. En Vercel no hay terminal: la primera petición de cada instancia aplica las migraciones
pendientes y, si todavía no existe ningún administrador, lo crea con BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD.
Con BOOTSTRAP_ADMIN_RESET=true (o si no queda ningún propietario activo) esa cuenta pasa a ser propietaria activa con
esa contraseña: sirve para recuperar el acceso sin terminal.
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
    settings = get_settings()
    if settings.migration_database_url:   # rol con permisos de esquema solo para migrar; la app usa el rol mínimo
        from sqlalchemy import create_engine
        from sqlalchemy.pool import NullPool

        engine = create_engine(settings.migration_database_url, poolclass=NullPool)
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
    from app.models.admin_user import ROLE_OWNER, STATUS_ACTIVE, AdminUser
    from app.services import auth as auth_service

    with SessionLocal() as db:
        if db.get_bind().dialect.name == "postgresql":   # misma exclusión que las migraciones: una sola instancia lo crea
            db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
        email, password = settings.bootstrap_admin_email.strip(), settings.bootstrap_admin_password
        try:
            if not db.scalar(select(func.count()).select_from(AdminUser)):
                auth_service.create_admin(db, email=email, password=password)
                logger.warning("Administrador inicial creado. Borra BOOTSTRAP_ADMIN_PASSWORD de las variables del proyecto.")
                return
            has_owner = db.scalar(select(func.count()).select_from(AdminUser).where(
                AdminUser.role == ROLE_OWNER, AdminUser.status == STATUS_ACTIVE, AdminUser.is_active.is_(True)))
            if has_owner and not settings.bootstrap_admin_reset:
                return   # ya hay propietario: las variables se ignoran (conviene borrarlas)
            # Recuperación: BOOTSTRAP_ADMIN_RESET=true, o no queda ningún propietario activo (p. ej. solo solicitudes pendientes).
            result = auth_service.ensure_owner(db, email=email, password=password)
            if result:
                logger.warning("Acceso del propietario %s con BOOTSTRAP_ADMIN_*. Borra BOOTSTRAP_ADMIN_PASSWORD y "
                               "BOOTSTRAP_ADMIN_RESET de las variables del proyecto.",
                               "creado" if result == "created" else "restablecido")
        except ValueError as exc:   # contraseña corta, correo inválido…: se informa en el registro, sin tumbar la app
            logger.error("No se pudo preparar el administrador inicial: %s", exc)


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
