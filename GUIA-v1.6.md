# Guía para terminar de ajustar PHR Consultas v1.6

Esta guía lleva la oficina de la versión anterior (PHR Contable en Vercel con base de datos Neon) a **PHR Consultas
v1.6**: datos en la computadora de la oficina, Vercel solo como dirección pública, cuenta principal
**phrconsultas@gmail.com** y formatos 606, 607 y 608 completos. Sigue los pasos en orden; al final hay una lista de
verificación.

> Tiempo estimado: 1 a 2 horas la primera vez. Necesitas la PC de la oficina (Windows 10/11), acceso a la cuenta de
> Vercel, a la cuenta de Google phrconsultas@gmail.com y a la consola de Google Cloud.

---

## 0. Qué cambió en la v1.6

| Tema | Antes | Ahora |
|---|---|---|
| Nombre | PHR Contable | **PHR Consultas** (app, accesos directos, instalador, correos, carpeta de Drive) |
| Datos | Neon, en la nube de Vercel | **Solo en la PC de la oficina** (PostgreSQL + carpeta de documentos) |
| Vercel | Ejecutaba la app completa | **Pasarela**: reenvía a la PC por un túnel cifrado; no guarda nada |
| 606 | CSV «preliminar» de 7 columnas | **TXT oficial** (23 campos, instructivo DGII feb. 2026) + **Excel de control** |
| 607 / 608 | 607 preliminar / no existía | **TXT oficial + Excel** para ambos; pantalla de **comprobantes anulados** |
| Tu Excel `CTRL_REGISTROS_606` | Se llevaba aparte | **Se importa** (con su contraseña) y la hoja BD pasa al **directorio de contribuyentes** |
| Aprobar usuarios | Solo el propietario | El propietario **elige qué miembros pueden aprobar** |
| Diseño | «Libro mayor» verde | Identidad **azul PHR** con el logo oficial; login con la foto de la fachada |

### Lo que hacían las macros de tu Excel y dónde quedó cada una
| Macro o función del Excel | En PHR Consultas |
|---|---|
| Hoja **RELACIÓN 606** (26 columnas, totales arriba, listas desplegables) | Compras y gastos con todos los campos del 606; **Excel de control** con el mismo diseño; TXT oficial |
| `VLOOKUP(RNC, BASE_D)` para el nombre del contribuyente | Al escribir el RNC se completa el nombre; al escribir el nombre se sugiere el RNC |
| Hoja **BD** + formulario **NUEVO RNC** (`MiFormulario`, `guardar`, `INGRESO`) | **Impuestos DGII → Contribuyentes**: agregar, editar, buscar, importar (hoja BD o listado DGII) |
| Hoja **CONFIG** (tipos, formas de pago, retenciones) | Catálogos oficiales en la app (con el tipo 09 de retención ISR, que faltaba en el Excel) |
| `M = K + L` (total facturado), `R = N` (ITBIS por adelantar) | Calculados al validar: total = servicios + bienes; adelantar = ITBIS facturado − ITBIS al costo (regla del instructivo) |
| `BORRAR` / `Delete` (limpiar la relación del mes) | No hace falta: cada mes es un **período**; nada se borra |
| Navegación (`RELACION`, `BD`, `CONFIG`, `INICIO`) y ocultar cinta/barras | Menú **Impuestos DGII** con sus cuatro pantallas |
| Contraseña del libro | Las contraseñas de los usuarios, sesiones con caducidad y auditoría de cada cambio |

---

## 1. Antes de tocar nada: una copia de lo que hay en Vercel
> **Si `phr-gamma.vercel.app` muestra «Esta versión no guarda datos en Vercel»:** es normal. Al publicar la v1.6 en
> `main`, Vercel la desplegó y la app completa ya no arranca con la base en la nube. Tus datos siguen intactos en
> Neon. Para hacer esta última copia, en Vercel → **Deployments** abre el despliegue anterior (commit `191b47e`,
> «v1.5») → menú **⋯ → Instant Rollback**. Haz la copia y luego continúa con el paso 5, que reemplaza ese despliegue
> por la pasarela.

1. Entra a la versión actual (`https://phr-gamma.vercel.app`) con tu cuenta.
2. **Configuración → Google Drive → Hacer copia ahora.** Espera el aviso «Copia guardada en Drive».
3. Por si acaso, **Descargar** esa copia a tu PC (botón junto a la copia). Guárdala en un lugar seguro.

