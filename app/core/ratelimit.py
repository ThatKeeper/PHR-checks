"""Límite de peticiones por IP (ventana deslizante, en memoria).

Alcance y límites (documentados a propósito):
- El estado vive en el proceso. La aplicación se ejecuta con UN solo worker de Uvicorn (ver scripts/entrypoint.sh),
  así que el contador es global. Si algún día se usan varios workers o réplicas, cada uno llevaría su propia cuenta
  (el límite real sería N veces mayor) y habría que moverlo a Redis o al proxy.
- El inicio de sesión tiene además su propio bloqueo persistente por correo e IP (app/services/auth.py).
- La IP es la que informa Uvicorn con `--proxy-headers`. Caddy descarta el X-Forwarded-For que mande el cliente y
  pone el suyo, así que la IP no se puede falsificar desde Internet mientras solo Caddy llegue a la aplicación.
"""
from __future__ import annotations

import math
import re
import threading
import time
from collections import deque
from dataclasses import dataclass

WINDOW_SECONDS = 60.0

_UUID = r"[0-9a-fA-F-]{36}"
_EXPORT_PATHS = (
    re.compile(r"^/api/v1/financial-statements/pdf$"),
    re.compile(r"^/api/v1/taxes/(606|607|608)/download$"),
    re.compile(rf"^/api/v1/quotations/{_UUID}/pdf$"),
    re.compile(rf"^/api/v1/documents/{_UUID}/download$"),
)
_UPLOAD_PATHS = (re.compile(r"^/api/v1/documents/?$"), re.compile(r"^/api/v1/documents/scan/?$"),
                 re.compile(r"^/api/v1/dgii/import/?$"), re.compile(r"^/api/v1/taxpayers/import/?$"),
                 re.compile(r"^/api/v1/scanner/pdf-text/?$"))
# Generan archivos con POST (el cuerpo lleva los datos leídos por el OCR): comparten el cupo de las exportaciones.
_POST_EXPORT_PATHS = (re.compile(r"^/api/v1/scanner/export/?$"), re.compile(r"^/api/v1/scanner/extract/?$"))


@dataclass(frozen=True)
class Limits:
    api_per_min: int = 600
    upload_per_min: int = 30
    export_per_min: int = 60


def classify(method: str, path: str, limits: Limits) -> tuple[str, int] | None:
    """Devuelve (nombre del grupo, máximo por minuto) o None si la ruta no se limita (estáticos, páginas)."""
    if not path.startswith("/api/v1/"):
        return None
    if method == "POST" and any(p.match(path) for p in _UPLOAD_PATHS):
        return "upload", limits.upload_per_min
    if (method == "GET" and any(p.match(path) for p in _EXPORT_PATHS)) or (method == "POST" and any(p.match(path) for p in _POST_EXPORT_PATHS)):
        return "export", limits.export_per_min
    if path == "/api/v1/health":
        return None  # el healthcheck del contenedor no debe consumir cupo
    return "api", limits.api_per_min


class SlidingWindowLimiter:
    def __init__(self, clock=time.monotonic, max_keys: int = 20_000):
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float = WINDOW_SECONDS) -> tuple[bool, int]:
        """Registra una petición. Devuelve (permitida, segundos hasta poder reintentar)."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > self._max_keys:
                self._evict(now, window)
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= window:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, math.ceil(window - (now - q[0])))
            q.append(now)
            return True, 0

    def _evict(self, now: float, window: float) -> None:
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= window]:
            del self._hits[k]
        if len(self._hits) > self._max_keys:  # defensa: nunca crecer sin límite
            self._hits.clear()
