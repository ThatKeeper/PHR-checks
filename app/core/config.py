"""Configuración por variables de entorno (sin secretos en el código)."""
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"  # development | test | production
    app_secret_key: str = ""
    database_url: str = ""
    storage_root: str = "./storage"
    session_cookie_secure: bool = False
    # Servidor LOCAL sin dominio (red doméstica/oficina). Solo relaja las exigencias de «producción» que presuponen un
    # dominio público con HTTPS de Let's Encrypt: permite cookies sin «Secure» (modo HTTP) y orígenes http://.
    # Mantiene todo lo demás de producción (documentación de la API desactivada, límites, cabeceras). Ver docs/servidor-local.md
    lan_mode: bool = False
    max_upload_size: int = 31_457_280  # 30 MB por archivo
    max_scan_pages: int = 20  # páginas por escaneo
    # Tope de la petición completa (archivo + multipart). Debe ser ≥ MAX_UPLOAD_SIZE y coincidir con
    # `request_body max_size` de Caddy (35MB). Defensa en profundidad si alguien salta el proxy.
    max_request_size: int = 36_700_160  # 35 MiB
    allowed_origins: str = (
        "http://localhost:8080,http://127.0.0.1:8080,http://localhost:8000,http://127.0.0.1:8000"
    )

    session_cookie_name: str = "phr_session"
    session_idle_minutes: int = 180  # 3 horas de inactividad
    session_max_days: int = 30  # duración absoluta máxima
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    log_level: str = "INFO"

    # Límite de peticiones por IP y minuto (ver app/core/ratelimit.py)
    rate_limit_enabled: bool = True
    rate_limit_api_per_min: int = 600
    rate_limit_upload_per_min: int = 30
    rate_limit_export_per_min: int = 60

    # Estado de copias de seguridad: directorio (solo lectura) donde el servicio `backup` deja last_backup.json
    status_dir: str = ""
    backup_stale_hours: int = 36

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        if len(self.app_secret_key) < MIN_SECRET_LENGTH or "CAMBIAR" in self.app_secret_key:
            raise ValueError(
                "APP_SECRET_KEY debe tener al menos 32 caracteres y no puede ser el valor de ejemplo. "
                'Genera una con: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        if not self.database_url:
            raise ValueError("DATABASE_URL es obligatoria.")
        if self.is_production and not self.lan_mode and not self.session_cookie_secure:
            raise ValueError("En producción SESSION_COOKIE_SECURE debe ser true (requiere HTTPS).")
        if self.max_request_size < self.max_upload_size:
            raise ValueError("MAX_REQUEST_SIZE no puede ser menor que MAX_UPLOAD_SIZE.")
        if self.is_production and not self.lan_mode and any(not o.startswith("https://") for o in self.allowed_origins_list):
            raise ValueError("En producción ALLOWED_ORIGINS solo puede contener orígenes https://.")
        if self.session_idle_minutes < 1 or self.session_max_days < 1:
            raise ValueError("Los tiempos de sesión deben ser mayores que cero.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
