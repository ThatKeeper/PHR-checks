"""Conexión con la cuenta de Google Drive elegida por el propietario y carpetas de la aplicación en ese Drive.

Se guarda en app_settings («google_drive»): correo de la cuenta, token de actualización CIFRADO, carpeta raíz y la caché
de carpetas creadas (clientes, años, categorías, copias). El token nunca sale del servidor."""
import base64
import hashlib
import hmac
import json
import re
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, Forbidden, ValidationFailed
from app.models.app_setting import AppSetting
from app.models.mixins import utcnow
from app.services import audit
from app.services.gdrive import client as gclient
from app.services.gdrive.crypto import CryptoError, decrypt_secret, encrypt_secret

SETTING_KEY = "google_drive"
DEFAULT_FOLDER = "PHR Consultas"
CLIENTS_FOLDER = "Clientes"
BACKUPS_FOLDER = "Copias de seguridad"
CALLBACK_PATH = "/api/v1/drive/oauth/callback"
STATE_MAX_AGE = 900   # 15 minutos para completar el inicio de sesión en Google


class DriveUnavailable(AppError):
    status_code = 503
    code = "drive_unavailable"
    message = "Google Drive no está disponible en este momento."


# ------------------------------------------------------------------ estado guardado
def _row(db: Session) -> AppSetting | None:
    return db.scalar(select(AppSetting).where(AppSetting.key == SETTING_KEY))


def get_state(db: Session) -> dict:
    row = _row(db)
    return dict(row.value) if row else {}


def save_state(db: Session, value: dict) -> None:
    row = _row(db)
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=value))
    else:
        row.value = value          # se reasigna el dict completo para que SQLAlchemy detecte el cambio
    db.flush()


def is_connected(state: dict) -> bool:
    return bool(state.get("token") and state.get("root_folder_id"))


def drive_for(db: Session, state: dict | None = None) -> gclient.Drive | None:
    state = get_state(db) if state is None else state
    if not is_connected(state) or not get_settings().google_configured:
        return None
    try:
        return gclient.Drive(decrypt_secret(state["token"]))
    except CryptoError:
        return None


def require_drive(db: Session) -> tuple[gclient.Drive, dict]:
    state = get_state(db)
    drive = drive_for(db, state)
    if drive is None:
        raise DriveUnavailable("Google Drive no está conectado. Conéctalo en Configuración → Google Drive.")
    return drive, state


def folder_url(folder_id: str | None) -> str | None:
    return f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else None


def file_url(file_id: str) -> str:
    return f"https://drive.google.com/file/d/{file_id}/view"


# ------------------------------------------------------------------ OAuth
def redirect_uri(request_base: str | None = None) -> str:
    from app.services.registration import public_base_url

    return public_base_url(request_base) + CALLBACK_PATH


def _sign(payload: bytes) -> str:
    key = hashlib.sha256(b"phr-gdrive-state:" + get_settings().app_secret_key.encode()).digest()
    return base64.urlsafe_b64encode(hmac.new(key, payload, hashlib.sha256).digest()).decode().rstrip("=")


def make_state(session_id: uuid.UUID) -> str:
    """El `state` va firmado y atado a la sesión que inició la conexión (protege contra CSRF en la vuelta de Google)."""
    payload = json.dumps({"s": hashlib.sha256(str(session_id).encode()).hexdigest()[:32], "t": int(time.time())}).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    return f"{body}.{_sign(payload)}"


def check_state(state: str, session_id: uuid.UUID) -> None:
    try:
        body, sig = state.split(".", 1)
        payload = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(payload)
    except (ValueError, TypeError) as exc:
        raise Forbidden("La respuesta de Google no es válida. Vuelve a intentarlo.") from exc
    if not hmac.compare_digest(sig, _sign(payload)):
        raise Forbidden("La respuesta de Google no es válida. Vuelve a intentarlo.")
    if data.get("s") != hashlib.sha256(str(session_id).encode()).hexdigest()[:32]:
        raise Forbidden("La conexión se inició en otra sesión. Vuelve a intentarlo desde Configuración.")
    if time.time() - int(data.get("t", 0)) > STATE_MAX_AGE:
        raise Forbidden("El enlace de conexión caducó. Vuelve a intentarlo.")


def authorization_url(db: Session, session_id: uuid.UUID, request_base: str | None) -> str:
    if not get_settings().google_configured:
        raise DriveUnavailable("Faltan GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET en las variables del servidor (ver docs/google-drive.md).")
    return gclient.authorization_url(redirect_uri(request_base), make_state(session_id), get_state(db).get("email"))


