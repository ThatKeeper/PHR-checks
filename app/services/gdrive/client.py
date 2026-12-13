"""Cliente mínimo de la API de Google Drive v3 (OAuth 2.0 con token de actualización).

Alcance `drive.file`: la aplicación solo ve y modifica los archivos y carpetas que ella misma crea; no puede leer el
resto del Drive de la persona. Por eso no necesita la verificación de Google para alcances restringidos."""
import json
import secrets
import threading
import time
from hashlib import sha256

import httpx

from app.core.config import get_settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_MIME = "application/vnd.google-apps.folder"

# Las pruebas sustituyen esto por un httpx.MockTransport que simula Google.
transport: httpx.BaseTransport | None = None

_tokens: dict[str, tuple[str, float]] = {}   # hash del refresh token → (access token, caduca)
_lock = threading.Lock()


class DriveError(RuntimeError):
    def __init__(self, message: str, status: int = 0, reason: str = ""):
        super().__init__(message)
        self.status, self.reason = status, reason


class DriveAuthError(DriveError):
    """El acceso fue revocado o caducó: hay que volver a conectar la cuenta."""


def _http() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(60.0, connect=15.0), transport=transport)


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    reason, message = "", resp.text[:300]
    try:
        body = resp.json()
        err = body.get("error")
        if isinstance(err, dict):
            message = err.get("message") or message
            reason = (err.get("errors") or [{}])[0].get("reason", "") or err.get("status", "")
        elif isinstance(err, str):
            reason, message = err, body.get("error_description") or err
    except ValueError:
        pass
    cls = DriveAuthError if resp.status_code == 401 or reason in ("invalid_grant", "unauthorized_client") else DriveError
    raise cls(message, resp.status_code, reason)


# ------------------------------------------------------------------ OAuth
def authorization_url(redirect_uri: str, state: str, login_hint: str | None = None) -> str:
    params = {
        "client_id": get_settings().google_client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true",
        "state": state,
    }
    if login_hint:
        params["login_hint"] = login_hint
    return str(httpx.URL(AUTH_URL, params=params))


def exchange_code(code: str, redirect_uri: str) -> dict:
    s = get_settings()
    with _http() as http:
        resp = http.post(TOKEN_URL, data={"code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
                                          "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    _raise_for(resp)
    return resp.json()


def revoke(refresh_token: str) -> None:
    try:
        with _http() as http:
            http.post(REVOKE_URL, data={"token": refresh_token})
    except httpx.HTTPError:
        pass   # revocar es una cortesía: el token se borra de la base de datos igualmente


def _q(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class Drive:
    def __init__(self, refresh_token: str, access_token: str | None = None, expires_in: int | None = None):
        self.refresh_token = refresh_token
        self._key = sha256(refresh_token.encode()).hexdigest()
        if access_token:
            _tokens[self._key] = (access_token, time.time() + (expires_in or 3600) - 60)

    # -------------------------------------------------------------- autenticación
    def _access_token(self, force: bool = False) -> str:
        with _lock:
            cached = _tokens.get(self._key)
            if cached and not force and cached[1] > time.time():
                return cached[0]
            s = get_settings()
            with _http() as http:
                resp = http.post(TOKEN_URL, data={"client_id": s.google_client_id, "client_secret": s.google_client_secret,
                                                  "refresh_token": self.refresh_token, "grant_type": "refresh_token"})
            _raise_for(resp)
            body = resp.json()
            _tokens[self._key] = (body["access_token"], time.time() + int(body.get("expires_in", 3600)) - 60)
            return body["access_token"]

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        for attempt in range(3):
            headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {self._access_token(force=attempt > 0 and last == 401)}"}
            with _http() as http:
                resp = http.request(method, url, headers=headers, **kw)
            last = resp.status_code
            if resp.status_code == 401 and attempt == 0:
                continue                                   # token caducado antes de tiempo: se renueva una vez
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(0.5 * (attempt + 1))            # límite de velocidad o fallo transitorio de Google
                continue
            break
        _raise_for(resp)
        return resp

    # -------------------------------------------------------------- consultas
    def about(self) -> dict:
        body = self._request("GET", f"{API}/about", params={"fields": "user(emailAddress,displayName),storageQuota(limit,usage)"}).json()
        quota = body.get("storageQuota", {})
        return {"email": body.get("user", {}).get("emailAddress"), "name": body.get("user", {}).get("displayName"),
                "limit": int(quota["limit"]) if quota.get("limit") else None, "usage": int(quota.get("usage") or 0)}

    def get(self, file_id: str, fields: str = "id,name,parents,trashed,size,mimeType,createdTime") -> dict | None:
        try:
            return self._request("GET", f"{API}/files/{file_id}", params={"fields": fields}).json()
        except DriveError as exc:
            if exc.status == 404:
                return None
            raise

    def list(self, q: str, fields: str = "files(id,name,size,createdTime,appProperties)", order_by: str | None = None) -> list[dict]:
        files, token = [], None
        while True:
            params = {"q": q, "fields": f"nextPageToken,{fields}", "pageSize": 1000, "spaces": "drive"}
            if order_by:
                params["orderBy"] = order_by
            if token:
                params["pageToken"] = token
            body = self._request("GET", f"{API}/files", params=params).json()
            files += body.get("files", [])
            token = body.get("nextPageToken")
            if not token:
                return files

    def find_folder(self, name: str, parent: str) -> str | None:
        found = self.list(f"name = '{_q(name)}' and '{_q(parent)}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                          fields="files(id)")
        return found[0]["id"] if found else None

    # -------------------------------------------------------------- escritura
    def create_folder(self, name: str, parent: str | None = None) -> str:
        meta = {"name": name, "mimeType": FOLDER_MIME, **({"parents": [parent]} if parent else {})}
        return self._request("POST", f"{API}/files", params={"fields": "id"}, json=meta).json()["id"]

    def rename(self, file_id: str, name: str) -> None:
        self._request("PATCH", f"{API}/files/{file_id}", params={"fields": "id"}, json={"name": name})

    def upload(self, name: str, parent: str, data: bytes, mime: str = "application/octet-stream",
               app_properties: dict | None = None) -> dict:
        boundary = f"phr{secrets.token_hex(12)}"
        meta = {"name": name, "parents": [parent], **({"appProperties": app_properties} if app_properties else {})}
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
                f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        return self._request("POST", UPLOAD, params={"uploadType": "multipart", "fields": "id,name,size"},
                             content=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"}).json()

    def download(self, file_id: str) -> bytes:
        return self._request("GET", f"{API}/files/{file_id}", params={"alt": "media"}).content

    def delete(self, file_id: str) -> None:
        try:
            self._request("DELETE", f"{API}/files/{file_id}")
        except DriveError as exc:
            if exc.status != 404:
                raise
