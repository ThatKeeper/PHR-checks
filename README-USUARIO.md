# PHR Consultas — Guía de uso

Esta guía es para quien **usa** la aplicación día a día. Si necesitas instalarla o administrar el servidor, mira `docs/servidor-local.md`.

---

> **Novedades de la versión 1.2:** diseño nuevo con cifras más legibles (los importes negativos se ven en rojo, con su signo);
> en el celular, una **barra inferior** con Inicio, Escanear, Ventas y Archivo; pulsa **?** para ver los atajos de teclado
> (por ejemplo, **g** y luego **v** abre Ventas, **n** crea un registro nuevo, **Ctrl + Enter** guarda un formulario);
> en el menú de tu usuario puedes elegir el tema y si las tablas se ven cómodas o compactas.
>
> **Novedades de la versión 1.1:** tema claro u oscuro (menú de tu usuario, arriba a la derecha), búsqueda rápida con **Ctrl + K**
> (escribe "ventas", "flujo", "escáner"… y pulsa Enter), accesos rápidos en el Dashboard y la opción de instalarla como app en el celular
> (Safari: **Compartir → Agregar a pantalla de inicio**; Chrome: **⋮ → Instalar aplicación**).

## 1. Cómo entrar

PHR Consultas funciona en un **PC servidor** (el equipo donde se instaló) y se usa desde el navegador, ya sea en ese mismo PC o desde un celular, tablet u otro computador **conectado a la misma red wifi**.

| Desde dónde | Qué escribir en el navegador |
|---|---|
| El PC servidor | Doble clic en el acceso **PHR Consultas** del escritorio |
| Celular u otro equipo | La dirección que mostró el instalador, por ejemplo `https://192.168.1.50` |

Si no recuerdas la dirección: en el PC servidor, **Inicio → PHR Consultas → Estado del servidor**.

> **Importante:** el PC servidor debe estar **encendido y con la sesión de Windows iniciada**. Si está apagado, nadie puede entrar.

### Primera vez en un celular (solo una vez por dispositivo)

> Guía completa con todos los pasos para **iPhone y Android** y sus soluciones: **`GUIA-CELULAR.md`**.

Para que el celular reconozca el servidor como seguro (y para poder usar la cámara del escáner):

1. En el celular, conectado al **mismo wifi**, abre en el navegador: `http://` + la IP del servidor + `/certificado`
   (por ejemplo `http://192.168.1.50/certificado`).
2. Toca **Descargar certificado** y sigue los pasos de esa página (iPhone y Android).
3. En el iPhone no olvides el paso final: **Ajustes → General → Información → Ajustes de confianza de certificados** y activar el certificado.
4. Abre la dirección `https://…` de la aplicación. Ya no debe mostrar avisos.

Si instalaste la versión simple **HTTP**, no hace falta nada de esto, pero la cámara del celular no funcionará (puedes tomar la foto con la app de cámara del teléfono e importarla).

### Iniciar sesión

Escribe tu **correo** y **contraseña** y pulsa **Iniciar sesión**.

- La contraseña tiene mínimo **12 caracteres**.
- Después de **5 intentos fallidos** el acceso se bloquea **15 minutos**.
- Si pasas **3 horas sin usar** la aplicación, la sesión se cierra sola.
- Puedes entrar desde varios dispositivos a la vez (por ejemplo PC y celular).

¿Olvidaste la contraseña? En el PC servidor: **Inicio → PHR Consultas → Cambiar contraseña del administrador**.

---

### Varias personas en la oficina (desde la versión 1.3)
- Quien necesite entrar pulsa **Solicitar acceso** en la pantalla de inicio y llena su nombre, correo y contraseña.
- Tú (el desarrollador) recibes un correo con un botón **Revisar la solicitud**: ahí la apruebas o la rechazas. También puedes
  hacerlo en **Configuración → Usuarios**, donde además eliges a qué correo llegan las solicitudes, cierras el
  registro y desactivas a quien ya no deba entrar (se cierran sus sesiones al instante).
- Al aprobar eliges su **rol**: co-propietario, usuario normal, solo lectura o uno creado por ti.

