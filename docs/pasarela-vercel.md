# Pasarela Vercel: dirección pública con HTTPS, datos en la PC de la oficina (v1.6, opcional)

> **Todavía no está activa.** Hoy la app corre completa en Vercel con Neon (ver `vercel.md`). Esta guía es para cuando
> decidas llevar los datos a la PC. Al hacerlo, además de los pasos de abajo, añade en Vercel `ALLOW_CLOUD_DATABASE=false`.

## La idea en una línea
**La aplicación y la base de datos corren en la computadora de la oficina. Vercel solo pone la dirección pública con
HTTPS y reenvía cada petición, por un túnel cifrado, hasta esa computadora.** Vercel no tiene base de datos ni
guarda archivos de PHR Consultas.

```
Navegador (PC, celular, fuera de la oficina)
   │  HTTPS  https://phr-consultas.vercel.app
   ▼
Vercel · vercel-gateway/middleware.js      ← no guarda nada; añade la clave de la pasarela y la IP real
   │  HTTPS (túnel Tailscale Funnel)  https://<tu-pc>.<tailnet>.ts.net
   ▼
PC de la oficina · Caddy :8099 (solo 127.0.0.1) → app FastAPI → PostgreSQL + documentos en disco
```

| | Antes (v1.3–1.5 en Vercel) | Ahora (v1.6) |
|---|---|---|
| Dónde están los datos | Neon (base de datos en la nube) | **Solo en la PC de la oficina** |
| Qué corre en Vercel | Toda la aplicación | Una función de ~60 líneas que reenvía |
| Si la PC está apagada | La app seguía funcionando | Se muestra «La oficina no responde» |
| Copia diaria en Drive | Vercel Cron | La propia PC (`DRIVE_BACKUP_HOUR`, 2 a. m. por defecto) |
| Archivos por subida | 4 MB | 4 MB por Vercel; 30 MB dentro de la oficina |

## Seguridad del diseño
- **Clave de la pasarela** (`GATEWAY_SECRET` en la PC = `PHR_GATEWAY_SECRET` en Vercel, 48 caracteres): Vercel la
  añade a cada petición. Se compara en tiempo constante.
- **El túnel no se puede usar directamente**: la dirección `*.ts.net` está en `GATEWAY_ONLY_HOSTS`; quien la abra sin
  pasar por Vercel recibe 403.
- **Las cabeceras de la pasarela (IP real, dirección pública) solo se creen si traen la clave.** Vercel borra las que
  intente enviar un visitante. Así funcionan el límite de intentos de inicio de sesión por IP y la auditoría.
- **Cookie de sesión `Secure` y HSTS** automáticamente cuando se entra por la pasarela; dentro de la oficina por HTTP
  sigue funcionando como siempre.
- **Caddy publica la pasarela solo en `127.0.0.1:8099`**: nadie de la red llega a ese puerto; solo Tailscale, en la
  misma PC.
- **Con `ALLOW_CLOUD_DATABASE=false` la app completa se niega a arrancar en Vercel** con base de datos en la nube:
  si alguien despliega la raíz del repositorio por error, verá cómo arreglarlo en lugar de crear una base en Neon.
- Los datos sí **pasan** por Vercel en tránsito (cifrados con HTTPS en ambos tramos), pero no se guardan allí.

## Puesta en marcha

### 1. En la PC de la oficina: Tailscale
1. Descarga e instala Tailscale: <https://tailscale.com/download/windows>. Inicia sesión (con la cuenta de Google de
   la oficina, por ejemplo phrconsultas@gmail.com).
