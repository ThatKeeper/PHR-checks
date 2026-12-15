-- PHR Consultas — rol de base de datos con permisos mínimos para la aplicación.
--
-- La app solo necesita leer y escribir filas. Con este rol en DATABASE_URL, aunque alguien lograra ejecutar SQL a
-- través de la aplicación, NO podría borrar tablas, cambiar el esquema, crear funciones ni leer otras bases.
-- Las migraciones se aplican con el rol dueño, indicado en MIGRATION_DATABASE_URL.
--
-- Uso (como el rol dueño, p. ej. en el editor SQL de Neon), cambiando la contraseña:
--   1) Ejecuta este archivo.
--   2) En Vercel: DATABASE_URL = postgresql://phr_app:<clave>@<host>/<base>?sslmode=require
--                 MIGRATION_DATABASE_URL = la URL actual (rol dueño), solo para migrar.
--   3) Tras cada migración nueva vuelve a ejecutar la sección «Permisos» (las tablas nuevas necesitan sus permisos),
--      o deja que lo haga el ALTER DEFAULT PRIVILEGES de abajo.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'phr_app') THEN
    CREATE ROLE phr_app LOGIN PASSWORD 'CAMBIA-ESTA-CLAVE-por-una-larga-y-aleatoria'
      NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END $$;

ALTER ROLE phr_app SET statement_timeout = '30s';
ALTER ROLE phr_app SET lock_timeout = '10s';
ALTER ROLE phr_app SET idle_in_transaction_session_timeout = '60s';

-- Nadie más que el dueño crea objetos en el esquema público
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
DO $$ BEGIN EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()); END $$;

-- Permisos
DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %I TO phr_app', current_database()); END $$;
GRANT USAGE ON SCHEMA public TO phr_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO phr_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO phr_app;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM phr_app;
-- La tabla de versiones de Alembic solo la toca quien migra
REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM phr_app;

-- Tablas que creen migraciones futuras (hechas por el rol dueño): mismos permisos automáticamente
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO phr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO phr_app;
