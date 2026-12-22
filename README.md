# PHR Consultas — v1.6

## Inicio rápido (lo más simple)

| Sistema | Qué hacer | Después |
|---|---|---|
| **Windows 10/11** | Doble clic en **`PHR-Consultas.bat`** (la primera vez instala todo: WSL, Docker, claves, certificado, copias diarias) | Acceso **"PHR Consultas"** en el escritorio: abre la app arrancando lo que haga falta. `PHR-Consultas.bat` abre el **panel** con todas las opciones |
| **Windows (instalador .exe)** | `installer\construir-instalador.bat` genera `PHR-Consultas-Setup.exe` (Siguiente → Instalar) | Igual que arriba, más accesos en el menú Inicio |
| **Linux / macOS** | `./phr.sh` (requiere Docker). Para HTTPS: `PHR_MODO=https ./phr.sh instalar` | `./phr.sh` de nuevo arranca y abre el navegador |

**Actualizar a una versión nueva o aplicar un parche:** copia los archivos encima (tus `.env`, copias y documentos no se tocan) y elige
**[5] Actualizar** en el panel (`PHR-Consultas.bat`), o `./phr.sh actualizar`. Reconstruye, aplica migraciones y limpia imágenes viejas.

Guía de uso: [`README-USUARIO.md`](README-USUARIO.md) · Instrucciones detalladas: [`INSTRUCCIONES.md`](INSTRUCCIONES.md) · Servidor local HTTP/HTTPS sin dominio: [`docs/servidor-local.md`](docs/servidor-local.md).

### Novedades de la v1.6 — guía completa en [`GUIA-v1.6.md`](GUIA-v1.6.md)
- **PHR Consultas:** nuevo nombre, identidad azul con el logo oficial (SVG, PNG y WebP en `app/static/images/`) e
  inicio de sesión con la foto de la fachada.
- **Formatos DGII completos:** 606, 607 y 608 con todos los campos oficiales, **TXT para la Oficina Virtual** y
  **Excel de control** con el diseño de la RELACIÓN 606; validación con el motivo de cada comprobante incompleto.
- **Importar el control en Excel** (`.xlsm`, también con contraseña) y su hoja BD; **directorio de contribuyentes**
  que completa el nombre al escribir el RNC (y acepta el listado de RNC de la DGII).
- **Opcional, tus datos en tu PC:** Vercel puede pasar a ser solo una **pasarela** que reenvía por un túnel cifrado a
  la computadora de la oficina. Por ahora la app sigue completa en Vercel. Ver [`docs/pasarela-vercel.md`](docs/pasarela-vercel.md).
- **Roles:** propietario, administrador, usuario y solo lectura, en Configuración → Usuarios y roles (con búsqueda y
  filtros). Solo lectura ve y descarga todo pero el servidor le rechaza cualquier cambio.
- **Aprobaciones delegables:** el propietario elige qué miembros pueden aprobar solicitudes de acceso; cuenta
  principal phrconsultas@gmail.com (panel → [O]).
- Copia diaria en Google Drive hecha por la propia PC; las copias de la v1.5 se pueden restaurar en la v1.6.

### Novedades de la v1.10: ambiente en las fechas especiales
- Decoración automática según la fecha del equipo: Navidad (20–30 dic, nevada que se acumula en el inicio de sesión y se aparta con
  el ratón o el dedo), Año Nuevo (31 dic–1 ene), Reyes (5–6 ene), Duarte (26 ene), Amor y Amistad (14 feb), Independencia (26–27 feb),
  Madres y Padres (último domingo de mayo y de julio), Restauración (16 ago) y Constitución (6 nov).
- Dentro de la app cae unos segundos al entrar y se va al empezar a trabajar; la guirnalda se recoge al bajar por la página. Se quita con
  el botón del inicio de sesión o en el menú de tu usuario → Ambiente, y no vuelve hasta la siguiente fecha.
- Para verla otro día: `/login?ambiente=navidad` (o `ano-nuevo`, `reyes`, `duarte`, `amor`, `independencia`, `madres`, `padres`,
  `restauracion`, `constitucion`). Las fechas están en `app/static/js/core/season.js`. Con «reducir movimiento» solo queda la guirnalda.