> Esa copia es la que llevará tus datos a la PC en el paso 4. Está cifrada con `BACKUP_PASSPHRASE`: **anota esa
> frase** (la ves en Vercel → Settings → Environment Variables) porque la PC necesitará la misma.

---

## 2. Instalar o actualizar PHR Consultas en la PC de la oficina
1. Copia esta versión a la carpeta del programa (si ya estaba instalado, cópiala **encima**: tu `.env`, copias y
   documentos no se tocan).
2. **Instalación nueva**: doble clic en `INSTALAR.bat` (o `PHR-Consultas.bat`). Sigue el asistente.
   **Actualización**: `PHR-Consultas.bat` → **[5] Actualizar**. Después ejecuta `INSTALAR.bat` como administrador una
   vez: cambia los accesos directos y las tareas programadas al nombre nuevo y borra los de «PHR Contable».
3. Abre el archivo `.env` de la carpeta del programa con el Bloc de notas y pon:
   ```
   BACKUP_PASSPHRASE=<la misma frase que tenía Vercel>
   GOOGLE_CLIENT_ID=<el de Vercel>
   GOOGLE_CLIENT_SECRET=<el de Vercel>
   ```
   Guarda y elige **[9] Reiniciar** en el panel.
4. Comprueba que abre en `http://localhost:8080` (o la dirección que muestra el panel).

---

## 3. Cuenta principal: phrconsultas@gmail.com
### 3.1 Crear la cuenta propietaria
En el panel (`PHR-Consultas.bat`) elige **[O] Cambiar la cuenta propietaria** y pulsa Enter para usar
phrconsultas@gmail.com. Te pedirá una contraseña (mínimo 12 caracteres). Resultado:
- **phrconsultas@gmail.com** queda como **única propietaria**.
- Tu correo personal pasa a **usuario normal**: conserva su acceso y trabaja con los mismos clientes.

> Si haces esto **antes** de restaurar la copia del paso 4, la restauración traerá los usuarios de Vercel. Por eso
> el orden recomendado es: paso 4 (restaurar) y **después** repetir la opción [O].

