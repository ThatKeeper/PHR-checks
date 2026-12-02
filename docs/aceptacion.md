# Aceptación — Fase 6

Completa esta lista en el servidor de producción (o en uno igual) con datos representativos. Marca cada punto con fecha y quién lo comprobó.

## A. Automatizado (ejecutar `pytest`; ver README)

| Área | Prueba | Dónde |
|---|---|---|
| Cálculos | Resultados calculados a mano para un semestre (ventas, compras, gastos, ITBIS, caja, inventario, balance con descuadre) | `tests/acceptance/` |
| PDF | Cifras del PDF = cifras de pantalla; descuadre visible; texto hostil escapado; cotización | `tests/integration/test_phase6_exports.py`, `tests/unit/test_pdf_export.py` |
| Exportaciones | Columnas, BOM UTF-8, totales incluidos/omitidos, fórmulas neutralizadas, sin datos de otro cliente | ídem + acceptance |
| Aislamiento | Un cliente nunca ve datos/documentos/PDF de otro | `tests/integration/test_isolation.py`, acceptance |
| Persistencia | Misma base vista desde una app nueva | acceptance |
| Sesiones | Dos dispositivos; cambio de contraseña cierra los demás | `test_auth.py`, `test_phase6_account.py` |
| Seguridad | Autenticación/CSRF/origen en **todas** las rutas, SQLi, XSS, cabeceras, límites 413/429 | `tests/security/` |
| Copias | Cifrado, SHA-256, manipulación, frase incorrecta, retención, restauración | `tests/unit/test_backup_scripts.py` |

## B. Manual en el servidor real

- [ ] `python3 scripts/preflight.py` → «Listo para desplegar».
- [ ] HTTPS válido (candado) en PC y móvil; `http://` redirige a `https://`.
- [ ] Inicio de sesión desde PC **y** móvil a la vez; cerrar una no cierra la otra; «cerrar todas» funciona.
- [ ] Crear cliente, 3 ventas, 2 compras, 1 gasto; comparar totales de Dashboard, Impuestos y Estados con una calculadora.
- [ ] **Exportar PDF** de estados: abrir en PC y en el móvil (iOS Safari y Android Chrome); cifras = pantalla.
- [ ] Exportar PDF de una cotización y revisarlo antes de enviarlo a un cliente (formato provisional).
- [ ] Exportar 606/607: se descargan con etiqueta PRELIMINAR y la pantalla lista lo omitido.
- [ ] Escáner con **cámara del móvil** (HTTPS), 3 páginas, rotar/recortar, generar PDF; abrirlo desde el PC.
- [ ] Subir un `.exe` renombrado a `.pdf` → rechazado.
- [ ] Cambiar contraseña desde Configuración; el móvil queda desconectado; la contraseña vieja ya no entra.
- [ ] *Configuración → Estado del sistema*: base conectada, migraciones al día, copia «Al día».
- [ ] `backup` + `verify` → «VERIFICACIÓN CORRECTA». Copia llevada fuera del servidor.
- [ ] **Simulacro**: en un servidor de prueba, instalar desde cero y ejecutar `restore`; entrar y ver los datos y abrir un documento.
- [ ] Reinicio del servidor: todo vuelve solo.
- [ ] Pantallas a 360, 390, 768, 1024, 1366 y 1920 px sin scroll horizontal global; teclado y foco visibles.
- [ ] `pip-audit -r requirements.txt` y análisis de la imagen sin vulnerabilidades críticas pendientes.

## C. Pendientes que NO bloquean esta fase pero deben decidirse

- Especificación oficial DGII 606/607 (`docs/dgii.md`).
- Formato definitivo de cotizaciones (sigue provisional).
- Pruebas Playwright (no incluidas: requieren la aplicación en marcha).
- Consulta de la bitácora de auditoría en la interfaz.