### Novedades de la v1.9: roles y permisos, escáner conectado al inventario y borradores
- **Roles y permisos** (Configuración → Roles y permisos, solo el desarrollador): predeterminados (co-propietario, usuario normal,
  solo lectura) y personalizados. Cada rol define sus permisos y qué clientes no ve, solo ve o modifica; en la lista de usuarios,
  «Clientes» fija excepciones para una persona. Manda la excepción de la persona, después la del rol y por último su regla general.
  Se comprueba en el servidor en cada petición. El antiguo «propietario» se llama ahora **desarrollador** y «administrador», **co-propietario**.
- **Escáner → inventario:** un solo botón registra la compra, venta o gasto, mueve el inventario y archiva la foto. Lo que falta
  en el inventario se crea; si no alcanza la existencia de una venta, se pregunta y se cubre con un ajuste. Un NCF ya registrado no se duplica.
- **Borradores:** formularios, escaneos (con sus fotos) y gasto rápido se guardan solos en el navegador, por persona y cliente, hasta
  30 días. Nunca contraseñas ni archivos adjuntos. No se comparten entre equipos.
- **Perfil:** cada persona cambia su foto y su nombre visible en Configuración → Tu perfil.
- Migración `0011` (solo añade tablas y una columna; se aplica sola al desplegar).

### Novedades de la v1.8: los escaneos aparecen con su foto y sus datos
- El **Archivo documental** muestra la foto de cada escaneo con su emisor, NCF y total. «Ver» enseña la foto junto a los
  datos leídos y los artículos; «Datos» abre el documento con lo escaneado (también en Word, Excel, CSV, JSON o texto).
- Los datos se guardan tal como quedaron corregidos en el escáner. El documento de datos se genera al pedirlo.
- Los escaneos anteriores a la v1.8 siguen en el archivo, sin miniatura ni datos: hay que volver a escanearlos para tenerlos.
- Migración `0010` (solo añade la tabla `document_scans`; se aplica sola al desplegar).

### Novedades de la v1.7: inventario conectado, cuentas y escáner nuevo
- Compras y ventas con artículos que mueven el inventario (kardex, costo promedio, mermas) y costo de ventas en los estados.
- Autocompletado de RNC/cédula mientras se escribe; el listado de la DGII se importa por partes (cabe en Vercel).
- Gastos en texto libre, catálogo de cuentas de manufactura de alimentos, producción por lotes y cuentas por cobrar y pagar.
- Escáner: filas reconstruidas por posición, corrección de sombras, varias lecturas contrastadas, QR de los e-CF y artículos.
- Migración `0009` (solo añade tablas y columnas; se aplica sola al desplegar).

### Novedades de la v1.3
- **Registro con aprobación:** «Solicitar acceso» en la pantalla de inicio; el propietario aprueba o rechaza desde el
  correo (Gmail u otro SMTP) o en Configuración → Usuarios y registro. Las cuentas aprobadas trabajan con los mismos clientes.
- **Lista para Vercel:** documentos dentro de PostgreSQL, migraciones y administrador inicial automáticos. Ver [`docs/vercel.md`](docs/vercel.md)
  (desde la v1.6 Vercel es solo una pasarela: ver [`docs/pasarela-vercel.md`](docs/pasarela-vercel.md)).

### Novedades de la v1.2: rediseño "Libro mayor"
- **Identidad nueva** inspirada en la papelería contable: papel verde de libro mayor, tinta azul y tinta roja para los negativos.
  Tipografías incluidas: Source Serif 4 para títulos y cifras, IBM Plex Sans para la interfaz. Detalle en [`DESIGN.md`](DESIGN.md).
- **Cifras más legibles:** indicadores del dashboard en una sola hoja con reglas; importes negativos en rojo (con su signo);
  estados financieros con la doble regla bajo los totales.
- **Inicio de sesión** con una hoja rayada real; **nuevo logotipo** (la P sobre la doble regla del total).
- **Celular:** barra inferior con Inicio, Escanear, Ventas, Archivo y Más.
- **Teclado:** `?` muestra los atajos, `g` + letra va a una sección, `n` crea un registro, `Ctrl Enter` guarda.
- **Formularios:** cada importe se repite formateado en RD$ mientras escribes.
- **Sin conexión:** franja de aviso con botón de reintento y aviso al volver la conexión.
- **Preferencias:** tema (sistema, claro, oscuro) y tablas cómodas o compactas, en el menú del usuario.
- Accesibilidad: todos los textos cumplen contraste AA en ambos temas; el movimiento se limita a un momento
  en el dashboard y a respuestas a tus acciones.

