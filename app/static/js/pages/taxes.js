import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { money } from '../core/format.js';
import { pageHeader } from '../components/page.js';
import { periodControl } from '../components/toolbar.js';
import { withClient } from '../components/guard.js';
import { totalsView } from '../components/crud.js';

const TYPES = { sale: 'Ventas', purchase: 'Compras', expense: 'Gastos' };

export const taxesPage = withClient((view, { signal }) => {
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  view.append(pageHeader('Impuestos DGII', 'ITBIS, ISR estimado y formatos de envío del cliente activo.'), periodControl(), body);

  async function load() {
    body.replaceChildren(h('div', { class: 'skeleton skeleton--row' }));
    try {
      const s = await api(scoped('/taxes/summary', withPeriod()), { signal });
      const balanceLabel = s.itbis_balance_kind === 'in_favor' ? 'Saldo a favor de ITBIS' : 'ITBIS por pagar';
      body.replaceChildren(
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('h2', {}, 'ITBIS')),
          h('div', { class: 'card__body' }, totalsView([
            { label: 'ITBIS facturado', value: money(s.itbis_billed) }, { label: 'ITBIS adelantado', value: money(s.itbis_advanced) },
            { label: balanceLabel, value: money(Math.abs(Number(s.itbis_balance)).toString()) },
          ]))),
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('h2', {}, 'Impuesto sobre la renta (estimado)')),
          h('div', { class: 'card__body' }, totalsView([
            { label: 'Utilidad antes de impuesto', value: money(s.profit_before_tax) },
            ...(Number(s.non_deductible) ? [{ label: 'Gastos no deducibles (se suman)', value: money(s.non_deductible) }] : []),
            { label: 'Tasa configurada', value: s.isr_rate === null ? 'No configurada' : `${Number(s.isr_rate)} %` },
            { label: 'ISR estimado', value: s.isr_estimated === null ? '—' : money(s.isr_estimated) },
          ]), s.isr_rate === null ? h('p', { class: 'note' }, 'Define la tasa según el régimen del cliente en ', h('a', { href: '#/configuracion' }, 'Configuración'), '. No se asume ninguna tasa.') : null)),
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('h2', {}, 'Comprobantes del período')),
          h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
            h('thead', {}, h('tr', {}, ['Tipo', 'Comprobantes', 'Con NCF', 'Sin NCF'].map((t, i) => h('th', { scope: 'col', class: i ? 'is-num' : '' }, t)))),
            h('tbody', {}, Object.entries(s.vouchers).map(([k, v]) => h('tr', {}, h('th', { scope: 'row' }, TYPES[k]), h('td', { class: 'is-num' }, String(v.vouchers)), h('td', { class: 'is-num' }, String(v.with_ncf)), h('td', { class: 'is-num' }, String(v.missing_ncf)))))))),
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, 'Formatos de envío 606, 607 y 608'), h('p', {}, 'TXT oficial para la Oficina Virtual, Excel de control e importación de tus controles.'))),
          h('div', { class: 'card__body toolbar' },
            h('a', { class: 'btn btn--primary', href: '#/impuestos/formatos' }, 'Ir a los formatos'),
            h('a', { class: 'btn btn--secondary', href: '#/impuestos/anulados' }, 'Comprobantes anulados'),
            h('a', { class: 'btn btn--secondary', href: '#/impuestos/contribuyentes' }, 'Contribuyentes'))),
        h('ul', { class: 'notes' }, s.notes.map((n) => h('li', {}, n))),
      );
    } catch (err) {
      if (err.name === 'AbortError') return;
      body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
    }
  }
  load();
});
