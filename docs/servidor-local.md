# Servidor local (sin dominio): HTTP o HTTPS en la red interna

Arquitectura: `Celular / PC → (HTTPS o HTTP) → Caddy → FastAPI → PostgreSQL`, todo en Docker dentro de **un PC servidor**. Se entra por la **IP del PC** (p. ej. `https://192.168.1.50`). No hay dominio, ni Let's Encrypt, ni exposición a Internet.

## Dos modos

| | **HTTPS (recomendado)** | **HTTP** |
|---|---|---|
| Cifrado en la red local | Sí | **No** |
| Cámara del escáner en el celular | Sí | **No** (el navegador la exige segura) |
| Certificados | La CA interna de Caddy; cada dispositivo la instala **una vez** | Ninguno |
| Cookie de sesión `Secure` | Sí | No |
| Overlay de Compose | `compose.lan-https.yaml` | `compose.lan-http.yaml` |

Ambos usan `APP_ENV=production` + `LAN_MODE=true`. `LAN_MODE` solo relaja dos exigencias que presuponen dominio público (cookie `Secure` y orígenes `https://`); mantiene documentación de la API apagada, límites, cabeceras y validación de claves.

## Instalación en Windows 10/11 (la ruta normal)

1. **Obtener `PHR-Consultas-Setup.exe`**: en el PC de desarrollo ejecuta `installer\construir-instalador.bat` (instala Inno Setup con winget si falta y compila). Resultado: `installer\Output\PHR-Consultas-Setup.exe`.
   *Alternativa sin compilar:* copia la carpeta del proyecto al PC servidor y ejecuta `INSTALAR.bat`.
2. En el PC servidor: doble clic en el `.exe` → elegir HTTPS/HTTP → Instalar. Una ventana azul muestra el avance y pide, una sola vez, **correo y contraseña del administrador**.
3. El instalador, en orden: comprueba requisitos → activa WSL2 → instala **Docker Desktop** (verifica su firma digital) → **reinicia si Windows lo exige y continúa solo al volver a iniciar sesión** → genera claves aleatorias (`.env` restringido a administradores) → abre el firewall **solo para la subred local** → construye y arranca → crea el administrador → instala el certificado en el PC → programa copia diaria 3:00 y vigilancia de IP → hace la primera copia **y la verifica**.
4. Requisitos: Windows 10 2004+ (64 bits) o 11, virtualización activada en BIOS, 8 GB RAM recomendados, 15 GB libres, **Internet durante la instalación** (después no). Para instalar sin Internet, copia `Docker Desktop Installer.exe` a `prereqs\` (las imágenes base aún requieren descarga).
5. Docker Desktop es gratuito para pequeñas empresas (<250 empleados y <10 M USD de ingresos); revisa su licencia para tu caso.

Se puede **volver a ejecutar** el instalador: conserva `.env`, base de datos, documentos y copias. Reinstalar es también la forma de **cambiar de modo** (HTTP↔HTTPS).

### Dejar el servidor funcionando solo

- Docker Desktop **solo corre con una sesión de Windows iniciada**. Para un servidor desatendido: activa inicio de sesión automático (`netplwiz`) y deja marcado *Start Docker Desktop when you sign in*. Los contenedores tienen `restart: unless-stopped`.
- En *Opciones de energía* desactiva suspensión.
- **Reserva la IP del PC en el router** (reserva DHCP). Si cambia, `PHR-Consultas-Revisar-IP` (al iniciar sesión) actualiza certificado y direcciones; manualmente: `windows\phr.ps1 ip`.

## Certificados (modo HTTPS)

- Caddy (`local_certs`) crea una **CA propia** y emite certificados de corta vida con la IP/nombres de `LAN_HOSTS` como SAN; los renueva solos.
- **Solo se confía en el certificado raíz.** El PC servidor lo recibe del instalador (almacén *Entidades de certificación raíz de confianza*). Firefox usa su propio almacén: *about:config* → `security.enterprise_roots.enabled = true`.
- **Celulares**: `http://IP/certificado` descarga el `.crt` y muestra instrucciones iPhone/Android y la **huella SHA-256**. Compárala con la de `windows\phr.ps1 certificado` (esa página viaja por HTTP: la comparación evita un certificado falso en la red).
- El servidor solo expone el `root.crt` público; la clave privada de la CA nunca sale del volumen `caddy_data`.
- **Si se borra el volumen `caddy_data`** (p. ej. `docker compose down -v`) se crea una CA nueva y **todos los dispositivos deben reinstalar el certificado**. No está incluido en las copias de seguridad.
- La IP va dentro del certificado: si cambia, hay que reemitirlo (lo hace `ip`). Los celulares **no** reinstalan nada.