### Roles y acceso a clientes (desde la versión 1.9)
- **Configuración → Roles y permisos → Nuevo rol** (o **Editar** en uno existente): eliges la regla general de clientes
  (no ve ninguno, solo ver, ver y modificar), las excepciones para clientes concretos y los permisos adicionales.
- Para **una sola persona**: en la lista de usuarios, **Clientes** → elige el cliente y pon «Solo ver». Vale al instante.
- Quien solo puede ver un cliente encuentra el aviso **Solo ver** arriba y ningún botón para agregar, editar o borrar.

### Tu foto y tu nombre
- **Configuración → Tu perfil** (o tu nombre arriba a la derecha → **Mi perfil**).

### Decoración de las fechas especiales (desde la versión 1.10)
En Navidad, Año Nuevo, Reyes, las fiestas patrias y otras fechas, la aplicación se decora sola. En el inicio de sesión lo que cae se
acumula abajo: pasa el ratón (o el dedo) para apartarlo. Dentro, desaparece en cuanto empiezas a trabajar.
Para quitarla: botón **Quitar decoración** del inicio de sesión, o menú de tu usuario → **Ambiente**. Ahí mismo la vuelves a poner.

### Borradores: salir por accidente no pierde nada
- Lo que escribes en un formulario o en el escáner se guarda solo en ese navegador. Al volver aparece **Continuar borrador**,
  o el formulario ya relleno, con la opción **Empezar de cero**. Se borran al guardar, al descartarlos o a los 30 días.
- Se quedan en ese equipo: no pasan al celular ni a otra PC. Los archivos adjuntos y las contraseñas nunca se guardan.

## 2. Lo básico: cliente activo y período

Esta aplicación está pensada para **llevar la contabilidad de varias empresas (clientes)**. Cada una guarda sus datos completamente separados.

- **Cliente activo:** el selector de arriba. Casi todo lo que ves (ventas, compras, inventario, impuestos…) pertenece al cliente que tengas seleccionado. **Antes de registrar algo, confirma que el cliente correcto esté activo.**
- **Período:** en las pantallas que lo usan hay un selector: *Este mes*, *Mes anterior*, *Este año*, *Año anterior*, *Todo el historial* o *Rango personalizado*. Solo cambia qué fechas se muestran y se suman.

El menú lateral (en el celular, el botón de las tres rayas) tiene estas secciones:

| Sección | Para qué sirve |
|---|---|
| **Dashboard** | Resumen del cliente: indicadores, gráficos y alertas |
| **Clientes** | Las empresas que administras |
| **Contabilidad** | Ventas, Compras, Gastos, Inventario, Activos fijos, Pasivos, Patrimonio |
| **Finanzas** | Estados financieros y Flujo de caja |
| **Impuestos DGII** | ITBIS, ISR estimado y archivos 606/607 |
| **Documentos** | Archivo documental y Escáner |
| **Cotizaciones** | Cotizaciones a clientes |
| **Configuración** | Contraseña, dispositivos, parámetros fiscales, copias de seguridad |

---

## 3. Paso a paso

### 3.1 Crear un cliente

1. **Clientes → Nuevo cliente.**
2. Completa **Razón social**, **RNC o cédula** (9 u 11 dígitos; los guiones se aceptan), **Régimen tributario** (texto libre) y **Teléfono**. Correo y dirección son opcionales.
3. Guarda y pulsa **Abrir cliente** (o usa **Abrir** en la fila) para dejarlo como cliente activo.

Solo puede haber **un cliente activo por RNC**.

**Archivar o eliminar:** *Archivar* esconde al cliente sin borrar nada y se puede *Restaurar* (marca «Ver archivados»). *Eliminar* es **definitivo**: si el cliente tiene datos, la aplicación te lo advierte y pide una segunda confirmación. No se puede deshacer; archiva si tienes dudas.

### 3.2 Registrar ventas, compras y gastos

**Contabilidad → Ventas / Compras / Gastos → Agregar…**

| Campo | Qué poner |
|---|---|
| Fecha | Fecha del comprobante |
| NCF | Número de comprobante (11 a 19 letras o números). Puede quedar vacío |
| Cliente / Proveedor | Nombre de la contraparte (en ventas, tu cliente; en compras, el proveedor) |
| RNC o cédula | De la contraparte |
| Base imponible | Monto antes de ITBIS. **Usa un valor negativo para notas de crédito** |
| Tratamiento del ITBIS | *Aplicar tasa de ITBIS*, *Exento de ITBIS* o *Indicar monto de ITBIS* |
| Monto exento / retenido | Si aplica |

