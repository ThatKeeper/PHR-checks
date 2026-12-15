"""Endurecimiento de PostgreSQL contra una base REAL (no SQLite). Se ejecuta solo con:
    PHR_PG_OWNER_URL=postgresql+psycopg://dueno:clave@host/base   (rol dueño, base ya migrada a head)
    PHR_PG_APP_URL=postgresql+psycopg://phr_app:clave@host/base    (rol de scripts/sql/rol_minimo.sql)
"""
import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

OWNER = os.environ.get("PHR_PG_OWNER_URL")
APP = os.environ.get("PHR_PG_APP_URL")
pytestmark = pytest.mark.skipif(not (OWNER and APP), reason="sin PostgreSQL de prueba")


def _engine(url):
    from app.core.database import _make_engine
    return _make_engine(url)


def test_transaction_limits_are_applied_inside_every_transaction():
    with _engine(APP).begin() as conn:
        assert conn.execute(text("SHOW statement_timeout")).scalar() == "30s"
        assert conn.execute(text("SHOW lock_timeout")).scalar() == "10s"


def test_app_role_cannot_change_the_schema_or_escalate():
    with _engine(APP).connect() as conn:
        for sql in ("DROP TABLE clients", "ALTER TABLE clients ADD COLUMN x int", "CREATE TABLE intruso (id int)",
                    "TRUNCATE audit_logs", "CREATE ROLE otro", "DELETE FROM alembic_version",
                    "CREATE FUNCTION f() RETURNS int AS 'select 1' LANGUAGE sql"):
            with pytest.raises((ProgrammingError, DBAPIError)):
                conn.execute(text(sql))
            conn.rollback()
        assert conn.execute(text("SELECT count(*) FROM clients")).scalar() >= 0     # pero sí trabaja con filas


def test_audit_log_rows_cannot_be_rewritten():
    eng = _engine(OWNER)
    row_id = uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO audit_logs (id, entity_type, action, created_at) VALUES (:i, 'x', 'create', now())"), {"i": row_id})
    for sql in ("UPDATE audit_logs SET action = 'delete' WHERE id = :i", "UPDATE audit_logs SET after_data = '{}' WHERE id = :i",
                "UPDATE audit_logs SET created_at = now() - interval '1 year' WHERE id = :i"):
        with pytest.raises(DBAPIError):
            with eng.begin() as conn:
                conn.execute(text(sql), {"i": row_id})
    with eng.begin() as conn:      # lo que hace la propia base al borrar un cliente/usuario sí se permite
        conn.execute(text("UPDATE audit_logs SET client_id = NULL, admin_user_id = NULL WHERE id = :i"), {"i": row_id})
        conn.execute(text("DELETE FROM audit_logs WHERE id = :i"), {"i": row_id})


def test_remote_databases_require_tls():
    from app.core.config import enforce_tls

    assert enforce_tls("postgresql+psycopg://u:p@ep-x.neon.tech/db").endswith("?sslmode=require")
    assert "sslmode=verify-full" in enforce_tls("postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=verify-full")
    assert enforce_tls("postgresql+psycopg://u:p@db:5432/phr") == "postgresql+psycopg://u:p@db:5432/phr"
    with pytest.raises(ValueError):
        enforce_tls("postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=disable")
