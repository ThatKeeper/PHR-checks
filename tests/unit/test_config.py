import pytest
from pydantic import ValidationError

from app.core.config import Settings

BASE = dict(app_secret_key="a" * 40, database_url="postgresql+psycopg://u:p@h/db", _env_file=None)


def test_valid_settings_and_origins():
    s = Settings(**BASE, allowed_origins="http://a.com/, http://b.com")
    assert s.allowed_origins_list == ["http://a.com", "http://b.com"]
    assert s.session_idle_minutes == 180
    assert s.max_upload_size == 30 * 1024 * 1024


def test_rejects_short_or_example_secret():
    with pytest.raises(ValidationError):
        Settings(**{**BASE, "app_secret_key": "corta"})
    with pytest.raises(ValidationError):
        Settings(**{**BASE, "app_secret_key": "CAMBIAR_" + "x" * 40})


def test_production_requires_secure_cookie():
    with pytest.raises(ValidationError):
        Settings(**BASE, app_env="production", session_cookie_secure=False)
    Settings(**BASE, app_env="production", session_cookie_secure=True, allowed_origins="https://contabilidad.ejemplo.com")


def test_production_rejects_plain_http_origins():
    with pytest.raises(ValidationError):
        Settings(**BASE, app_env="production", session_cookie_secure=True, allowed_origins="http://contabilidad.ejemplo.com")
    with pytest.raises(ValidationError):  # el valor por defecto (localhost por http) tampoco vale en producción
        Settings(**BASE, app_env="production", session_cookie_secure=True)


def test_request_size_cannot_be_below_file_limit():
    with pytest.raises(ValidationError):
        Settings(**BASE, max_upload_size=10_000_000, max_request_size=5_000_000)


def test_lan_mode_allows_http_in_production_but_nothing_else():
    # Servidor local sin dominio: cookies sin Secure y orígenes http solo con LAN_MODE explícito.
    s = Settings(**BASE, app_env="production", lan_mode=True, session_cookie_secure=False,
                 allowed_origins="http://192.168.1.50")
    assert s.is_production and s.lan_mode
    with pytest.raises(ValidationError):  # LAN_MODE no relaja la clave secreta
        Settings(**{**BASE, "app_secret_key": "corta"}, app_env="production", lan_mode=True)
    with pytest.raises(ValidationError):  # ni el tamaño de petición
        Settings(**BASE, app_env="production", lan_mode=True, max_upload_size=10_000_000, max_request_size=5_000_000)


def test_lan_mode_is_off_by_default():
    assert Settings(**BASE).lan_mode is False


def test_remote_database_url_gets_tls_and_insecure_modes_are_rejected():
    import pytest

    from app.core.config import Settings, enforce_tls

    s = Settings(app_secret_key="k" * 40, database_url="postgres://u:p@ep-cool.us-east-1.aws.neon.tech/neondb")
    assert s.database_url == "postgresql+psycopg://u:p@ep-cool.us-east-1.aws.neon.tech/neondb?sslmode=require"
    with pytest.raises(ValueError):
        Settings(app_secret_key="k" * 40, database_url="postgresql://u:p@ep-x.neon.tech/db?sslmode=prefer")
    assert enforce_tls("sqlite:///x.db") == "sqlite:///x.db"
    assert enforce_tls("postgresql+psycopg://u:p@localhost/db") == "postgresql+psycopg://u:p@localhost/db"
