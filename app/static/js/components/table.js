import { h } from '../core/dom.js';

/** Tabla de datos. columns: [{label, align?: 'right', cell: (row) => Node|string}]
 *  actions: (row) => [{label, onClick, danger?}] */
export function dataTable({ columns, rows, actions = null, caption }) {
  const head = h('tr', {}, columns.map((c) => h('th', { scope: 'col', class: c.align === 'right' ? 'is-num' : '' }, c.label)),
    actions ? h('th', { scope: 'col', class: 'table__actions' }, h('span', { class: 'sr-only' }, 'Acciones')) : null);
  const body = rows.map((row) => h('tr', {},
    columns.map((c, i) => {
      const content = c.cell(row);
      // Tinta roja para los importes negativos (el signo «−» se mantiene: el color nunca es la única señal)
      const neg = typeof content === 'string' && content.startsWith('−') ? ' is-neg' : '';
      return i === 0 ? h('th', { scope: 'row', class: 'table__primary' }, content)
        : h('td', { class: `${c.align === 'right' ? 'is-num' : ''}${neg}` }, content);
    }),
    actions ? h('td', { class: 'table__actions' }, h('div', { class: 'row-actions' },
      actions(row).map((a) => h('button', { class: `btn btn--sm ${a.danger ? 'btn--danger' : 'btn--ghost'}`, type: 'button', onclick: (e) => a.onClick(row, e.currentTarget) }, a.label)))) : null));
  return h('div', { class: 'table-wrap', role: 'region', tabindex: '0', 'aria-label': caption },
    h('table', { class: 'table' }, caption ? h('caption', { class: 'sr-only' }, caption) : null, h('thead', {}, head), h('tbody', {}, body)));
}

export function pagination({ total, limit, offset, onPage }) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return h('nav', { class: 'pager', 'aria-label': 'Paginación' },
    h('span', { class: 'pager__info' }, `Mostrando ${from}–${to} de ${total}`),
    h('div', { class: 'pager__btns' },
      h('button', { class: 'btn btn--secondary btn--sm', type: 'button', disabled: offset === 0, onclick: () => onPage(Math.max(0, offset - limit)) }, 'Anterior'),
      h('button', { class: 'btn btn--secondary btn--sm', type: 'button', disabled: offset + limit >= total, onclick: () => onPage(offset + limit) }, 'Siguiente')));
}
