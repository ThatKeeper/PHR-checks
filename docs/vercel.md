# PHR Contable en Vercel

La aplicación está pensada para un **servidor local** (Docker, ver `README.md`). También puede funcionar en **Vercel**,
accesible desde Internet con HTTPS. Esta guía explica qué cambia y cómo se despliega.

## Qué cambia respecto al servidor local
| | Servidor local (Docker) | Vercel |
|---|---|---|
| Dónde están los datos | En tu PC (PostgreSQL + carpeta `storage`) | En la nube: base de datos PostgreSQL (Neon) |
| Documentos y escaneos | Archivos en disco | Dentro de la base de datos (tabla `document_files`), nunca en enlaces públicos |
| Tamaño máximo por archivo | 30 MB | **4 MB** (Vercel acepta hasta 4.5 MB por petición) |
| Escáner | Hasta 20 páginas | Hasta 20 páginas, siempre que sumen menos de ~4.3 MB (la app avisa antes de subir) |
| Copias de seguridad | Diarias, cifradas, con `phr.ps1 respaldo` | Las del proveedor de la base de datos (Neon: restauración a un punto en el tiempo) |
| Migraciones | `scripts/entrypoint.sh` | Automáticas en la primera petición (con bloqueo: solo una instancia migra) |
| Administrador | `create_admin` en la terminal | Variables `BOOTSTRAP_ADMIN_EMAIL` y `BOOTSTRAP_ADMIN_PASSWORD` (solo si no existe ninguno) |
| Acceso | Solo tu red | Cualquier lugar con Internet (usa una contraseña larga) |

La app detecta Vercel sola (variable `VERCEL`): guarda los documentos en la base de datos, migra al arrancar, usa la IP
real del visitante (cabecera `X-Real-IP` de Vercel) y no mantiene un pool de conexiones propio.

## Archivos del despliegue
- `api/index.py`: expone la aplicación FastAPI.
- `vercel.json`: envía todas las rutas a la aplicación e incluye `app/` y `migrations/`.
- `.python-version`: Python 3.12. `requirements.txt`: dependencias.
- `.vercelignore`: deja fuera datos, claves, pruebas y herramientas de Windows.

## Variables del proyecto en Vercel
| Variable | Valor |
|---|---|
| `DATABASE_URL` | La pone sola la integración de Neon (Storage → Create Database → Neon). Se aceptan URL `postgres://` |
| `APP_SECRET_KEY` | Clave aleatoria de 48+ caracteres |
| `APP_ENV` | `production` |
| `SESSION_COOKIE_SECURE` | `true` |
| `ALLOWED_ORIGINS` | `https://TU-PROYECTO.vercel.app` (y tu dominio, si añades uno) |
| `MAX_UPLOAD_SIZE` | `4194304` |
| `MAX_REQUEST_SIZE` | `4500000` |
| `BOOTSTRAP_ADMIN_EMAIL` | Tu correo de administrador |
| `BOOTSTRAP_ADMIN_PASSWORD` | Mínimo 12 caracteres. **Bórrala** después del primer inicio de sesión |

## Pasar tus datos del servidor local a Vercel (opcional)
La base de datos se puede copiar con `pg_dump` desde el servidor local y `pg_restore` hacia Neon. Los documentos que
estén en la carpeta `storage` habría que cargarlos en la tabla `document_files`; pídelo si lo necesitas.
