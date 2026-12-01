"""La cadena de migraciones debe producir EXACTAMENTE el esquema de los modelos y ser reversible."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401
from app.core.database import Base

ROOT = Path(__file__).resolve().parents[2]


def _config(connection) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


def test_migrations_match_models_and_are_reversible(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/migration.db")

    with engine.begin() as conn:
        command.upgrade(_config(conn), "head")

    inspector = inspect(engine)
    tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    for name, table in Base.metadata.tables.items():
        assert {c["name"] for c in inspector.get_columns(name)} == {c.name for c in table.columns}, name
        assert {i["name"] for i in inspector.get_indexes(name)} == {i.name for i in table.indexes}, name

    with engine.connect() as conn:
        slugs = {row[0] for row in conn.execute(text("SELECT slug FROM document_categories"))}
    assert slugs == {
        "facturas", "comprobantes", "contratos", "documentos-legales",
        "estados-bancarios", "reportes", "cotizaciones", "otros",
    }

    with engine.begin() as conn:
        command.downgrade(_config(conn), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