### Novedades de la v1.1
- **Interfaz renovada:** nuevo diseño, fuente Inter incluida, **tema claro y oscuro** (automático según el sistema; se cambia en el menú del usuario o con el botón ☀/☾ del menú lateral).
- **Inicio de sesión rediseñado** con saludo, aviso de Bloq Mayús y animaciones; **pantalla de carga** animada.
- **Animaciones** en transiciones de sección, tarjetas, gráficos (barras que crecen, líneas que se dibujan), contadores de los indicadores, toasts y diálogos. Se desactivan solas si el sistema pide "reducir movimiento".
- **Dashboard** con bienvenida, fecha y accesos rápidos.
- **Paleta de comandos:** `Ctrl + K` (o `/`) para ir a cualquier sección o acción escribiendo unas letras.
- **Instalable como app** en el celular ("Agregar a pantalla de inicio") y en el PC (icono en la barra de direcciones).
- **Técnico:** imagen Docker en dos etapas con caché de pip (las actualizaciones reconstruyen en segundos), bytecode precompilado, sin logs duplicados,
  JS/CSS revalidados con ETag (tras actualizar nunca queda código viejo en el navegador), fuentes e iconos en caché, y corrección del registro de auditoría
  al crear categorías documentales.

---

Aplicación web de gestión contable para un administrador con varios clientes contables.
Esta fase incluye: FastAPI + PostgreSQL + Alembic, login por correo, sesiones por dispositivo,
protección CSRF, límite de intentos, layout (sidebar / drawer / encabezado), Docker Compose y Caddy.

**Fase 2** añade el esquema completo (clientes, transacciones, inventario, activos, pasivos, patrimonio,
documentos, flujo de caja, cotizaciones, ajustes), el aislamiento por cliente, el archivado y la auditoría.


## Decisiones confirmadas
| Tema | Decisión |
|---|---|
| Login | Correo + contraseña (mín. 12 caracteres, Argon2id) |
| Inactividad | 3 horas cierran la sesión (`SESSION_IDLE_MINUTES=180`); duración absoluta máx. 30 días |
| Intentos | 5 fallos bloquean 15 min (por correo y por IP) |
| Proxy | Caddy; local por HTTP en http://localhost:8080 |
| Para fases siguientes | Código de inventario único por cliente · depreciación línea recta · varios regímenes en ISR · 30 MB por archivo · 606/607/608 en TXT oficial y Excel de control (v1.6) |

## Arranque con Docker (manual, para desarrollo)
`./phr.sh` hace todo esto solo. A mano:
```bash
cp .env.example .env
# Edita .env: APP_SECRET_KEY y POSTGRES_PASSWORD (letras y números)
python -c "import secrets; print(secrets.token_urlsafe(48))"   # para APP_SECRET_KEY

docker compose up --build -d
docker compose exec app python -m scripts.create_admin --email tu@correo.com
```
Abre http://localhost:8080 e inicia sesión. Las migraciones se aplican solas al arrancar.

Restablecer contraseña (cierra todas las sesiones):
`docker compose exec app python -m scripts.create_admin --email tu@correo.com --reset-password`