El **ITBIS y el total los calcula la aplicación al guardar** (no se escriben a mano, salvo la opción «Indicar monto»). La tasa normal se define en **Configuración → Parámetros fiscales** (18 % por defecto).

**Aviso de NCF repetido:** si registras un NCF que ya existe, la aplicación te **avisa**, pero te deja guardarlo (por si es correcto).

Cada tabla muestra abajo los totales del período y tiene búsqueda por NCF o nombre. Los tres botones de cada fila permiten **editar**, **archivar** o **eliminar**.

> **NCF sin repetir:** no se puede guardar dos veces el mismo NCF con el RNC de quien lo emite. En ventas lo emites tú, así que no se repite nunca; en compras y gastos, el mismo NCF de otro proveedor sí se admite.

### 3.3 Inventario

**Contabilidad → Inventario → Nuevo artículo.** Código (único entre los artículos activos del cliente), nombre, existencia, costo unitario y precio de venta. El valor de cada artículo es **existencia × costo**.

> El inventario **se mueve solo**: los artículos de una compra suman existencia (los nuevos se crean) y los de una venta la descuentan, a costo promedio. Si editas o eliminas la compra o la venta, la existencia se corrige. No se puede vender más de lo que hay: registra antes la compra o usa **Ajustar**. **Kardex** muestra cada entrada y salida; las mermas cuentan como pérdida del período.

### 3.3.1 Gastos en texto libre, producción, créditos y cuentas (v1.7)

- **Gasto rápido:** en Gastos, escribe «Combustible del camión 2,500 con tarjeta ayer» y pulsa ↵. Se prellena el formulario; revísalo y guarda. El importe entra como exento: si tienes comprobante con ITBIS, corrige los montos.
- **RNC mientras escribes:** el nombre aparece antes de terminar el número; Tab lo completa. Para que reconozca cualquier RNC, importa una vez el listado de la DGII (`DGII_RNC.zip`) en **Impuestos → Contribuyentes → Importar**.
- **Producción:** registra un lote con sus materiales, mano de obra y costos indirectos; descuenta los materiales y da entrada al producto con su costo.
- **Por cobrar y por pagar:** ventas y compras a crédito, su antigüedad y sus abonos (que pueden ir al flujo de caja).
- **Catálogo de cuentas:** carga la plantilla de manufactura de alimentos (54 cuentas) y asígnalas a los registros. Lo que pongas en 7.1.04 (no deducibles) se suma a la base del ISR estimado.
- **Escáner:** la lectura empieza sola. Lee artículos, distingue venta de compra y usa el código QR de los e-CF. Revisa siempre lo marcado «Revisar» o «Dudoso».

### 3.4 Activos fijos

**Contabilidad → Activos fijos → Nuevo activo.** Indica nombre, fecha de adquisición, costo, vida útil en años y valor residual. La aplicación calcula la **depreciación en línea recta, por meses completos** hasta la fecha de corte del período.

> Es depreciación **contable**. No es la depreciación fiscal por categorías de la DGII.

### 3.5 Pasivos y patrimonio

**Contabilidad → Pasivos / Patrimonio.** Cada partida lleva concepto, monto, fecha (opcional) y notas. Una partida **sin fecha** cuenta en cualquier fecha de corte.

### 3.6 Flujo de caja

**Finanzas → Flujo de caja → Registrar movimiento.** Indica fecha, si es **Entrada** o **Salida**, categoría, descripción y monto (**siempre positivo**; el tipo dice si entra o sale).

> El flujo de caja solo incluye lo que **tú registras aquí**. Las ventas y compras **no** generan movimientos de caja automáticamente. El bloque «Referencia devengada» muestra lo facturado, pero **eso no es caja**.

### 3.7 Estados financieros

**Finanzas → Estados financieros.** Muestra el **Estado de resultados** y el **Balance general** del período.