## Instalación manual (Linux o Windows sin instalador)

```bash
cp .env.example .env     # y completa: APP_SECRET_KEY, POSTGRES_PASSWORD, BACKUP_PASSPHRASE
```
Añade a `.env` (HTTPS; en HTTP usa `SESSION_COOKIE_SECURE=false`, `compose.lan-http.yaml` y quita `HTTPS_PORT`/`LAN_HOSTS`):
```
APP_ENV=production
LAN_MODE=true
SESSION_COOKIE_SECURE=true
HTTP_PORT=80
HTTPS_PORT=443
LAN_HOSTS=https://192.168.1.50 https://localhost https://127.0.0.1
ALLOWED_ORIGINS=https://192.168.1.50,https://localhost,https://127.0.0.1
```
```bash
docker compose -f compose.yaml -f compose.lan-https.yaml up -d --build
printf '%s\n' 'tu-contraseña-larga' | docker compose -f compose.yaml -f compose.lan-https.yaml exec -T app python -m scripts.create_admin --email tu@correo.com --password-stdin
docker compose -f compose.yaml -f compose.lan-https.yaml cp caddy:/data/caddy/pki/authorities/local/root.crt ./root.crt   # CA a instalar en los dispositivos
```
Nota: `LAN_HOSTS` **no** lleva puerto (dentro del contenedor Caddy escucha siempre en 80/443); `HTTP_PORT`/`HTTPS_PORT` son los del anfitrión. Si usas puertos distintos (8080/8443), las URLs llevan el puerto, p. ej. `https://192.168.1.50:8443`.

## Operación

`windows\phr.ps1 <comando>` (o los accesos de *Inicio → PHR Consultas*): `abrir`, `iniciar`, `detener`, `reiniciar`, `estado`, `respaldo`, `verificar`, `ip`, `certificado`, `clave`, `logs`, `desinstalar`. Copias y restauración: `docs/recuperacion.md`; actualización: `docs/actualizacion.md` (usa los mismos `-f compose.yaml -f compose.lan-*.yaml`; en Windows basta reejecutar el instalador).

## Desinstalar

El desinstalador quita tareas, regla de firewall, certificado del PC y detiene los contenedores, **pero conserva los datos** (volúmenes Docker y `backups`). Para borrarlos de forma definitiva y **sin vuelta atrás**: `docker compose -f compose.yaml -f compose.lan-https.yaml down -v` y borrar `C:\PHR-Consultas`.

## Seguridad y límites (léelos)

- Firewall: regla de entrada para los puertos publicados **limitada a `LocalSubnet`**, en todos los perfiles de red. PostgreSQL nunca se publica. No abras estos puertos en el router hacia Internet.
- **HTTP = sin cifrado**: contraseñas y datos viajan legibles por la red local. Úsalo solo en una red de confianza.
- **IP del cliente**: con Docker Desktop, la app puede ver todas las conexiones como originadas en la misma dirección interna. El bloqueo por intentos y el límite de peticiones por IP actúan entonces de forma **global**, no por dispositivo (el bloqueo por correo sigue funcionando).
- `.env` contiene todas las claves: el instalador lo restringe a administradores; no lo copies a sitios inseguros. Perder `.env` o `BACKUP_PASSPHRASE` implica perder acceso a copias/datos.
- Las copias siguen viviendo en el mismo PC: cópialas fuera (USB/otro equipo/nube).
- **Validación:** esta adaptación se probó con revisión estática y pruebas unitarias; el instalador de Windows y la configuración de Caddy **no se ejecutaron en un PC real durante su desarrollo**. Haz la prueba de aceptación de abajo antes de usar datos reales.

## Prueba de aceptación (en el PC servidor, tras instalar)

1. `windows\phr.ps1 estado`: `app`, `db`, `caddy` en marcha; `app` *healthy*.
2. Abrir `https://localhost` en Edge: candado sin avisos; iniciar sesión.
3. Desde un celular en el wifi: `http://IP/certificado` → instalar → `https://IP` sin avisos → *Escáner → Usar cámara* funciona.
4. Configuración → *Estado del sistema*: base conectada, migraciones al día, **última copia «Al día»**.
5. Reiniciar el PC, iniciar sesión en Windows, esperar ~3 min: la app vuelve sola.
6. Cambiar de red/IP (o `phr.ps1 ip`) y confirmar que el acceso sigue funcionando.