### 3.2 Correos: que las solicitudes lleguen a phrconsultas@gmail.com
1. Entra a la cuenta de Google phrconsultas@gmail.com → **Seguridad** → activa la **verificación en dos pasos**.
2. **Seguridad → Contraseñas de aplicaciones** → crea una llamada «PHR Consultas». Copia las 16 letras.
3. En el `.env` de la PC:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=phrconsultas@gmail.com
   SMTP_PASSWORD=<las 16 letras, sin espacios>
   REGISTRATION_APPROVER_EMAIL=phrconsultas@gmail.com
   ```
4. **[9] Reiniciar.** En **Configuración → Usuarios y registro** debe decir «Las solicitudes llegan a
   phrconsultas@gmail.com».

### 3.3 Quién más puede aprobar miembros
En **Configuración → Usuarios y registro** (como phrconsultas@gmail.com), cada usuario activo tiene la casilla
**«Puede aprobar»**. Quien la tenga verá en su Configuración las **solicitudes pendientes** y podrá aprobarlas o
rechazarlas. Desactivar cuentas, abrir o cerrar el registro y cambiar el correo siguen siendo solo del propietario.
Los correos de solicitudes nuevas llegan únicamente a phrconsultas@gmail.com.

---

## 4. Traer los datos de Vercel (Neon) a la PC
1. En la PC, entra con la cuenta propietaria que tengas en ese momento.
2. **Configuración → Google Drive → Conectar** con la cuenta de Drive donde están las copias.
   Si Google muestra un error de redirección, haz primero el paso 6.1.
3. En la lista de copias elige la del paso 1 → **Restaurar** → escribe `RESTAURAR`.
   (Las copias de la v1.5 se pueden restaurar en la v1.6: los campos nuevos quedan vacíos.)
4. Repite el paso 3.1 (panel → **[O]**) para dejar a phrconsultas@gmail.com como propietaria.
5. Revisa clientes, ventas, compras y documentos. Cuando estés conforme, en **Vercel → Storage** **elimina la base
   de datos Neon** (y en *Settings → Environment Variables* borra las variables que quedaron, ver el paso 5).

> Alternativa sin Drive (avanzada): `pg_dump` con la `DATABASE_URL` de Neon y `pg_restore` en el contenedor `db`.

---

## 5. Vercel como pasarela (acceso desde fuera y desde el celular)
Guía detallada: [`docs/pasarela-vercel.md`](docs/pasarela-vercel.md). Resumen:
1. **Tailscale** en la PC de la oficina: instalar, iniciar sesión (con phrconsultas@gmail.com), activar *HTTPS
   Certificates*, permitir *Funnel* y desactivar *Key expiry* para esa PC.
2. Panel → **[P] Pasarela Vercel**. Te da `PHR_ORIGIN` y `PHR_GATEWAY_SECRET`.
3. En Vercel, proyecto **phr**:
   - *Settings → Build and Deployment → Root Directory* = **`vercel-gateway`** (Framework: Other).
   - *Environment Variables*: deja **solo** `PHR_ORIGIN` y `PHR_GATEWAY_SECRET`. **Borra todas las demás**, en
     especial `BOOTSTRAP_ADMIN_PASSWORD`, `DATABASE_URL`, `POSTGRES_*`, `PG*`, `NEON_*`, `AWS_*`, `APP_SECRET_KEY`.
   - *Settings → Domains*: añade **`phr-consultas.vercel.app`** si está disponible (si no, conserva la actual y úsala
     en el paso 2).
   - *Settings → General → Project Name*: `phr-consultas` (opcional).
   - **Redeploy.**
4. Prueba desde el celular con datos móviles (no el wifi de la oficina): debe abrir el inicio de sesión.

> La PC debe estar **encendida y con Internet** para usar la app desde fuera. Configura Windows para que no se
> suspenda (el instalador ya lo hace) y, si puedes, conéctala a un UPS.

---

## 6. Google Drive (solo copias de seguridad y documentos, cifrados)
### 6.1 Direcciones autorizadas en Google Cloud
En <https://console.cloud.google.com> → tu proyecto → **APIs y servicios → Credenciales** → el cliente OAuth →
**URI de redireccionamiento autorizados**, deja:
```
https://phr-consultas.vercel.app/api/v1/drive/oauth/callback
http://localhost:8080/api/v1/drive/oauth/callback
```
(usa tu dirección real de Vercel y el puerto que muestre el panel). En **Pantalla de consentimiento**, cambia el
nombre de la aplicación a **PHR Consultas** y, si quieres, sube `app/static/images/logo.png` como logo.

### 6.2 Copia diaria
La hace la propia PC a las **2:00 a. m.** (`DRIVE_BACKUP_HOUR=2` en `.env`; `-1` la desactiva). Si la PC estaba
apagada a esa hora, la hace al encenderse. Además sigue la copia local diaria del instalador (carpeta `backups`).
Las copias van cifradas con `BACKUP_PASSPHRASE`: **guarda esa frase fuera de la PC** (sin ella no se pueden restaurar).

---

## 7. Formatos 606, 607 y 608
### 7.1 Día a día
- **Compras y gastos** (606): además de los montos, completa **Tipo de bienes y servicios**, **Forma de pago**,
  **Parte que es servicio** y, si retuviste, **ITBIS retenido / tipo y monto de ISR / fecha de pago**.
- **Ventas** (607): **Tipo de ingreso** y **Forma de cobro** (con «Mixto» indicas los montos por forma).
- **Comprobantes anulados** (608): Impuestos DGII → Comprobantes anulados.
- **Notas de crédito** (B04/E34): base negativa e indica el **NCF modificado**; en el TXT salen en positivo, como
  pide la DGII.

### 7.2 Cada mes
1. **Impuestos DGII → Formatos 606 · 607 · 608**, elige el **mes** en el período.
2. Cada tarjeta dice cuántos comprobantes están listos y **qué falta en los demás** (con enlace para corregirlos).
3. **TXT para la DGII** → archivo `DGII_F_606_<RNC>_<AAAAMM>.TXT`, listo para *Oficina Virtual → Enviar archivos*.
4. **Excel de control**: el mismo diseño de tu RELACIÓN 606, con totales, listas y la columna OBSERVACIONES.
5. Sin operaciones: preséntalo **en cero** en la Oficina Virtual (*Declaraciones en cero*). Fecha límite: **día 15**.

> **Importante, la primera vez:** pasa el TXT de cada formato por la **Herramienta de Pre-validación de Envío de
> Datos** de la DGII (dgii.gov.do → Herramientas → Formularios). Los campos y su orden salen de los instructivos
> oficiales (606 actualizado a febrero de 2026); el pre-validador confirma el detalle del archivo antes de enviarlo.
> Si señala algo, avísame con el mensaje exacto y lo ajusto.

### 7.3 Pasar tu Excel a la app
1. Elige el **cliente** y ve a **Formatos 606 · 607 · 608 → Importar Excel**.
2. Sube `CTRL_REGISTROS_606_2024.xlsm` y escribe su **contraseña de apertura** (solo se usa en memoria para abrirlo;
   no se guarda).
3. Revisa la **vista previa** (filas válidas, repetidas y con errores) y confirma. Los tipos 09 entran como
   **compras**; los demás, como **gastos**. La hoja **BD** entra al directorio de contribuyentes.
4. Reimportar el mismo archivo no duplica nada (los NCF ya registrados se omiten).

### 7.4 Directorio de contribuyentes
Impuestos DGII → **Contribuyentes**. Además de tu hoja BD puedes cargar el **listado oficial de RNC de la DGII**
(dgii.gov.do → Herramientas → Consultas → *Listado de RNC*, archivo `DGII_RNC.zip`). Hazlo **desde la oficina**
(es grande para pasar por Vercel). Un nombre que corriges a mano nunca se reemplaza.

---

## 8. Identidad y nombre
- Logo oficial vectorizado: `app/static/images/logo.svg` (azul), `logo-white.svg`, y para la web `logo.png` y
  `logo.webp` (fondo transparente). Íconos de la app y favicon con el monograma blanco sobre azul.
- El inicio de sesión muestra la fachada de la oficina en una mitad. El enlace discreto **«Intercambiar lados»**
  al pie del formulario cambia la foto de lado (ideal para mostrarlo a un cliente). El navegador lo recuerda.
- Los celulares que tenían la app instalada como «PHR Contable»: bórrala de la pantalla de inicio y vuelve a
  agregarla para ver el nombre y el ícono nuevos.

---

## 9. Seguridad: lista corta
- [ ] En Vercel quedan **solo** `PHR_ORIGIN` y `PHR_GATEWAY_SECRET`. La base **Neon está eliminada**.
- [ ] `BOOTSTRAP_ADMIN_PASSWORD` **ya no existe** en Vercel. Si alguna vez se compartió, cambia esa contraseña.
- [ ] `.env` de la PC: `GATEWAY_SECRET`, `BACKUP_PASSPHRASE`, `SMTP_PASSWORD` y `APP_SECRET_KEY` largos y **sin
      compartir**. El instalador limita el archivo a administradores.
- [ ] `BACKUP_PASSPHRASE` anotada **fuera** de la PC (papel en lugar seguro o gestor de contraseñas).
- [ ] Verificación en dos pasos en phrconsultas@gmail.com y en la cuenta de Tailscale.
- [ ] Al abrir directamente `https://<tu-pc>.ts.net` responde 403 (solo se entra por Vercel).
- [ ] Usuarios que ya no trabajan en la oficina: **Desactivar** (cierra sus sesiones al instante).
- [ ] Cifrado del disco de la PC con **BitLocker** (Windows Pro): protege los datos si roban el equipo.

