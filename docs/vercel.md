# PHR Consultas en Vercel (modo anterior, v1.3–1.5)

> **Desde la v1.6 este modo está desactivado:** los datos se quedan en la PC de la oficina y Vercel solo es una
> pasarela. Sigue [`pasarela-vercel.md`](pasarela-vercel.md) y la guía [`../GUIA-v1.6.md`](../GUIA-v1.6.md).
> Esta página se conserva como referencia; la app completa solo arranca en Vercel con `ALLOW_CLOUD_DATABASE=true`.

La aplicación está pensada para un **servidor local** (Docker, ver `README.md`). También puede funcionar en **Vercel**,
accesible desde Internet con HTTPS. Esta guía explica qué cambia y cómo se despliega.

## Qué cambia respecto al servidor local
| | Servidor local (Docker) | Vercel |
|---|---|---|
| Dónde están los datos | En tu PC (PostgreSQL + carpeta `storage`) | En la nube: base de datos PostgreSQL (Neon) |
| Documentos y escaneos | Archivos en disco | En tu **Google Drive** si lo conectas (recomendado, ver `docs/google-drive.md`); si no, dentro de la base de datos (tabla `document_files`). Nunca en enlaces públicos |
| Tamaño máximo por archivo | 30 MB | **4 MB** (Vercel acepta hasta 4.5 MB por petición) |
| Escáner | Hasta 20 páginas | Hasta 20 páginas, siempre que sumen menos de ~4.3 MB (la app avisa antes de subir) |
| Copias de seguridad | Diarias, cifradas, con `phr.ps1 respaldo` | Diarias en tu **Google Drive** (cifradas con `BACKUP_PASSPHRASE`), más las del proveedor de la base de datos |
| Migraciones | `scripts/entrypoint.sh` | Automáticas en la primera petición (con bloqueo: solo una instancia migra) |
| Administrador | `create_admin` en la terminal | Variables `BOOTSTRAP_ADMIN_EMAIL` y `BOOTSTRAP_ADMIN_PASSWORD` (solo si no existe ninguno) |
| Acceso | Solo tu red | Cualquier lugar con Internet (usa una contraseña larga) |

La app detecta Vercel sola (variable `VERCEL`): guarda los documentos en la base de datos, migra al arrancar, usa la IP
real del visitante (cabecera `X-Real-IP` de Vercel) y no mantiene un pool de conexiones propio.

## Archivos del despliegue
- Vercel detecta solo la aplicación FastAPI en `app/main.py` (variable `app`), le envía todas las rutas y sirve
  `/static` (el `StaticFiles` montado en la app) desde su CDN. `vercel.json` solo declara la tarea diaria (Vercel Cron)
  que hace la copia de seguridad en Google Drive.
- `.python-version`: Python 3.12. `requirements.txt`: dependencias.
- `.vercelignore`: deja fuera datos, claves, pruebas y herramientas de Windows; `app/templates` y `migrations/` sí se
  incluyen (la app los lee al ejecutarse).

## Cómo desplegar (desde el panel de Vercel, sin terminal)
1. **Add New → Project → Import** el repositorio `thatkeeper/phr-checks` (rama `main`). Framework: FastAPI (lo detecta solo).
2. Antes de **Deploy**, en *Environment Variables* añade las de la tabla siguiente (menos `DATABASE_URL`).
3. Tras el primer despliegue: **Storage → Create Database → Neon** y conéctala al proyecto (crea `DATABASE_URL`).
4. **Deployments → Redeploy**. Abre la dirección del proyecto e inicia sesión con el correo y la contraseña de
   `BOOTSTRAP_ADMIN_*`. Después borra `BOOTSTRAP_ADMIN_PASSWORD` de las variables.
5. Pon en `ALLOWED_ORIGINS` la dirección definitiva (`https://…vercel.app`) y vuelve a desplegar si cambió.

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
| `BOOTSTRAP_ADMIN_RESET` | Solo para recuperar el acceso: `true` (ver abajo). Bórrala después |

### Google Drive (documentos y copias de seguridad)
La base de datos gratuita es pequeña: conecta Google Drive para guardar allí los archivos y las copias. Variables
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `BACKUP_PASSPHRASE` y `CRON_SECRET`; pasos completos en **`docs/google-drive.md`**.

### No puedo entrar (recuperar el acceso del propietario)
`BOOTSTRAP_ADMIN_*` solo crea la cuenta la **primera vez** que la app arranca con la base vacía: si después cambias el
correo o la contraseña, se ignoran. Para recuperar el acceso:
1. Pon en `BOOTSTRAP_ADMIN_EMAIL` y `BOOTSTRAP_ADMIN_PASSWORD` el correo y la contraseña (12+ caracteres) que quieres usar.
2. Añade `BOOTSTRAP_ADMIN_RESET` = `true` y haz **Redeploy**.
3. Abre la app: esa cuenta queda como propietaria activa con esa contraseña (se crea si no existía; si era una solicitud
   pendiente, se aprueba). Entra y **borra** `BOOTSTRAP_ADMIN_RESET` y `BOOTSTRAP_ADMIN_PASSWORD`.

Si en la base solo hay solicitudes pendientes y ningún propietario activo, esto ocurre solo, sin `BOOTSTRAP_ADMIN_RESET`.

### Registro de usuarios y correo (Gmail)
Cualquier persona puede **solicitar acceso** desde la pantalla de inicio (enlace «Solicitar acceso»). La cuenta queda
pendiente y **no puede entrar** hasta que se apruebe. El aviso llega por correo al propietario (o al correo que él
configure en Configuración → Usuarios y registro), con un enlace para aprobar o rechazar. Lo mismo se puede hacer desde esa
pantalla. Las personas aprobadas trabajan con los mismos clientes; solo el propietario administra usuarios.

| Variable | Valor |
|---|---|
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `587` |
| `SMTP_USER` | Tu dirección de Gmail |
| `SMTP_PASSWORD` | La **contraseña de aplicación** de Gmail (16 letras), no tu contraseña normal |
| `APP_PUBLIC_URL` | Opcional: `https://TU-PROYECTO.vercel.app`. En Vercel se usa sola la dirección de producción |
| `REGISTRATION_APPROVER_EMAIL` | Opcional: correo que recibe las solicitudes (también se cambia desde la app) |

**Crear la contraseña de aplicación de Gmail:** en tu cuenta de Google → **Seguridad** → activa la **Verificación en dos
pasos** (es obligatoria) → busca **Contraseñas de aplicaciones** → nombre «PHR Consultas» → **Crear**. Copia las 16 letras
(sin espacios) en `SMTP_PASSWORD`. Si algún día la borras en Google, los correos dejan de salir pero la app sigue funcionando
y las solicitudes siguen apareciendo en Configuración.

## Pasar tus datos del servidor local a Vercel (opcional)
La base de datos se puede copiar con `pg_dump` desde el servidor local y `pg_restore` hacia Neon. Los documentos que
estén en la carpeta `storage` habría que cargarlos en la tabla `document_files`; pídelo si lo necesitas.