- Utilidad = ventas − compras − gastos − depreciación. Las compras se tratan como costo.
- El **balance no se fuerza a cuadrar**: si hay diferencia, se muestra tal cual para que la revises.
- **Exportar PDF** descarga el informe.

### 3.8 Impuestos DGII

**Impuestos DGII** resume, para el período elegido:

- **ITBIS:** facturado, adelantado y el saldo a pagar o a favor.
- **ISR estimado:** solo aparece si configuraste la tasa en **Configuración → Parámetros fiscales**. Es una **estimación**, no una declaración.
- **Exportar 606 (compras y gastos) y 607 (ventas)** en archivos CSV.

> ⚠️ **Los archivos 606 y 607 son PRELIMINARES.** No son el formato oficial validado por la DGII. Sirven de borrador; revísalos antes de usarlos. Las filas sin NCF (o sin RNC del proveedor en el 606) se omiten y la pantalla te avisa cuántas fueron.

### 3.9 Cotizaciones

**Cotizaciones → Nueva cotización.** Número, fechas, estado, impuesto (se escribe a mano) y las líneas de detalle; el subtotal y el total se calculan al guardar. En la fila, **Exportar PDF** genera el documento para enviar. *(Esta pantalla tiene una estructura provisional.)*

---

## 4. Documentos

### 4.1 Archivo documental

**Documentos → Archivo documental.** Aquí guardas facturas, contratos y demás archivos **del cliente activo**.

- **Subir documento:** puedes elegir varios a la vez (también arrastrándolos). Se aceptan **PDF, JPG, PNG, WEBP, Word (.docx) y Excel (.xlsx)**, de hasta **30 MB** cada uno. La aplicación revisa el contenido real del archivo; si no es lo que dice ser, lo rechaza.
- **Buscar y filtrar** por categoría, tipo, clasificación, fecha o «Sin vincular a una transacción».
- **Ver** (vista previa), **Descargar**, editar datos, **vincular a una transacción** (una factura puede enlazarse a la venta o compra correspondiente) o eliminar.
- La clasificación automática solo **sugiere** una categoría («Por revisar»); queda como «Clasificado» cuando tú la confirmas. Las reglas se editan en **Configuración**.

Los archivos de Word y Excel solo se descargan (no tienen vista previa).

### 4.2 Escáner (celular)

**Documentos → Escáner** convierte fotos en un **PDF** guardado en el cliente.

1. **Elige cómo agregar páginas:** *Usar cámara*, *Tomar foto con el dispositivo* o *Importar imágenes o PDF*. Hasta **20 páginas** por escaneo.
2. **Revisa y ordena:** gira, recorta, reordena o quita páginas.
3. **Clasifica y guarda:** pon nombre, categoría, fecha y, si quieres, vincula una transacción. Marca la casilla que **confirma que las páginas pertenecen a ese cliente** y pulsa **Guardar en el archivo**.

El escaneo aparece en **Documentos → Archivo documental** con su **foto** y los datos leídos. Pulsa **Ver** para tener la foto y los datos juntos, o **Datos** para abrir el documento con lo escaneado (se puede descargar en PDF, Word, Excel, CSV, JSON o texto).

Consejos: buena luz, el papel sobre una superficie oscura y lisa, y la cámara paralela a la hoja.
Si **«Usar cámara»** no está disponible, es porque el celular aún no confía en el servidor (repite la instalación del certificado de la sección 1) o porque se instaló en modo HTTP. Mientras tanto usa *Tomar foto con el dispositivo*.

> **Si sales de la pantalla del escáner antes de guardar, las páginas se pierden.**

---

## 5. Configuración y seguridad

**Configuración** reúne:

- **Sesiones y dispositivos:** lista los dispositivos donde está abierta tu cuenta. Puedes **cerrar la sesión de uno** o **de todos**. Si ves un dispositivo que no reconoces, cierra todas las sesiones y cambia la contraseña.
- **Contraseña:** cambiarla (te pide la actual y mínimo 12 caracteres nuevos).
- **Parámetros fiscales:** tasa de ITBIS predeterminada y tasa de ISR estimado.
- **Categorías documentales y reglas de clasificación.**
- **Estado del sistema y copias de seguridad:** debe decir *Base de datos: Conectada*, *Almacenamiento: Disponible* y la **última copia «Al día»**. Si dice «Falló» o «Atrasada», avisa a quien administra el servidor.

