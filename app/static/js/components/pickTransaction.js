import { h } from '../core/dom.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { money, formatDate } from '../core/format.js';

const TYPE = { sale: 'Venta', purchase: 'Compra', expense: 'Gasto' };

/** Diálogo para buscar una venta, compra o gasto del cliente activo. Devuelve la transacción elegida o null. */
export function pickTransaction() {
  return new Promise((resolve) => {
    let timer; let chosen = null;
    const results = h('ul', { class: 'pick__list', 'aria-live': 'polite' });
    const input = h('input', { class: 'input', type: 'search', placeholder: 'Buscar por NCF, nombre o RNC', 'aria-label': 'Buscar transacción' });
    const dialog = h('dialog', { class: 'dialog dialog--form', 'aria-labelledby': 'pick-title' },
      h('div', { class: 'dialog__body' }, h('h2', { class: 'dialog__title', id: 'pick-title' }, 'Vincular a una transacción'),
        h('p', { class: 'dialog__text' }, 'Elige la venta, compra o gasto al que pertenece este documento.'), input, results),
      h('div', { class: 'dialog__actions' }, h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cancelar')));
    async function search() {
      results.replaceChildren(h('li', { class: 'pick__empty' }, 'Buscando…'));
      try {
        const { items } = await api(scoped('/transactions/search', { q: input.value.trim() }));
        results.replaceChildren(...(items.length ? items.map((t) => h('li', { class: 'pick__item' },
          h('div', {}, h('strong', {}, `${TYPE[t.type]} ${t.ncf ?? '(sin NCF)'}`), h('span', { class: 'pick__meta' }, `${t.third_party_name} · ${formatDate(t.transaction_date)} · ${money(t.total_amount)}`)),
          h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => { chosen = t; dialog.close(); } }, 'Elegir')))
          : [h('li', { class: 'pick__empty' }, 'No hay transacciones que coincidan.')]));
      } catch (err) { results.replaceChildren(h('li', { class: 'pick__empty' }, err.message)); }
    }
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(search, 300); });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(chosen); });
    document.body.append(dialog); dialog.showModal(); input.focus(); search();
  });
}
