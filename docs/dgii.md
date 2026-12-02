# Exportaciones 606 / 607 — estado y validación

**Estado actual: PRELIMINAR. No son archivos oficiales ni están listos para presentar ante la DGII.**

La aplicación genera un CSV (UTF-8 con BOM, separador coma, fin de línea CRLF) con 7 columnas: RNC/Cédula, NCF, fecha del comprobante (AAAAMMDD), monto facturado sin ITBIS, ITBIS facturado, monto retenido y monto total. Cada archivo lleva «PRELIMINAR» en el nombre y la cabecera `X-Export-Status: preliminary`; la pantalla muestra una advertencia y la lista de comprobantes omitidos (sin NCF, sin RNC…).

## Por qué sigue siendo preliminar

No se ha recibido ni se ha podido consultar (este proyecto no inventa formatos) la especificación vigente de la DGII. Faltan, como mínimo, estos campos que el formato oficial exige y que hoy no se capturan o no se mapean:

- **606:** tipo de identificación, tipo de bienes y servicios comprados, NCF modificado, fecha de pago, forma de pago, retenciones de ITBIS/ISR por tipo.
- **607:** tipo de identificación, tipo de ingreso, NCF modificado, retenciones por tipo, montos por forma de cobro.

## Qué se endureció en la Fase 6

- Neutralización de «inyección de fórmulas» (valores que empiezan por `= + - @` se prefijan con `'`).
- La comprobación (`/taxes/{606|607}/check`) devuelve ahora **totales de lo incluido y de lo omitido**, para conciliar con el resumen de impuestos: lo omitido nunca desaparece sin aviso.
- Pruebas de columnas, codificación, totales y conciliación (`tests/integration/test_phase6_exports.py`).

## Cómo pasar de preliminar a oficial (pendiente de ti)

1. Obtén de la DGII la **norma y el formato técnico vigentes** de los formatos 606 y 607 (Formato de Envío de Datos) y entrégalos al proyecto.
2. Definir qué campos nuevos se capturan en ventas/compras/gastos (p. ej. tipo de bienes y servicios) y su migración; ninguno se inventará.
3. Reemplazar `HEADERS`/`MISSING_OFFICIAL_FIELDS` en `app/services/exports/dgii.py` por la especificación y añadir pruebas con el archivo de ejemplo/validador de la DGII.
4. Validar con un archivo real en la Oficina Virtual (o con un contador) **antes** de quitar la etiqueta preliminar.
5. Hasta entonces, el contador debe revisar y completar los datos antes de cualquier presentación. Esta aplicación no presenta declaraciones.
