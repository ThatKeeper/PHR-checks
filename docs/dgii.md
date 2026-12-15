# Formatos de envío de datos 606, 607 y 608 (v1.6)

**Estado:** archivos TXT con la estructura de los instructivos oficiales de la DGII y Excel de control.
Fuentes (dgii.gov.do → Publicaciones → Formatos de envío de datos): *Llenado y Remisión del Formato 606* (feb. 2026),
*Instructivo de Llenado y Envío del Formato 607*, *Instructivo de llenado y envío del Formato 608*.
Recomendación: pasar el primer TXT de cada formato por la **Herramienta de Pre-validación** de la DGII.

## Archivo TXT
- Nombre: `DGII_F_<606|607|608>_<RNC informante>_<AAAAMM>.TXT` (como la herramienta oficial). ASCII, fin de línea CRLF.
- Primera línea: `<formato>|<RNC informante>|<AAAAMM>|<cantidad de registros>`.
- Una línea por comprobante, campos separados por `|`, importes con punto decimal y dos decimales, fechas `AAAAMMDD`.
  Los campos opcionales sin valor quedan vacíos; los obligatorios de monto se escriben aunque sean `0.00`.
- Es mensual: solo se genera con un período de un mes. Límites: 606 = 10 000, 607 = 65 000, 608 = 4 999 registros.

### 606 (23 campos)
RNC/cédula · tipo id (1 RNC, 2 cédula) · tipo de bienes y servicios (01-11) · NCF · NCF modificado · fecha comprobante ·
fecha pago · monto servicios · monto bienes · total facturado · ITBIS facturado · ITBIS retenido · ITBIS sujeto a
proporcionalidad (Art. 349) · ITBIS llevado al costo · ITBIS por adelantar (= facturado − al costo) · ITBIS percibido ·
tipo de retención ISR (01-09) · monto retención renta · ISR percibido · ISC · otros impuestos/tasas · propina legal ·
forma de pago (01-07).

Reglas que se validan: NCF de 11, 13 (e-CF) o 19 posiciones; RNC/cédula obligatorio (en B13/B17/E43/E47 se usa el del
informante); tipo de bienes y forma de pago obligatorios; con ITBIS o ISR retenido, fecha de pago obligatoria; tipo y
monto de retención ISR van juntos; notas de crédito/débito (B03/B04/E33/E34) con NCF modificado y montos en positivo;
NCF + RNC repetidos en el mes.

### 607 (23 campos)
RNC/cédula · tipo id · NCF · NCF modificado · tipo de ingreso (01-06) · fecha comprobante · fecha de retención ·
monto facturado · ITBIS facturado · ITBIS retenido por terceros · ITBIS percibido · retención renta por terceros ·
ISR percibido · ISC · otros impuestos/tasas · propina legal · efectivo · cheque/transferencia/depósito ·
tarjeta · venta a crédito · bonos o certificados de regalo · permuta · otras formas de ventas.

Reglas: tipo de ingreso obligatorio; B01/E31 con RNC del cliente; con retenciones, fecha de retención; las formas de
cobro deben sumar el total de la factura (con impuestos).

### 608 (3 campos)
NCF anulado · fecha del comprobante · tipo de anulación (01-10).

## Dónde vive en el código
- Catálogos: `app/services/exports/dgii_catalogs.py` (y su copia para la interfaz `app/static/js/core/dgii.js`; una
  prueba comprueba que coinciden).
- Validación y TXT: `app/services/exports/dgii.py`. Excel: `dgii_excel.py`. Importación: `dgii_import.py`.
- Pruebas: `tests/integration/test_dgii_formats.py` (incluye una prueba opcional con el control real de la oficina:
  `PHR_REAL_606_XLSM=<ruta> PHR_REAL_606_PASSWORD=<clave> pytest -k real`).
