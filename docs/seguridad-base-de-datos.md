# Seguridad de la base de datos (v1.6)

## Lo que hace la aplicación
| Medida | Dónde |
|---|---|
| **TLS obligatorio** hacia una base remota (Neon): sin `sslmode` se añade `require`; `disable/allow/prefer` se rechazan | `app/core/config.py` (`enforce_tls`) |
| **Límites por transacción**: `statement_timeout 30 s`, `lock_timeout 10 s`, `idle_in_transaction_session_timeout 60 s` (con `SET LOCAL`, compatible con el pooler de Neon) | `app/core/database.py` |
| **Registro de auditoría inalterable**: un disparador de PostgreSQL impide modificar filas de `audit_logs` | migración `0008` |
| **Rol con permisos mínimos** (opcional, recomendado): la app solo lee/escribe filas; las migraciones usan otro rol | `scripts/sql/rol_minimo.sql`, `MIGRATION_DATABASE_URL` |
| **Archivos fuera de la base**: en Vercel los documentos y escaneos solo se guardan en Google Drive; sin Drive se rechazan | `app/services/gdrive/storage.py` |
| Contraseñas con **Argon2id**; tokens de sesión, de aprobación y de Drive guardados como **hash** o **cifrados** | `app/core/security.py`, `app/services/gdrive/crypto.py` |
| Todas las consultas con **SQLAlchemy parametrizado** (una prueba estática prohíbe SQL con texto dinámico) | `tests/security/test_static_review.py` |
| **Aislamiento por cliente** en cada consulta (`client_id`) y claves foráneas compuestas | `app/repositories/scoped.py` |
| **Validación de entradas**: campos desconocidos rechazados, longitudes y rangos máximos, códigos DGII por catálogo | `app/schemas/*`, endpoints |
| **HTTPS forzado** en Vercel/producción (redirección 308 de páginas, 403 a la API por HTTP), HSTS con *preload* | `app/main.py` |
| Copias en Drive **cifradas con AES-256** si se define `BACKUP_PASSPHRASE` | `app/services/gdrive/backup.py` |

## Activar el rol con permisos mínimos en Neon
1. En Neon → **SQL Editor**, como el rol dueño (`neondb_owner`), ejecuta `scripts/sql/rol_minimo.sql` cambiando
   antes la contraseña de `phr_app` por una larga y aleatoria.
2. En Vercel → **Environment Variables**:
   - `MIGRATION_DATABASE_URL` = la `DATABASE_URL` actual (rol dueño).
   - `DATABASE_URL` = la misma URL cambiando usuario y clave por `phr_app` y la suya (conserva `-pooler` y `sslmode=require`).
3. **Redeploy**. Las migraciones siguen funcionando con el rol dueño; la app ya no puede borrar ni alterar tablas.

## Ajustes en Neon y Vercel (manuales)
- **Desactiva Neon Data API y Neon Auth** si no los usas (Neon → proyecto → *Data API* / *Auth*). Exponen la base
  por HTTP a quien obtenga un token; la aplicación no los necesita.
- **Borra de Vercel** las variables que la app no usa: `POSTGRES_URL_NO_SSL` (URL **sin cifrar**), `PGPASSWORD`,
  `POSTGRES_PASSWORD`, `POSTGRES_PRISMA_URL`, `NEON_AI_GATEWAY_*`, `NEON_AUTH_*`, `VITE_NEON_AUTH_URL`,
  `NEON_DATA_API_URL`, `AWS_*` (si no los creaste tú) y `BOOTSTRAP_ADMIN_PASSWORD`.
- Define `BACKUP_PASSPHRASE`, `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` (sin Drive no se pueden subir archivos).
- Neon → **Settings → Protected branches** para `main` y, si el plan lo permite, **IP Allow** y mayor ventana de
  restauración (*history retention*).
- Cambia la contraseña del rol dueño de Neon si alguna vez se compartió la URL.
