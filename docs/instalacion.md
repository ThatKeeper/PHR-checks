# Instalación en producción (HTTPS)

Arquitectura: `Navegador → HTTPS → Caddy → FastAPI/Uvicorn → PostgreSQL`. PostgreSQL vive en una red interna sin salida a Internet y no publica puertos. Solo Caddy publica los puertos 80 y 443.

## Requisitos

- Un servidor Linux con **Docker Engine y Docker Compose v2**, 2 GB de RAM y espacio para documentos y copias (idealmente las copias en **otro disco**).
- Un **dominio** (p. ej. `contabilidad.tudominio.com`) con un registro DNS tipo A/AAAA hacia la IP pública del servidor.
- Puertos **80 y 443** abiertos hacia Internet (Let's Encrypt los necesita para emitir y renovar el certificado).
- Un lugar **fuera del servidor** para guardar la frase de cifrado de las copias (gestor de contraseñas).

## Pasos

```bash
git clone <repositorio> phr-contable && cd phr-contable
cp .env.example .env && chmod 600 .env
```

Edita `.env` y define (ver comentarios en el archivo):

| Variable | Valor en producción |
|---|---|
| `APP_ENV` | `production` |
| `APP_SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `POSTGRES_PASSWORD` | 16+ letras y números (sin símbolos: van dentro de una URL) |
| `SESSION_COOKIE_SECURE` | `true` |
| `APP_DOMAIN` | `contabilidad.tudominio.com` |
| `ACME_EMAIL` | tu correo (avisos de caducidad del certificado) |
| `ALLOWED_ORIGINS` | `https://contabilidad.tudominio.com` (exactamente) |
| `CADDYFILE` | `./deploy/Caddyfile.prod` |
| `BACKUP_PASSPHRASE` | 20+ caracteres aleatorios. **Guárdala fuera del servidor.** |

Valida la configuración antes de arrancar (no necesita Docker ni dependencias):

```bash
python3 scripts/preflight.py        # debe terminar con "Listo para desplegar."
```

Arranca, crea el administrador y comprueba:

```bash
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
docker compose exec app python -m scripts.create_admin --email tu@correo.com
docker compose ps                    # app y db en "healthy"
curl -I https://contabilidad.tudominio.com/api/v1/health
```

> En producción **no** uses `docker compose up` a secas: cargaría `compose.override.yaml` (puerto 8080 sin HTTPS, solo para desarrollo). Conviene definir un alias: `alias phr='docker compose -f compose.yaml -f compose.prod.yaml'`.

## Primera copia de seguridad (obligatoria antes de usar datos reales)

```bash
docker compose -f compose.yaml -f compose.prod.yaml --profile tools run --rm backup
docker compose -f compose.yaml -f compose.prod.yaml --profile tools run --rm verify
```

La segunda orden **restaura la copia en una base temporal** y comprueba que cada documento existe y coincide con su SHA-256. Si no termina en `VERIFICACIÓN CORRECTA`, no hay copia utilizable. Después entra en *Configuración → Estado del sistema*: la última copia debe aparecer «Al día».

## Programar las copias diarias

Con systemd (recomendado), ajusta la ruta en los dos archivos de `deploy/systemd/` y:

```bash
sudo cp deploy/systemd/phr-backup.* /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now phr-backup.timer
systemctl list-timers phr-backup.timer
```

Con cron: `0 3 * * * cd /opt/phr-contable && docker compose -f compose.yaml -f compose.prod.yaml --profile tools run --rm -T backup >> /var/log/phr-backup.log 2>&1`

**Una copia que vive solo en el servidor no protege contra la pérdida del servidor.** Copia `./backups` (ya cifrada) a otro equipo o a almacenamiento remoto (`rsync`, `rclone`, disco externo). Este proyecto no automatiza ese envío.

## Comprobaciones posteriores

- Abre el sitio desde el móvil por HTTPS e inicia sesión; prueba el escáner con la cámara (solo funciona con HTTPS).
- Reinicia el servidor (`sudo reboot`) y confirma que todo vuelve solo (`restart: unless-stopped`).
- Revisa los logs: `docker compose logs --tail=100 app caddy` (rotan solos: 5 × 10 MB por servicio).

## Si el servidor está detrás de otro proxy o CDN (Cloudflare, balanceador)

Caddy dejará de ver la IP real del cliente. Configura `trusted_proxies` en `deploy/Caddyfile.prod` con las IP de ese proxy; de lo contrario el bloqueo de login y los límites de peticiones verán siempre la IP del proxy.
