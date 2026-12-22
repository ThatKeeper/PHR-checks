# Revisión de seguridad — Fase 6

Alcance: autenticación, sesiones, aislamiento por cliente, cargas y descargas, API, cabeceras, contenedores y copias. Método: lectura del código de las Fases 1–5, pruebas estáticas automáticas y pruebas de API. **No es una auditoría externa ni una prueba de penetración.**

## Hallazgos y estado

| # | Hallazgo | Riesgo | Estado |
|---|---|---|---|
| S1 | No había tope global del tamaño de la petición: un escaneo de 20 páginas podía llegar a cientos de MB en memoria si se saltaba el proxy | Agotar memoria (admin autenticado) | **Corregido**: `MAX_REQUEST_SIZE` (413 antes de procesar) + `max_size` de Caddy |
| S2 | Solo el login tenía límite de intentos; exportaciones, descargas y cargas no | Abuso/DoS desde una sesión o IP | **Corregido**: límite por IP y minuto (`app/core/ratelimit.py`), más estricto en cargas y exportaciones, 429 con `Retry-After` |
| S3 | No existía el cambio de contraseña (PRD 4.1, AppFlow §18) | El único mecanismo era la línea de comandos | **Corregido**: `POST /auth/change-password` exige la contraseña actual, comparte el bloqueo del login, cierra las demás sesiones, queda auditado sin secretos |
| S4 | Las exportaciones CSV no neutralizaban valores que Excel interpreta como fórmula | Inyección de fórmulas | **Corregido** (`safe_cell`) |
| S5 | `--forwarded-allow-ips="*"` fijo | IP falsificable si la app se expusiera sin Caddy | **Mitigado**: configurable (`FORWARDED_ALLOW_IPS`); en compose la app solo es alcanzable desde Caddy, que descarta el `X-Forwarded-For` del cliente |
| S6 | En producción se aceptaban `ALLOWED_ORIGINS` con `http://` | Origen no cifrado de confianza | **Corregido**: la configuración falla al arrancar |
| S7 | PostgreSQL compartía red con Caddy | Movimiento lateral | **Corregido**: red `internal` (sin salida a Internet) solo para db/app/backup |
| S8 | Contenedores sin `no-new-privileges`, sin `cap_drop`, sin healthcheck, logs sin rotación | Endurecimiento | **Corregido** (app: `cap_drop: ALL`; healthcheck en app y Dockerfile; rotación 5×10 MB) |
| S9 | Faltaban `Cross-Origin-Opener/Resource-Policy` | Aislamiento de origen | **Corregido** |
| S10 | La app podía ver el directorio de copias | Copias expuestas si se compromete la app | **Evitado por diseño**: la app monta solo `last_backup.json` (sin secretos) en solo lectura |

## Verificado sin hallazgos (con prueba automática)

- **Toda ruta de la API exige sesión**, salvo `health` y `login` (inventario por AST en `tests/security/test_static_review.py` y prueba dinámica sobre todas las rutas).
- **Toda escritura exige CSRF** (token ausente o ajeno → 403) y rechaza orígenes ajenos.
- Las rutas de negocio exigen cliente activo validado en servidor; cliente inexistente, archivado o sin acceso responde igual (404).
- Sin `innerHTML`/`eval`/`document.write` en el JavaScript; sin scripts ni manejadores *inline* en plantillas; CSP sin `unsafe-inline` para scripts; sin secretos en `localStorage`.
- Borradores (v1.9): lo escrito a medias queda en el navegador (`localStorage` e IndexedDB), separado por persona y cliente, sin contraseñas ni adjuntos, hasta 30 días y también tras cerrar sesión. En un equipo compartido, usa perfiles de navegador distintos.
- Sin SQL construido con texto (todo parametrizado); intentos de inyección en búsquedas no tienen efecto.
- Cookie de sesión `HttpOnly`, `SameSite=Lax`, `Secure` en producción; token guardado como hash; cierre de sesión invalida la cookie.
- Documentos: nombre físico generado por el servidor, ruta validada contra `STORAGE_ROOT`, extensión + contenido real + tamaño verificados, descarga autenticada y filtrada por cliente (Fase 5, ampliada con pruebas).
- Texto de usuario en PDF se escapa (ReportLab interpreta marcado: `<img src=…>` no se ejecuta).

## Riesgos que permanecen (decisiones conscientes o fuera de alcance)

1. **Un solo factor de autenticación** (contraseña). Si el sitio es público, usa contraseña larga única; 2FA no está en el alcance aprobado.
2. **El límite de peticiones es por proceso** (un worker). Con varios workers/réplicas habría que moverlo a Redis o al proxy.
3. Una sesión robada junto con la contraseña actual puede cambiarla; los intentos fallidos sí bloquean (15 min), lo que también permitiría a un atacante con sesión bloquear el login legítimo temporalmente.
4. No hay consulta de la bitácora de auditoría en la interfaz ni `GET /api/v1/audit` (el TRD lo menciona): se registra, pero solo se consulta en la base.
5. Copias cifradas con AES-CBC sin autenticación (ver `docs/recuperacion.md`); no hay envío automático fuera del servidor.
6. No se ejecutó `pip-audit`/escáner de imágenes (requiere red). Hazlo antes de cada despliegue: `pip-audit -r requirements.txt` y `docker scout`/`trivy image`.
7. Caddy no incluye límite de peticiones por IP (necesitaría un módulo): el límite vive en la aplicación.

## Qué NO pude comprobar en este entorno

Mi entorno de trabajo no tenía red ni FastAPI/SQLAlchemy/PostgreSQL/Docker. Por eso: **las pruebas que arrancan la aplicación (carpetas `tests/integration`, `tests/security/test_api_security.py`, `tests/acceptance`) están escritas pero NO se han ejecutado**; el compose, el Caddyfile y el Dockerfile no se han levantado. Sí se ejecutaron y pasan las pruebas que no necesitan la aplicación (PDF, límites, preflight, copias/restauración con PostgreSQL simulado, revisión estática). Antes de dar por cerrada la fase, ejecuta la suite completa (README) y corrige lo que aparezca.