2. En la consola de Tailscale (<https://login.tailscale.com/admin>):
   - **DNS → HTTPS Certificates → Enable**.
   - **Access controls**: Funnel debe estar permitido para esta PC. La primera vez que actives Funnel, Tailscale
     abre una página para aprobarlo: acéptala.
3. En **Machines**, a la PC de la oficina ponle un nombre corto (p. ej. `phr-oficina`) y desactiva
   **Key expiry** (para que el túnel no caduque a los 180 días).

### 2. En la PC: activar la pasarela
Abre el panel (`PHR-Consultas.bat`) y elige **[P] Pasarela Vercel**. El asistente:
- Comprueba Tailscale y activa Funnel hacia `127.0.0.1:8099` (queda activo tras reiniciar).
- Genera `GATEWAY_SECRET` (si no existe) y escribe en `.env`: `GATEWAY_SECRET`, `GATEWAY_ONLY_HOSTS`,
  `APP_PUBLIC_URL` y añade tu dirección de Vercel a `ALLOWED_ORIGINS`.
- Reinicia la aplicación y te muestra los dos valores para Vercel (la clave queda en el portapapeles).

A mano (Linux o si prefieres): `tailscale funnel --bg 8099` y en `.env`:
```
GATEWAY_SECRET=<48 caracteres aleatorios>
GATEWAY_ONLY_HOSTS=phr-oficina.tu-tailnet.ts.net
APP_PUBLIC_URL=https://phr-consultas.vercel.app
ALLOWED_ORIGINS=http://localhost:8080,...,https://phr-consultas.vercel.app
```

### 3. En Vercel
En el proyecto (hoy se llama **phr**, dirección `phr-gamma.vercel.app`):
1. **Settings → Build and Deployment → Root Directory** = `vercel-gateway`. Framework Preset: **Other**.
2. **Settings → Environment Variables**:
   - Añade `PHR_ORIGIN` = `https://phr-oficina.tu-tailnet.ts.net` y `PHR_GATEWAY_SECRET` = la clave.
   - **Borra** todas las demás (`DATABASE_URL`, `POSTGRES_*`, `PG*`, `NEON_*`, `APP_SECRET_KEY`,
     `BOOTSTRAP_ADMIN_*`, `CRON_SECRET`, `GOOGLE_*`, `SMTP_*`…). Ya no se usan y algunas son secretas.
3. **Deployments → Redeploy**.
4. (Opcional) **Settings → Domains**: añade `phr-consultas.vercel.app` si está libre, o tu propio dominio.
   Si cambias la dirección, repite el paso 2 de la PC con la nueva.
5. **Después de traer los datos a la PC** (ver la guía `GUIA-v1.6.md`), en **Storage** elimina la base de datos Neon.

### 4. Comprobar
- `https://phr-consultas.vercel.app` → pantalla de inicio de PHR Consultas.
- `https://phr-oficina.tu-tailnet.ts.net` (directo) → `{"error": {"code": "gateway_only", …}}` (403). Correcto.
- Inicia sesión por Vercel; en Configuración → Sesiones la IP debe ser la tuya real, no la de Vercel.
- Apaga Docker un momento: Vercel debe mostrar «La oficina no responde».

## Solución de problemas
| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| «Falta configurar la pasarela» | Faltan `PHR_ORIGIN` / `PHR_GATEWAY_SECRET` o la clave tiene < 32 caracteres | Revisa las variables en Vercel y redespliega |
| «La oficina no responde» | PC apagada, sin Internet, Docker detenido o Funnel apagado | Enciende la PC; `PHR-Consultas.bat` → [1]; `tailscale funnel status` |
| 403 «Entra por la dirección oficial» al usar Vercel | La clave de Vercel no coincide con `GATEWAY_SECRET` | Copia de nuevo la clave (opción [P]) y redespliega |
| 403 «Origen no permitido» al guardar | La dirección de Vercel no está en `ALLOWED_ORIGINS` | Opción [P] con la dirección correcta |
| «Esta versión no guarda datos en Vercel» | Vercel está desplegando la raíz del repositorio | Root Directory = `vercel-gateway` |
| No sube un archivo grande desde fuera | Vercel limita ~4.5 MB por petición | Súbelo dentro de la oficina (30 MB) o divídelo |
| La clave se filtró | — | Borra `GATEWAY_SECRET` del `.env`, opción [P] (genera otra), actualiza Vercel |