---

## 10. Lista de verificación final
- [ ] La app se llama **PHR Consultas** en la PC, en el navegador y en el acceso directo del escritorio.
- [ ] Entras con **phrconsultas@gmail.com**; tu correo personal entra como usuario normal.
- [ ] Desde el celular, con datos móviles, abre `https://phr-consultas.vercel.app` (o tu dirección).
- [ ] Con la PC apagada, Vercel muestra «La oficina no responde» (y no hay datos en Vercel).
- [ ] Una solicitud de acceso de prueba llega por correo a phrconsultas@gmail.com.
- [ ] Hay una copia en Drive de hoy (Configuración → Google Drive).
- [ ] El Excel 606 importado coincide en cantidad y totales con tu hoja (fila 1 de la RELACIÓN 606).
- [ ] El primer TXT 606 pasó el pre-validador de la DGII sin errores.

## 11. Si algo falla
| Síntoma | Qué hacer |
|---|---|
| No abre en la PC | `PHR-Consultas.bat` → [2] Estado; [R] Ver registros |
| «La oficina no responde» desde fuera | PC encendida, Docker en marcha ([1]), `tailscale funnel status` |
| No llegan correos | Revisa la contraseña de aplicación y `SMTP_USER`; mira [R] Ver registros |
| «La copia es de otra versión» al restaurar | Actualiza la PC a la v1.6 (las copias v1.5 sí se aceptan) |
| Import del Excel: «contraseña no correcta» | Es la de **apertura** del libro (no la de proteger hojas) |
| El 606 marca «Retención sin clasificar» | Registros viejos con «monto retenido» sin separar: edítalos e indica ITBIS e ISR retenido |
| Cambiaste la dirección de Vercel | Panel → [P] de nuevo, y en Google Cloud actualiza el URI de redirección |
