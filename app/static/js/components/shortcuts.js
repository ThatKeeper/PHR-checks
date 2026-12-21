// Atajos de teclado para el trabajo diario. Solo actúan si no se está escribiendo en un campo ni hay un diálogo abierto.
//   ?          muestra esta ayuda
//   g + letra  va a una sección (g d = Dashboard, g v = Ventas…)
//   n          nuevo registro en la sección actual (el botón principal de la barra)
import { h } from '../core/dom.js';

export const GO_KEYS = {
  d: ['/dashboard', 'Dashboard'],
  l: ['/clientes', 'Clientes'],
  v: ['/contabilidad/ventas', 'Ventas'],
  c: ['/contabilidad/compras', 'Compras'],
  g: ['/contabilidad/gastos', 'Gastos'],
  n: ['/contabilidad/inventario', 'Inventario'],
  p: ['/contabilidad/creditos', 'Por cobrar y por pagar'],
  f: ['/finanzas/flujo-de-caja', 'Flujo de caja'],
  r: ['/finanzas/estados-financieros', 'Estados financieros'],
  i: ['/impuestos', 'Impuestos DGII'],
  a: ['/documentos/archivo', 'Archivo documental'],
  e: ['/documentos/escaner', 'Escáner'],
  q: ['/cotizaciones', 'Cotizaciones'],
  s: ['/configuracion', 'Configuración'],
};

const isTyping = (el) => el?.closest?.('input, textarea, select, .cselect, [contenteditable="true"]');

export function installShortcuts({ onPalette }) {
  const rows = [
    [['Ctrl', 'K'], 'Buscar una sección o acción'],
    [['/'], 'Buscar (igual que Ctrl K)'],
    [['n'], 'Nuevo registro en la sección actual'],
    [['?'], 'Ver estos atajos'],
    ...Object.entries(GO_KEYS).map(([k, [, label]]) => [['g', k], `Ir a ${label}`]),
  ];
  const dialog = h('dialog', { class: 'dialog dialog--shortcuts', 'aria-labelledby': 'kbd-title' },
    h('div', { class: 'dialog__body' },
      h('h2', { class: 'dialog__title', id: 'kbd-title' }, 'Atajos de teclado'),
      h('p', { class: 'dialog__text' }, 'Las combinaciones con «g» se pulsan una tecla después de la otra.'),
      h('dl', { class: 'shortcuts' }, rows.map(([keys, label]) => h('div', { class: 'shortcuts__row' },
        h('dt', {}, keys.map((k, i) => [i ? h('span', { class: 'shortcuts__then' }, keys[0] === 'Ctrl' ? '+' : 'luego') : null, h('kbd', {}, k)])),
        h('dd', {}, label))))),
    h('div', { class: 'dialog__actions' }, h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cerrar')));
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  document.body.append(dialog);

  let pendingG = 0;
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target) || document.querySelector('dialog[open]')) return;
    if (pendingG && Date.now() - pendingG < 1200) {
      pendingG = 0;
      const target = GO_KEYS[e.key.toLowerCase()];
      if (target) { e.preventDefault(); location.hash = `#${target[0]}`; }
      return;
    }
    if (e.key === 'g') { pendingG = Date.now(); return; }
    if (e.key === '?') { e.preventDefault(); dialog.showModal(); return; }
    if (e.key === 'n') {
      const add = document.querySelector('#main .toolbar .btn--primary:not(:disabled)');
      if (add) { e.preventDefault(); add.click(); }
    }
  });
  return { help: () => dialog.showModal(), palette: onPalette };
}
