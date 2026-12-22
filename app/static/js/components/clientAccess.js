import { h } from '../core/dom.js';

export const LEVELS = { none: 'No lo ve', read: 'Solo ver', write: 'Ver y modificar' };
export const LEVELS_ALL = { none: 'No ve ninguno', read: 'Solo ver', write: 'Ver y modificar' };

/** Control de formulario: nivel de acceso a cada cliente. Valor: {id: 'none'|'read'|'write'}; lo que no está sigue la regla
 *  general. `inherited(id)` devuelve el nivel que tendría sin excepción (se muestra en la primera opción). */
export function clientAccessControl({ clients, inherited, inheritLabel }) {
  let value = {};
  const search = h('input', { class: 'input', type: 'search', placeholder: 'Buscar cliente por nombre o RNC', 'aria-label': 'Buscar cliente', autocomplete: 'off' });
  const list = h('ul', { class: 'access-list' });
  const summary = h('p', { class: 'field__help', 'aria-live': 'polite' });
  const rows = clients.map((c) => {
    const general = h('option', { value: '' });
    const select = h('select', { class: 'select--native', 'aria-label': `Acceso a ${c.legal_name}` }, general, Object.entries(LEVELS).map(([k, l]) => h('option', { value: k }, l)));
    select.addEventListener('change', () => { if (select.value) value[c.id] = select.value; else delete value[c.id]; paint(); });
    const el = h('li', { class: 'access-list__row' }, h('span', { class: 'access-list__name' }, c.legal_name, h('small', { class: 'cell-sub' }, c.rnc, c.archived ? ' · archivado' : '')), select);
    return { c, el, select, general };
  });
  function paint() {
    const n = Object.keys(value).length;
    summary.textContent = !clients.length ? 'Todavía no hay clientes.' : n ? `${n} ${n === 1 ? 'cliente con regla propia' : 'clientes con regla propia'}.` : 'Sin reglas propias por cliente.';
    for (const r of rows) {
      r.select.value = value[r.c.id] ?? '';
      r.general.textContent = `${inheritLabel}: ${LEVELS[inherited(r.c.id)].toLowerCase()}`;
      r.el.classList.toggle('is-set', r.c.id in value);
    }
  }
  search.addEventListener('input', (e) => {
    e.stopPropagation();      // buscar no es un cambio del formulario
    const q = search.value.trim().toLowerCase();
    for (const r of rows) r.el.hidden = Boolean(q) && !`${r.c.legal_name} ${r.c.rnc}`.toLowerCase().includes(q);
  });
  search.addEventListener('change', (e) => e.stopPropagation());
  list.append(...rows.map((r) => r.el));
  return {
    input: search, node: h('div', { class: 'access-box' }, clients.length > 6 ? search : null, list, summary),
    get: () => ({ ...value }),
    set: (v) => { const known = new Set(clients.map((c) => c.id)); value = Object.fromEntries(Object.entries(v || {}).filter(([id]) => known.has(id))); paint(); },
    refresh: paint,
    validate: () => null,
  };
}
