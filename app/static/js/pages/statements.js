import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { money, formatDate, formatDateTime } from '../core/format.js';
import { pageHeader } from '../components/page.js';
import { periodControl } from '../components/toolbar.js';
import { withClient } from '../components/guard.js';
import { toast } from '../components/toast.js';
import { downloadFile } from '../core/download.js';

const KIND = { recorded: 'Registrado', derived: 'Calculado' };

function statementTable(caption, lines, total) {
  const rows = lines.map((l) => h('tr', {},
    h('th', { scope: 'row' }, l.label, h('span', { class: 'badge badge--inline' }, KIND[l.kind] ?? l.kind)),
    h('td', { class: `is-num tabular${Number(l.amount) < 0 ? ' is-neg' : ''}` }, money(l.amount)),
    h('td', { class: 'statement__formula' }, l.formula)));
  if (total) rows.push(h('tr', { class: 'statement__total' }, h('th', { scope: 'row' }, total.label), h('td', { class: `is-num tabular${Number(total.amount) < 0 ? ' is-neg' : ''}` }, money(total.amount)), h('td', {}, total.formula ?? '')));
  return h('div', { class: 'table-wrap', role: 'region', tabindex: '0', 'aria-label': caption },
    h('table', { class: 'table table--statement' },
      h('caption', { class: 'statement__caption' }, caption),
      h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Partida'), h('th', { scope: 'col', class: 'is-num' }, 'Importe'), h('th', { scope: 'col' }, 'Cómo se calcula'))),
      h('tbody', {}, rows)));
}

const notes = (list) => h('ul', { class: 'notes' }, list.map((n) => h('li', {}, n)));

export const statementsPage = withClient((view, { signal }) => {
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  const pdfBtn = h('button', { class: 'btn btn--secondary', type: 'button', 'data-export': '', onclick: exportPdf }, icon('file-text', { size: 18 }), 'Exportar PDF');

  async function exportPdf() {
    pdfBtn.disabled = true;
    pdfBtn.setAttribute('aria-busy', 'true');
    try {
      await downloadFile(scoped('/financial-statements/pdf', withPeriod()), 'Estados_financieros.pdf');
      toast.success('PDF generado.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      pdfBtn.disabled = false;
      pdfBtn.removeAttribute('aria-busy');
    }
  }

  view.append(
    pageHeader('Estados financieros', 'Estado de resultados y balance general del cliente activo, calculados en el servidor.'),
    h('div', { class: 'toolbar no-print' }, periodControl(), h('div', { class: 'toolbar__spacer' }), pdfBtn,
      h('button', { class: 'btn btn--secondary', type: 'button', 'data-export': '', onclick: () => window.print() }, icon('printer', { size: 18 }), 'Imprimir')),
    body,
  );

  async function load() {
    body.replaceChildren(h('div', { class: 'skeleton skeleton--row' }), h('div', { class: 'skeleton skeleton--row' }));
    try {
      const d = await api(scoped('/financial-statements', withPeriod()), { signal });
      const inc = d.income_statement;
      const bs = d.balance_sheet;
      const profit = inc.lines.find((l) => l.key === 'profit_before_tax');
      body.replaceChildren(
        h('p', { class: 'note' }, `Período: ${d.period.date_from ? formatDate(d.period.date_from) : 'desde el inicio de los registros'} – ${formatDate(d.period.date_to)}. Generado el ${formatDateTime(d.generated_at)}.`),
        h('section', { class: 'card', 'aria-label': 'Estado de resultados' }, statementTable('Estado de resultados', inc.lines.filter((l) => l !== profit), profit), h('div', { class: 'card__body' }, notes(inc.notes))),
        h('section', { class: 'card', 'aria-label': 'Balance general' },
          statementTable(`Balance general al ${formatDate(bs.as_of)} — Activos`, bs.assets, { label: 'Total activos', amount: bs.total_assets }),
          statementTable('Pasivos', bs.liabilities, { label: 'Total pasivos', amount: bs.total_liabilities }),
          statementTable('Patrimonio', bs.equity, { label: 'Total patrimonio', amount: bs.total_equity }),
          h('div', { class: 'card__body' },
            bs.balanced
              ? h('div', { class: 'alert alert--info', role: 'status' }, icon('circle-check', { size: 18 }), h('span', {}, 'El balance cuadra: activos = pasivos + patrimonio.'))
              : h('div', { class: 'alert alert--warning', role: 'alert' }, icon('triangle-alert', { size: 18 }),
                h('span', {}, `Descuadre de ${money(bs.difference)} (activos − pasivos − patrimonio). No se ajusta con una cuenta de cuadre: revisa los registros.`)),
            notes(bs.notes))),
      );
    } catch (err) {
      if (err.name === 'AbortError') return;
      body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
      toast.error(err.message);
    }
  }
  load();
});