def complete_connection(db: Session, *, code: str, state_param: str, session_id: uuid.UUID, actor_id: uuid.UUID,
                        ip: str | None, request_base: str | None) -> dict:
    check_state(state_param, session_id)
    tokens = gclient.exchange_code(code, redirect_uri(request_base))
    refresh = tokens.get("refresh_token")
    if not refresh:
        raise gclient.DriveError("Google no entregó un acceso permanente. Quita «PHR Consultas» de los accesos de tu cuenta de Google y vuelve a conectar.")
    drive = gclient.Drive(refresh, tokens.get("access_token"), tokens.get("expires_in"))
    me = drive.about()
    previous = get_state(db)
    same_account = previous.get("email") and previous.get("email") == me["email"]
    name = previous.get("folder_name") or DEFAULT_FOLDER

    # Misma cuenta: se reutiliza la carpeta (si sigue existiendo y no está en la papelera). Otra cuenta: carpeta nueva.
    root = previous.get("root_folder_id") if same_account else None
    if root:
        info = drive.get(root, "id,trashed")
        if not info or info.get("trashed"):
            root = None
    folders = previous.get("folders", {}) if root else {}
    if not root:
        root = drive.create_folder(name)

    value = {
        "email": me["email"], "name": me.get("name"), "token": encrypt_secret(refresh), "root_folder_id": root,
        "folder_name": name, "folders": folders, "connected_at": utcnow().isoformat(), "connected_by": str(actor_id),
        "last_backup": previous.get("last_backup") if same_account else None,
    }
    save_state(db, value)
    audit.record(db, action="update", entity_type="google_drive", admin_user_id=actor_id, ip_address=ip,
                 before={"email": previous.get("email")}, after={"email": me["email"], "connected": True})
    db.commit()
    return value


def disconnect(db: Session, *, actor_id: uuid.UUID, ip: str | None) -> None:
    """Quita el acceso. La carpeta y sus archivos siguen en Drive; si se vuelve a conectar la MISMA cuenta, todo se
    recupera. Mientras tanto, los documentos guardados en Drive no se pueden abrir desde la aplicación."""
    state = get_state(db)
    if state.get("token"):
        try:
            gclient.revoke(decrypt_secret(state["token"]))
        except CryptoError:
            pass
    state.pop("token", None)
    state["disconnected_at"] = utcnow().isoformat()
    save_state(db, state)
    audit.record(db, action="update", entity_type="google_drive", admin_user_id=actor_id, ip_address=ip,
                 before={"email": state.get("email")}, after={"connected": False})
    db.commit()


_BAD_NAME = re.compile(r"[\x00-\x1f]")


def rename_folder(db: Session, *, name: str, actor_id: uuid.UUID, ip: str | None) -> dict:
    name = " ".join((name or "").split())
    if not 1 <= len(name) <= 100 or _BAD_NAME.search(name):
        raise ValidationFailed("folder_name", "Escribe un nombre de carpeta de 1 a 100 caracteres.")
    drive, state = require_drive(db)
    drive.rename(state["root_folder_id"], name)
    before = state.get("folder_name")
    state["folder_name"] = name
    save_state(db, state)
    audit.record(db, action="update", entity_type="google_drive", admin_user_id=actor_id, ip_address=ip,
                 before={"folder_name": before}, after={"folder_name": name})
    db.commit()
    return state


# ------------------------------------------------------------------ carpetas
def ensure_folder(db: Session, drive: gclient.Drive, state: dict, path: list[tuple[str, str]]) -> str:
    """Crea (o reutiliza) la cadena de carpetas bajo la raíz. `path` = [(clave estable, nombre visible), …].
    La clave estable (p. ej. «clients/<id>») hace que renombrar un cliente no duplique su carpeta."""
    folders = state.setdefault("folders", {})
    parent = state["root_folder_id"]
    changed = False
    for key, name in path:
        folder = folders.get(key)
        if not folder:
            folder = drive.find_folder(name, parent) or drive.create_folder(name, parent)
            folders[key] = folder
            changed = True
        parent = folder
    if changed:
        save_state(db, {**state, "folders": dict(folders)})
        db.commit()
    return parent


def forget_folders(db: Session, state: dict, prefix: str = "") -> None:
    """Olvida carpetas en caché (p. ej. si alguien las borró a mano en Drive): se vuelven a crear al usarlas."""
    state["folders"] = {k: v for k, v in state.get("folders", {}).items() if prefix and not k.startswith(prefix)}
    save_state(db, state)
    db.commit()
