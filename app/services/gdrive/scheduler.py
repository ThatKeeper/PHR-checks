"""Copia diaria en Google Drive hecha por el servidor local (v1.6).

Antes la disparaba Vercel Cron; ahora los datos viven en la PC, así que es la propia PC quien la programa.
Cada 20 minutos comprueba: si ya pasó la hora configurada (DRIVE_BACKUP_HOUR) y hoy no hay copia correcta, la hace.
Si la PC estuvo apagada a esa hora, la copia se hace en cuanto vuelva a encenderse."""
import asyncio
import logging
from datetime import datetime

from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)
CHECK_EVERY_SECONDS = 20 * 60


def _due(state: dict, hour: int, now: datetime) -> bool:
    if now.hour < hour:
        return False
    last = state.get("last_backup") or {}
    if not last.get("ok") or not last.get("at"):
        return True
    try:
        done = datetime.fromisoformat(last["at"]).astimezone(now.tzinfo)
    except ValueError:
        return True
    return done.date() < now.date()


def run_if_due(hour: int, now: datetime | None = None) -> dict | None:
    from app.core.database import SessionLocal
    from app.services.gdrive import backup, connection

    now = now or datetime.now().astimezone()
    with SessionLocal() as db:
        state = connection.get_state(db)
        if connection.drive_for(db, state) is None or not _due(state, hour, now):
            return None
        return backup.create_backup(db, actor_id=None, ip=None, origin="schedule")


async def daily_backup_loop(hour: int) -> None:
    await asyncio.sleep(60)   # deja arrancar la app y aplicar migraciones
    while True:
        try:
            info = await run_in_threadpool(run_if_due, hour)
            if info:
                logger.info("Copia diaria en Google Drive: %s", info.get("name"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:   # se registra y se reintenta en la próxima vuelta
            logger.error("La copia diaria en Drive falló: %s", exc.__class__.__name__)
        await asyncio.sleep(CHECK_EVERY_SECONDS)
