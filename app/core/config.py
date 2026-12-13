"""Configuración por variables de entorno (sin secretos en el código)."""
import os
from functools import lru_cache

from pydantic import field_validator, model_validator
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

    # ---------------------------------------------------------------- despliegue sin servidor (Vercel)
    # Dónde se guardan los archivos: "file" (disco, servidor local), "database" (PostgreSQL, para entornos sin disco
    # permanente) o "auto" (database si la app corre en Vercel; file en cualquier otro caso).
    storage_backend: str = "auto"
    # Aplicar migraciones y crear el administrador inicial en la primera petición (no hay terminal en Vercel).
    # None = automático (sí en Vercel, no en el servidor local, donde lo hace scripts/entrypoint.sh).
    auto_migrate: bool | None = None
    # Administrador inicial: solo se usa si todavía NO existe ninguno. Después conviene borrar estas variables.
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    # true = recuperar el acceso: la cuenta BOOTSTRAP_ADMIN_EMAIL pasa a ser propietaria activa con esa contraseña.
    bootstrap_admin_reset: bool = False

    # ---------------------------------------------------------------- registro con aprobación
    # Valores iniciales: el propietario puede cambiarlos después en Configuración (se guardan en la base de datos).
    registration_enabled: bool = True
    registration_approver_email: str = ""   # vacío = el correo del propietario
    registration_token_days: int = 7        # validez del enlace de aprobación
    # Dirección pública para los enlaces de los correos (p. ej. https://phr-contable.vercel.app). Vacía = la de la petición.
    app_public_url: str = ""

    # ---------------------------------------------------------------- Google Drive (documentos y copias de seguridad)
    # Credenciales OAuth de un proyecto de Google Cloud (ver docs/google-drive.md). La cuenta y la carpeta de destino se
    # eligen después desde Configuración → Google Drive; el token de acceso se guarda CIFRADO en la base de datos.
    google_client_id: str = ""
    google_client_secret: str = ""
    # Copias en Drive: frase que las cifra (AES-256). Vacía = sin cifrar (Drive ya es privado, pero se recomienda).
    backup_passphrase: str = ""
    backup_keep: int = 14            # copias que se conservan en Drive (las más antiguas se borran)
    # Vercel Cron envía «Authorization: Bearer CRON_SECRET» a la copia diaria (vercel.json)
    cron_secret: str = ""

    # ---------------------------------------------------------------- correo saliente (SMTP)
    # Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_USER=tu@gmail.com, SMTP_PASSWORD=<contraseña de aplicación>
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""          # vacío = SMTP_USER
    smtp_starttls: bool = True   # puerto 587; con el 465 se usa SSL directo

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def mail_configured(self) -> bool:
        return bool(self.smtp_host and (self.smtp_from or self.smtp_user))

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value):
        """Acepta las URL que entregan Vercel/Neon (postgres://…, postgresql://…) y usa el controlador psycopg 3."""
        value = (value or os.environ.get("POSTGRES_URL") or "").strip()
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @property
    def serverless(self) -> bool:
        """True en Vercel: sin disco permanente, un proceso por petición y detrás del proxy de Vercel."""
        return bool(os.environ.get("VERCEL"))

    @property
    def effective_storage_backend(self) -> str:
        if self.storage_backend in ("file", "database"):
            return self.storage_backend
        return "database" if self.serverless else "file"

    @property
    def should_auto_migrate(self) -> bool:
        return self.serverless if self.auto_migrate is None else self.auto_migrate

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
        if self.storage_backend not in ("auto", "file", "database"):
            raise ValueError('STORAGE_BACKEND debe ser "auto", "file" o "database".')
        if self.session_idle_minutes < 1 or self.session_max_days < 1:
            raise ValueError("Los tiempos de sesión deben ser mayores que cero.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
