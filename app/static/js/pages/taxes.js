import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { money, formatDate } from '../core/format.js';
import { pageHeader } from '../components/page.js';
import { periodControl } from '../components/toolbar.js';
import { withClient } from '../components/guard.js';
import { totalsView } from '../components/crud.js';
import { toast } from '../components/toast.js';

const TYPES = { sale: 'Ventas', purchase: 'Compras', expense: 'Gastos' };

async function openExport(kind) {
  let check;
  try {
    check = await api(scoped(`/taxes/${kind}/check`, withPeriod()));
  } catch (err) { toast.error(err.message); return; }

  const href = `/api/v1${scoped(`/taxes/${kind}/download`, withPeriod())}`;
  const shown = check.issues.slice(0, 10);
  const dialog = h('dialog', { class: 'dialog dialog--form dialog--wide', 'aria-labelledby': 'exp-title' },
    h('div', { class: 'dialog__body' },
      h('h2', { class: 'dialog__title', id: 'exp-title' }, `Exportación ${kind} preliminar`),
      h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }), h('span', {}, check.warning)),
      h('p', {}, `Filas incluidas: ${check.rows_included}. Filas omitidas por datos obligatorios ausentes: ${check.rows_omitted}.`),
      check.rows_omitted ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, ['Fecha', 'NCF', 'Tercero', 'Motivo'].map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', {}, shown.map((i) => h('tr', {}, h('td', {}, formatDate(i.transaction_date)), h('td', {}, i.ncf ?? '—'), h('td', {}, i.third_party_name), h('td', {}, i.reason)))))) : null,
      check.rows_omitted > shown.length ? h('p', { class: 'note' }, `…y ${check.rows_omitted - shown.length} más.`) : null,
      h('p', { class: 'dialog__text' }, 'Campos oficiales que la aplicación todavía no captura:'),
      h('ul', { class: 'notes' }, check.missing_official_fields.map((f) => h('li', {}, f)))),
    h('div', { class: 'dialog__actions' },
      h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cerrar'),
      h('a', { class: `btn btn--primary ${check.rows_included ? '' : 'is-disabled'}`, href: check.rows_included ? href : null, download: '', 'aria-disabled': check.rows_included ? null : 'true' }, icon('download', { size: 18 }), 'Descargar CSV preliminar')));
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

export const taxesPage = withClient((view, { signal }) => {
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  view.append(pageHeader('Impuestos DGII', 'ITBIS, ISR estimado y exportaciones preliminares 606 y 607 del cliente activo.'), periodControl(), body);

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
            { label: 'Tasa configurada', value: s.isr_rate === null ? 'No configurada' : `${Number(s.isr_rate)} %` },
            { label: 'ISR estimado', value: s.isr_estimated === null ? '—' : money(s.isr_estimated) },
          ]), s.isr_rate === null ? h('p', { class: 'note' }, 'Define la tasa según el régimen del cliente en ', h('a', { href: '#/configuracion' }, 'Configuración'), '. No se asume ninguna tasa.') : null)),
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('h2', {}, 'Comprobantes del período')),
          h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
            h('thead', {}, h('tr', {}, ['Tipo', 'Comprobantes', 'Con NCF', 'Sin NCF'].map((t, i) => h('th', { scope: 'col', class: i ? 'is-num' : '' }, t)))),
            h('tbody', {}, Object.entries(s.vouchers).map(([k, v]) => h('tr', {}, h('th', { scope: 'row' }, TYPES[k]), h('td', { class: 'is-num' }, String(v.vouchers)), h('td', { class: 'is-num' }, String(v.with_ncf)), h('td', { class: 'is-num' }, String(v.missing_ncf)))))))),
        h('section', { class: 'card' }, h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, 'Exportar 606 y 607'), h('p', {}, 'Archivos preliminares: no están validados con la especificación vigente de la DGII.'))),
          h('div', { class: 'card__body toolbar' },
            h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => openExport('606') }, 'Exportar 606 (compras y gastos)'),
            h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => openExport('607') }, 'Exportar 607 (ventas)'))),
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
