import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { state, setPeriod, PERIOD_LABELS } from '../core/state.js';
import { formatDate } from '../core/format.js';

let uid = 0;

/** Selector de período compartido por todas las secciones que dependen de fechas. */
export function periodControl() {
  const id = `period-${++uid}`;
  const select = h('select', { class: 'select', id }, Object.entries(PERIOD_LABELS).map(([value, label]) => h('option', { value }, label)));
  select.value = state.period.key;
  const from = h('input', { class: 'input', type: 'date', 'aria-label': 'Desde', value: state.period.from ?? '' });
  const to = h('input', { class: 'input', type: 'date', 'aria-label': 'Hasta', value: state.period.to ?? '' });
  const error = h('p', { class: 'field__error', role: 'alert', hidden: true });
  const custom = h('div', { class: 'period__custom', hidden: state.period.key !== 'custom' }, from, to,
    h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => {
      if (from.value && to.value && from.value > to.value) { error.textContent = 'La fecha inicial no puede ser posterior a la final.'; error.hidden = false; return; }
      error.hidden = true;
      setPeriod('custom', from.value || null, to.value || null);
    } }, 'Aplicar'), error);
  select.addEventListener('change', () => {
    if (select.value === 'custom') custom.hidden = false;
    else setPeriod(select.value);
  });
  const { from: f, to: t } = state.period;
  const range = f || t ? `${f ? formatDate(f) : 'inicio'} – ${t ? formatDate(t) : 'hoy'}` : 'Sin límite de fechas';
  return h('div', { class: 'period' },
    h('label', { class: 'sr-only', for: id }, 'Período'),
    select, h('span', { class: 'period__range' }, range), custom);
}

export function searchBox({ placeholder, value = '', onSearch }) {
  const input = h('input', { class: 'input input--search', type: 'search', placeholder, value, 'aria-label': placeholder });
  let timer;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => onSearch(input.value.trim()), 300); });
  return h('div', { class: 'search' }, icon('search', { size: 18, class: 'search__icon' }), input);
}
