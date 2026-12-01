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
    max_upload_size: int = 31_457_280  # 30 MB por archivo
    max_scan_pages: int = 20  # páginas por escaneo
    allowed_origins: str = (
        "http://localhost:8080,http://127.0.0.1:8080,http://localhost:8000,http://127.0.0.1:8000"
    )

    session_cookie_name: str = "phr_session"
    session_idle_minutes: int = 180  # 3 horas de inactividad
    session_max_days: int = 30  # duración absoluta máxima
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    log_level: str = "INFO"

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
        if self.is_production and not self.session_cookie_secure:
            raise ValueError("En producción SESSION_COOKIE_SECURE debe ser true (requiere HTTPS).")
        if self.session_idle_minutes < 1 or self.session_max_days < 1:
            raise ValueError("Los tiempos de sesión deben ser mayores que cero.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