Buenas costumbres:

- Usa una contraseña larga y única (una frase de varias palabras funciona muy bien).
- Cierra sesión (menú arriba a la derecha → **Cerrar sesión**) en equipos compartidos.
- No compartas la cuenta: guarda un registro de quién hizo qué (la aplicación registra cada cambio).

---

## 6. Copias de seguridad

El servidor hace **una copia cifrada cada día a las 3:00 a. m.** (si el PC estaba apagado, la hace al encenderse). Incluye la base de datos y todos los documentos. Las copias quedan en `C:\PHR-Consultas\backups`.

**Lo que debes hacer tú:**

1. **Copia esa carpeta `backups` a un lugar fuera del PC** (disco USB externo, otro computador, nube) al menos una vez por semana. *Una copia que está solo en el mismo PC no te protege si el PC se daña.*
2. **Guarda bien la «clave de las copias»** (el archivo `CLAVE-DE-COPIAS-PHR-Consultas.txt` que apareció en el escritorio al instalar). Muévela a un USB o gestor de contraseñas y bórrala del escritorio. **Sin esa clave, las copias no se pueden abrir.**
3. Para una copia inmediata (por ejemplo, antes de un cambio grande): **Inicio → PHR Consultas → Hacer copia de seguridad ahora**.

Restaurar una copia es un proceso de administrador (guía en `docs/recuperacion.md`).

---

## 7. Problemas frecuentes

| Qué pasa | Qué hacer |
|---|---|
| **No abre desde el celular** | Verifica que esté en el **mismo wifi** que el PC servidor, que el PC esté encendido, y que uses la dirección correcta (**Inicio → PHR Consultas → Estado del servidor**). |
| **El navegador dice «conexión no privada» / «no es seguro»** | Falta instalar el certificado en ese dispositivo: sección 1, «Primera vez en un celular». En iPhone, revisa el paso de «Ajustes de confianza de certificados». |
| **Antes funcionaba y hoy no** | Probablemente el router le cambió la IP al PC servidor. Reinicia sesión en el PC servidor y espera 2 minutos (se corrige solo); si no, **Inicio → PHR Consultas → Estado del servidor** y usa la IP nueva. Quien administra puede reservar la IP en el router para que no vuelva a cambiar. |
| **«Cargando…» eterno o error de conexión** | El servidor puede estar iniciando (tarda hasta 2–3 minutos tras encender el PC). Si persiste: **Inicio → PHR Consultas → Abrir PHR Consultas**. |
| **«Demasiadas solicitudes»** | Espera el tiempo que indica el mensaje y reintenta. |
| **Cuenta bloqueada** | Son 15 minutos tras 5 intentos fallidos. Espera o pide el cambio de contraseña. |
| **Se cerró la sesión sola** | Normal tras 3 horas sin actividad. Inicia sesión de nuevo. |
| **No me deja subir un archivo** | Solo PDF, JPG, PNG, WEBP, DOCX y XLSX de hasta 30 MB; los PDF con contraseña no se aceptan. |
| **No puedo guardar un cliente (RNC ya existe)** | Ya hay un cliente activo con ese RNC. Búscalo (o revisa archivados) en lugar de crear otro. |
| **En Configuración sale «Cookies sin HTTPS (solo desarrollo)»** | Es normal si se instaló en modo HTTP. |

---

## 8. Qué NO hace (todavía)

Para que no haya sorpresas:

- Los **606/607 son borradores**, no el formato oficial de la DGII.
- El **ISR es una estimación** y solo si defines la tasa.
- Las **cotizaciones** usan una estructura provisional.
- No hay **OCR** (lectura automática del texto de las facturas) ni **empleados / varios usuarios**: existe un único administrador.
- El inventario valora la existencia a costo promedio y no admite existencias negativas.
- Los gráficos del dashboard son propios de la aplicación; la personalización de widgets queda para una versión posterior.

---

## 9. Ayuda

Ante cualquier duda técnica, en el PC servidor abre **Inicio → PHR Consultas → Estado del servidor** y toma una captura de pantalla; es lo primero que pedirá quien te dé soporte. El registro de instalación está en `C:\PHR-Consultas\logs`.
