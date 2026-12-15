"""Motor SQLAlchemy y sesión por petición."""
from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):  # solo pruebas unitarias
        kwargs["connect_args"] = {"check_same_thread": False}
    elif get_settings().serverless:
        # En Vercel cada instancia vive poco: sin pool propio (el de Neon/PgBouncer ya agrupa las conexiones).
        kwargs = {"poolclass": NullPool}
    engine = create_engine(url, **kwargs)
    if url.startswith("postgresql"):
        @event.listens_for(engine, "begin")
        def _transaction_limits(conn):
            # Límites por transacción (SET LOCAL funciona también tras PgBouncer/Neon en modo transacción): una consulta
            # o un bloqueo colgados no retienen conexiones ni filas; una sesión abandonada a mitad no bloquea tablas.
            conn.exec_driver_sql(
                "SET LOCAL statement_timeout = '30s'; SET LOCAL lock_timeout = '10s'; "
                "SET LOCAL idle_in_transaction_session_timeout = '60s'")
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):  # SQLite no las aplica por defecto
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