## Sin Docker
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env     # apunta DATABASE_URL a tu PostgreSQL
alembic upgrade head
python -m scripts.create_admin --email tu@correo.com
uvicorn app.main:app --reload --port 8000
```
Revertir la migración: `alembic downgrade base`.

## Pruebas
```bash
pytest                                   # SQLite temporal
TEST_DATABASE_URL=postgresql+psycopg://usuario:clave@localhost:5432/phr_test pytest   # PostgreSQL
```
Desde Docker: `INSTALL_DEV=true docker compose build app && docker compose run --rm --entrypoint pytest app`.

## Notas
- **Fuentes e iconos:** Source Serif 4 e IBM Plex Sans (variables, subconjunto latino) van incluidas en `app/static/fonts/`
  (licencias OFL junto a cada archivo); no necesitan Internet. Los iconos son geometría Lucide embebida en `app/static/js/core/icons.js`.
- **Diseño:** sistema "Libro mayor" descrito en `DESIGN.md`; tokens en `app/static/css/tokens.css` (claro en `:root`, oscuro en
  `[data-theme="dark"]`). Tema y densidad se aplican antes de pintar con `static/js/theme-init.js` (script externo: la CSP no admite scripts en línea).
- **Producción:** `APP_ENV=production`, `SESSION_COOKIE_SECURE=true`, dominio en `deploy/Caddyfile` (HTTPS automático).
  La cámara del escáner (Fase 5) requiere HTTPS.
- La app no se publica directamente: solo Caddy expone el puerto 8080; PostgreSQL no se expone.

## Fase 2 — cómo funciona el aislamiento por cliente
Se aplica en **tres capas**, y las tres se prueban (`tests/integration/test_isolation.py`):

1. **Base de datos.** Toda tabla de negocio lleva `client_id NOT NULL`. Las relaciones entre registros usan
   **claves foráneas compuestas** `(client_id, id)`: PostgreSQL rechaza vincular, por ejemplo, un documento del
   cliente B con una transacción del cliente A (`document_transactions`, `cash_movements`, `quotation_items`).
2. **Repositorio** (`app/repositories/scoped.py`). Toda consulta filtra por `client_id`; un registro ajeno es
   indistinguible de uno inexistente (404); `client_id` no se puede inyectar ni modificar desde los datos.
3. **API** (`require_client` en `app/api/deps.py`). Valida en el servidor que el cliente existe, no está archivado
   y que el administrador puede acceder (`app/core/permissions.py`, único punto a cambiar al añadir empleados).

Los módulos de la Fase 3 deben usar `RecordService` (`app/services/records.py`): cada creación, edición, archivado
o eliminación y su registro de auditoría se confirman en **una sola transacción**.

**Reglas de datos decididas** (ver `app/models/`):
- Importes `NUMERIC(14,2)`; las transacciones admiten importes negativos (notas de crédito).
- El NCF **no** es único en la base: la detección de duplicados será una validación de servicio (Fase 3).
- Código de inventario único por cliente entre artículos activos; archivar libera el código.
- Archivado lógico (`archived_at`) en todos los registros financieros; el borrado definitivo existe pero está restringido.
- Depreciación: solo `straight_line`, y la acumulada se **deriva**, no se guarda.
- Documento ↔ transacción: tabla puente `document_transactions` (permite varios documentos por transacción).
- Cotizaciones: estructura **provisional** (campos de BACKEND_SCHEMA §3.12), pendiente de confirmar.
- Categorías documentales iniciales sembradas por la migración `0002`.

No se incluye importador de datos antiguos: no hay código ni datos originales que importar (ver notas de la Fase 0).

## Fase 3 — módulos contables
Clientes, ventas, compras, gastos, inventario, activos fijos, pasivos, patrimonio, flujo de caja, estados
financieros, impuestos DGII y cotizaciones: listado con búsqueda y filtros, alta, edición, archivado/borrado con
confirmación, validación en el servidor, auditoría y estados de carga/vacío/error. El cliente activo y el período
se eligen en la interfaz; **cada petición lleva `client_id` y el servidor lo valida**.

**Decisiones confirmadas:** un solo cliente *activo* por RNC (archivar libera el RNC) · régimen tributario como
texto libre · borrado definitivo permitido (con confirmación; para clientes con datos, confirmación reforzada
y eliminación en cascada).

**Reglas de cálculo (todas en el servidor, `app/services/`)** — son supuestos documentados, revísalos:
- ITBIS = base × tasa / 100, redondeo a centavos (mitad hacia arriba). Tasa por defecto **18 %, configurable**;
  cada registro puede usar otra tasa, ser exento o llevar el monto a mano. **Total = base + exento + ITBIS**;
  el monto retenido se guarda aparte y no resta del total. Los campos derivados no se aceptan desde el navegador.
- NCF duplicado = **advertencia, no bloqueo**: mismo cliente, tipo y NCF (en compras/gastos, además mismo RNC del proveedor).
- RNC/cédula: 9 u 11 dígitos (se aceptan guiones). No se verifica el dígito de control.
- Depreciación: línea recta, **meses completos** transcurridos hasta la fecha de corte (el último día del mes cuenta
  como mes completo). No es la depreciación fiscal por categorías de la DGII.
- Estado de resultados: ventas − compras − gastos − depreciación (sin base ITBIS). Las compras se tratan como costo;
  no hay costo de ventas por inventario. Balance: **no se fuerza a cuadrar**; el descuadre se muestra.
  El efectivo sale solo de movimientos de caja registrados.
- **ISR estimado:** sin tasa por defecto; se calcula solo si defines la tasa en Configuración.
- **606/607:** exportación **preliminar** (CSV) con los campos que la app captura; no es el formato oficial. Las filas sin
  NCF (o sin RNC del proveedor en el 606) se omiten y se informan. Se listan los campos oficiales que faltan.
- Cotizaciones: estructura provisional; el impuesto se indica a mano; subtotal y total los calcula el servidor.

**Pendiente (fases posteriores):** exportar estados financieros a PDF y las exportaciones de cotizaciones (Fase 6),
documentos y escáner (Fase 5), dashboard con gráficos (Fase 4).

Migraciones: `0003` (RNC único entre activos y orden de líneas de cotización). Si ya existieran RNC repetidos
entre clientes activos, la migración falla a propósito para que los resuelvas.

## Fase 4 — dashboard
`GET /api/v1/dashboard?client_id&date_from&date_to` (`app/services/dashboard/`) devuelve todo lo que pinta la pantalla,
calculado para **un solo cliente** y reutilizando los servicios contables (no hay fórmulas duplicadas ni en la
interfaz ni aquí): la serie mensual de utilidad suma exactamente el KPI de utilidad (hay una prueba).

**Contenido:** 8 KPI con variación frente al período anterior comparable (meses/años calendario completos → el mes
o año anterior; otros rangos → los mismos días justo antes) · ventas/compras/gastos por mes · utilidad y margen ·
flujo de caja (solo movimientos registrados) · distribución de gastos · ITBIS facturado y adelantado · comparación
anual (ventas, compras o gastos) · tabla actual vs. anterior · alertas · documentos y actividad recientes.
Más de 36 meses de rango → se agrupa por año. «Todo el historial» parte del primer registro.

**Decisiones y límites (revísalos):**
- **Gráficos propios en SVG, no ECharts.** El TRD pide ECharts local, pero no pude descargarlo (sin red) y
  no iba a dejar una dependencia rota. Los gráficos (`app/static/js/components/charts.js`) no usan librerías, cumplen
  la CSP, son responsive, tienen leyenda con nombres, tooltip y una **tabla de datos como alternativa textual**.
  Si prefieres ECharts: copia `echarts.min.js` a `app/static/vendor/` y sustituye las tres funciones de ese módulo
  (la página solo llama a `barChart`, `lineChart` y `donutChart`).
- **Gastos por proveedor, no por categoría:** los gastos no tienen categoría en el modelo y no se inventan; se agrupan
  por proveedor/beneficiario (6 principales + «Otros»).
- **Utilidad** = ventas − compras − gastos − depreciación; el **inventario** es el valor actual y no se compara con el pasado.
- **«Documentos pendientes»:** cuenta documentos sin clasificar y sin asociar; hasta la Fase 5 siempre será 0.
- La **selección y reorganización de widgets** queda para una fase posterior (el brief lo difiere).
- El selector de período está en cada pantalla (no en el encabezado) para no saturarlo en móvil.

## Fase 5 — documentos y escáner
**Archivo documental** (`/documentos/archivo`): subir (uno o varios, con arrastrar y soltar y barra de progreso), buscar,
filtrar (categoría, tipo, clasificación, sin vincular, fechas), **vista previa**, **descarga**, editar datos, vincular a
transacciones y eliminar con confirmación. **Escáner** (`/documentos/escaner`): cámara, «tomar foto» del dispositivo o
importar imágenes/PDF; girar, recortar, reordenar y quitar páginas; hasta **20 páginas**; el PDF se genera en el servidor
y se guarda en el cliente elegido (con confirmación explícita del cliente).

**Seguridad de archivos** (`app/services/documents/`):
- Lista blanca: PDF, JPG, PNG, WEBP, DOCX y XLSX. Máximo **30 MB** por archivo (`MAX_UPLOAD_SIZE`).
- Se comprueba el **contenido real** (firma del archivo; imágenes con Pillow; docx/xlsx como zip con su estructura), nunca el
  MIME ni la extensión del navegador. Imágenes de más de 80 Mpx, zips sospechosos y PDF con contraseña se rechazan.
- El nombre físico lo genera el servidor (`clients/{cliente}/{año}/{categoría}/{uuid}.{ext}`), fuera de `static/`; el nombre
  original es solo metadato (se limpian rutas y caracteres de control). La ruta física **nunca** se devuelve por la API.
- Descarga y vista previa pasan siempre por rutas autenticadas que verifican el cliente; otro cliente recibe 404.
  Las descargas se auditan. Los office nunca se sirven «inline».
- Escritura atómica; si falla la base de datos se borra el archivo huérfano; al borrar un documento el archivo se elimina
  **después** de confirmar la base de datos. Al eliminar un cliente (con confirmación reforzada) se borran también sus archivos.

**Vista previa:** los PDF se renderizan **en el servidor** a imagen por página (PyMuPDF), así se ven igual en móvil
(Safari solo muestra la primera página de un PDF incrustado) y sin depender del visor del navegador. Word/Excel solo se descargan.

**Clasificación:** manual + **reglas configurables** (nombre y/o extensión; Configuración → Reglas). Las reglas solo
**sugieren** («Por revisar»); nada queda «Clasificado» hasta que lo confirmas. No hay OCR ni IA.
Categorías editables en Configuración (el identificador no cambia al renombrar).

**Decisiones y límites (revísalos):**
- **Rotar y recortar ocurre en el navegador** (lo que ves es lo que se guarda); el servidor vuelve a normalizar (orientación
  EXIF, fondo blanco, tamaño máximo A4 a 200 ppp, JPEG 85 %). No hay detección automática de bordes: el recorte es manual.
- Un PDF importado al escáner aporta sus páginas al límite de 20 (se expande en el servidor).
- **No se guardan los originales** del escaneo (solo el PDF final). El árbol `originals/` del esquema no se usa.
- **Al salir de la pantalla del escáner se descartan las páginas** (hay aviso solo al cerrar/recargar la pestaña).
- Documentos ↔ transacciones por tabla puente (varios por transacción). El formulario de ventas/compras/gastos aún no tiene
  «adjuntar»: se vincula desde el documento o al escanear.
- La cámara exige **HTTPS** (o localhost); sin ella, «Tomar foto» e importar siguen funcionando. Probado con cámara simulada.
- Dependencias nuevas: `python-multipart`, `Pillow`, `PyMuPDF` (y `pypdf` solo para pruebas).

## Fase 6 — exportaciones, seguridad y puesta en producción

- **PDF**: `GET /api/v1/financial-statements/pdf` (botón «Exportar PDF» en Estados financieros) y `GET /api/v1/quotations/{id}/pdf` (acción de fila en Cotizaciones). Solo presentan lo que ya calculó el servicio de dominio.
- **606/607**: siguen **preliminares** (falta la especificación oficial: `docs/dgii.md`). Ahora con totales de lo incluido/omitido y protección contra fórmulas en Excel.
- **Seguridad**: cambio de contraseña, límite de peticiones por IP, tope de tamaño de petición, cabeceras COOP/CORP, redes Docker separadas. Informe completo y riesgos residuales: `docs/seguridad.md`.
- **Copias y restauración**: `backup`, `verify` y `restore` (cifradas, con SHA-256, retención y estado en Configuración): `docs/recuperacion.md`.
- **Producción con HTTPS**: `compose.prod.yaml` + `deploy/Caddyfile.prod` + `scripts/preflight.py`: `docs/instalacion.md`. Actualización y reversión: `docs/actualizacion.md`.
- **Aceptación**: `docs/aceptacion.md`.

```bash
pip install -r requirements-dev.txt
pytest                                   # toda la suite
pytest tests/security tests/acceptance   # seguridad y aceptación
python3 scripts/preflight.py .env        # revisión del .env de producción
```

> Desarrollo: `docker compose up` (carga `compose.override.yaml`, puerto 8080 por HTTP). Producción: `docker compose -f compose.yaml -f compose.prod.yaml up -d --build`.
