# Documentos y copias de seguridad en Google Drive

Con Google Drive conectado, PHR Consultas guarda en **tu** Google Drive:

- **Los documentos de los clientes** (subidos o escaneados), en carpetas legibles:
  `PHR Consultas/Clientes/<cliente (RNC)>/<año>/<categoría>/<nombre original del archivo>`.
- **Las copias de seguridad** de la base de datos, en `PHR Consultas/Copias de seguridad/`
  (una automática cada día y las que hagas a mano), cifradas si configuras `BACKUP_PASSPHRASE`.

Así la base de datos (Neon) solo guarda los datos contables, que ocupan muy poco, y los archivos usan el espacio de
Drive (15 GB gratis, o el de tu plan de Google One).

La aplicación usa el permiso `drive.file`: **solo ve los archivos y carpetas que ella misma crea**. No puede leer ni
tocar el resto de tu Drive.

## 1. Crear el acceso en Google Cloud (una sola vez, gratis)

1. Entra en <https://console.cloud.google.com/> con tu cuenta de Google y crea un proyecto (p. ej. «PHR Consultas»).
2. **APIs y servicios → Biblioteca**: busca **Google Drive API** y pulsa **Habilitar**.
3. **Google Auth Platform** (o «Pantalla de consentimiento de OAuth»):
   - Tipo de usuario: **Externo**. Nombre de la app: «PHR Consultas». Correo de asistencia: el tuyo.
   - **Acceso a los datos → Agregar o quitar permisos**: marca `.../auth/drive.file` («Ver, editar, crear y borrar solo
     los archivos de Google Drive que uses con esta app»). Guarda.
   - **Público**: pulsa **Publicar la aplicación** (estado «En producción»). Es importante: en modo «Prueba» Google
     caduca el acceso cada 7 días. Con el permiso `drive.file` no hace falta la verificación de Google.
4. **Clientes → Crear cliente**: tipo **Aplicación web**, nombre «PHR Consultas».
   En **URI de redireccionamiento autorizados** añade exactamente la dirección que muestra la aplicación en
   **Configuración → Google Drive** (en Vercel: `https://TU-PROYECTO.vercel.app/api/v1/drive/oauth/callback`).
5. Copia el **ID de cliente** y el **Secreto del cliente**.

## 2. Variables del servidor

En Vercel (**Settings → Environment Variables**, entorno *Production*) o en el `.env` del servidor local:

| Variable | Valor |
|---|---|
| `GOOGLE_CLIENT_ID` | El ID de cliente (termina en `.apps.googleusercontent.com`) |
| `GOOGLE_CLIENT_SECRET` | El secreto del cliente |
| `BACKUP_PASSPHRASE` | Recomendada: una frase larga para cifrar las copias. **Guárdala también fuera** (p. ej. en tu gestor de contraseñas): sin ella una copia cifrada no se puede restaurar |
| `BACKUP_KEEP` | Opcional: cuántas copias se conservan en Drive (14 por defecto) |
| `CRON_SECRET` | Solo en Vercel: clave aleatoria para la copia automática diaria (Vercel la envía sola a `vercel.json → crons`) |

Después, **Deployments → Redeploy** (las variables solo se aplican a los despliegues nuevos).

## 3. Conectar tu Drive

1. En la aplicación: **Configuración → Google Drive → Conectar con Google Drive**.
2. Elige la cuenta de Google donde quieres los archivos y acepta el permiso. Vuelves a Configuración con la cuenta conectada.
3. Si ya tenías documentos guardados, pulsa **Mover a Drive**: se suben a Drive y se borran de la base de datos
   (libera espacio en Neon). Se hace por tandas; la pantalla muestra el progreso.
4. Pulsa **Hacer copia ahora** para la primera copia de seguridad.

Desde ahí puedes **renombrar la carpeta**, **cambiar de cuenta** o **desconectar**. Cada documento del archivo
documental muestra un icono de nube si está en Drive, y tiene la opción **Abrir en Google Drive**.

### Cambiar de cuenta o desconectar

- La carpeta y sus archivos **siguen en la cuenta anterior**. Mientras esté desconectada, los documentos guardados
  allí no se pueden abrir desde la aplicación (descargar, ver). Si vuelves a conectar **la misma cuenta**, todo vuelve a
  funcionar.
- Si conectas **otra cuenta**, se crea una carpeta nueva en ella y los documentos nuevos van allí. Los anteriores
  siguen en la cuenta antigua: para tenerlos en la nueva, compártelos o muévelos tú en Drive *antes* de cambiar
  (la aplicación no puede abrirlos desde otra cuenta).
- No borres ni muevas a mano los archivos dentro de la carpeta de la aplicación: la aplicación los encuentra por su
  identificador. Renombrar carpetas sí es seguro.

## Copias de seguridad

- **Qué incluyen**: todas las tablas de datos (clientes, registros contables, documentos —la ficha, no el archivo—,
  usuarios, categorías, ajustes y auditoría). No incluyen las sesiones abiertas ni el contenido de los archivos (los
  archivos ya están en Drive).
- **Cuándo**: cada día a las 07:17 UTC con Vercel Cron (si hay `CRON_SECRET`), y cuando pulses *Hacer copia ahora*.
  Se conservan las `BACKUP_KEEP` más recientes.
- **Descargar**: cada copia tiene **Descargar** para guardarla también fuera de Google.
- **Restaurar**: **Restaurar** reemplaza TODOS los datos actuales por los de la copia (escribe `RESTAURAR` para
  confirmar). Se conserva la conexión con Drive y se cierran todas las sesiones. La copia debe ser de la misma versión
  de la base de datos que la aplicación (la pantalla avisa si no lo es).
- **Formato**: JSON comprimido con gzip (`.json.gz`); con `BACKUP_PASSPHRASE`, cifrado con AES-256-GCM y clave
  derivada con scrypt (`.json.gz.enc`).

## Límites

- En Vercel cada archivo sigue limitado a ~4 MB (límite de Vercel por petición). En el servidor local, 30 MB.
- Si tu Drive se llena, la aplicación lo avisa al subir; libera espacio o amplía el plan de Google One.

## Seguridad

- El acceso a tu Drive (token de actualización) se guarda **cifrado** en la base de datos con una clave derivada de
  `APP_SECRET_KEY`. Si cambias `APP_SECRET_KEY`, tendrás que volver a conectar Drive.
- Solo el **propietario** puede conectar, cambiar o desconectar Drive y hacer o restaurar copias.
- La vuelta desde Google lleva un `state` firmado y atado a tu sesión (protección contra CSRF).
