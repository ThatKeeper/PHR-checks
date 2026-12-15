"""Google Drive: conexión de la cuenta, carpeta, traslado de documentos y copias de seguridad.

Todo lo que cambia la configuración o toca las copias es solo del propietario. El estado básico (si los documentos
se guardan en Drive) lo ve cualquier usuario, para mostrarlo en el archivo documental."""
import hmac
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_client_ip, require_auth
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import Forbidden, Unauthorized, ValidationFailed
from app.services.documents.storage import get_base_storage
from app.services.gdrive import backup, connection
from app.services.gdrive import storage as drive_storage
from app.services.gdrive.client import DriveError
from app.services.gdrive.crypto import CryptoError
from app.services.registration import require_owner

logger = logging.getLogger("phr.drive")
router = APIRouter(prefix="/drive", tags=["google-drive"])


def _base(request: Request) -> str:
    from app.core.gateway import request_base_url
    return request_base_url(request)


class FolderIn(BaseModel):
    folder_name: str = Field(min_length=1, max_length=100)


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(max_length=20)


@router.get("/status")
def status(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    s = get_settings()
    state = connection.get_state(db)
    connected = connection.is_connected(state) and s.google_configured
    readable = connected and connection.drive_for(db, state) is not None
    out = {
        "configured": s.google_configured, "connected": connected and readable,
        "email": state.get("email") if connected else None,
        "folder_name": state.get("folder_name") or connection.DEFAULT_FOLDER,
        "folder_url": connection.folder_url(state.get("root_folder_id")) if connected else None,
    }
    if auth.user.role != "owner":
        return out
    quota = None
    if out["connected"]:
        try:
            quota = connection.drive_for(db, state).about()
        except DriveError as exc:
            logger.warning("No se pudo leer el espacio de Drive: %s", exc.reason or exc.status)
            out["error"] = "Google Drive no respondió o retiró el acceso. Si persiste, vuelve a conectarlo."
    out.update({
        "token_unreadable": connection.is_connected(state) and not readable,
        "previous_email": state.get("email") if not out["connected"] else None,
        "redirect_uri": connection.redirect_uri(_base(request)),
        "quota": quota,
        "pending_documents": drive_storage.pending_count(db),
        "last_backup": state.get("last_backup"),
        "backup_encrypted": bool(s.backup_passphrase and "CAMBIAR" not in s.backup_passphrase),
        "backup_keep": s.backup_keep,
        "cron_configured": bool(s.cron_secret),
    })
    return out


@router.post("/connect")
def connect(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Devuelve la dirección de Google a la que el navegador debe ir para elegir la cuenta y dar permiso."""
    require_owner(auth.user)
    return {"url": connection.authorization_url(db, auth.session.id, _base(request))}


@router.get("/oauth/callback", include_in_schema=False)
def oauth_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
                   auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Vuelta desde Google. Siempre termina en Configuración con el resultado en la dirección (?drive=…)."""
    def back(result: str, message: str | None = None) -> RedirectResponse:
        query = urlencode({"drive": result, **({"msg": message} if message else {})})
        return RedirectResponse(f"/?{query}#/configuracion", status_code=303)

    if error:
        return back("cancelled" if error == "access_denied" else "error", None if error == "access_denied" else f"Google respondió: {error}")
    if not code or not state:
        return back("error", "Faltan datos en la respuesta de Google.")
    try:
        require_owner(auth.user)
        connection.complete_connection(db, code=code, state_param=state, session_id=auth.session.id, actor_id=auth.user.id,
                                       ip=get_client_ip(request), request_base=_base(request))
    except Forbidden as exc:
        return back("error", exc.message)
    except DriveError as exc:
        db.rollback()
        logger.warning("No se pudo completar la conexión con Google Drive: %s", exc.reason or exc.status)
        return back("error", str(exc)[:200])
    return back("connected")


@router.post("/disconnect", status_code=204)
def disconnect(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    connection.disconnect(db, actor_id=auth.user.id, ip=get_client_ip(request))
    return Response(status_code=204)


@router.put("/folder")
def rename_folder(payload: FolderIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    state = connection.rename_folder(db, name=payload.folder_name, actor_id=auth.user.id, ip=get_client_ip(request))
    return {"folder_name": state["folder_name"]}


@router.post("/migrate")
def migrate(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Mueve una tanda de documentos existentes a Drive. La interfaz repite la llamada hasta que `remaining` sea 0."""
    require_owner(auth.user)
    return drive_storage.migrate_batch(db, base=get_base_storage())


# ------------------------------------------------------------------ copias de seguridad
@router.get("/backups")
def list_backups(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    return {"items": backup.list_backups(db)}


@router.post("/backups", status_code=201)
def create_backup(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    return backup.create_backup(db, actor_id=auth.user.id, ip=get_client_ip(request), origin="manual")


@router.get("/backups/{file_id}/download")
def download_backup(file_id: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    name, data = backup.download_backup(db, file_id)
    return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/backups/{file_id}/restore")
def restore_backup(file_id: str, payload: RestoreIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    require_owner(auth.user)
    if payload.confirm.strip().upper() != "RESTAURAR":
        raise ValidationFailed("confirm", "Escribe RESTAURAR para confirmar.")
    _, data = backup.download_backup(db, file_id)
    try:
        content = backup.unpack(data)
    except CryptoError as exc:
        raise ValidationFailed("file", str(exc)) from exc
    return backup.restore(db, content, actor_id=auth.user.id, ip=get_client_ip(request))


@router.get("/backup/cron", include_in_schema=False)
def backup_cron(request: Request, db: Session = Depends(get_db)):
    """Copia diaria (Vercel Cron). Vercel envía «Authorization: Bearer <CRON_SECRET>»; sin CRON_SECRET no se ejecuta."""
    secret = get_settings().cron_secret
    sent = request.headers.get("authorization", "")
    if not secret or not hmac.compare_digest(sent.encode(), f"Bearer {secret}".encode()):
        raise Unauthorized("Falta la clave de la tarea programada.")
    state = connection.get_state(db)
    if connection.drive_for(db, state) is None:
        return {"skipped": "Google Drive no está conectado."}
    return backup.create_backup(db, actor_id=None, ip=None, origin="cron")
