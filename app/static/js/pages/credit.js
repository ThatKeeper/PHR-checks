import { h } from '../core/dom.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { can, canWrite } from '../core/state.js';
import { money, formatDate } from '../core/format.js';
import { pageHeader } from '../components/page.js';
import { searchBox } from '../components/toolbar.js';
import { dataTable, pagination } from '../components/table.js';
import { totalsView } from '../components/crud.js';
import { emptyState } from '../components/empty.js';
import { withClient } from '../components/guard.js';
import { openForm } from '../components/form.js';
import { confirmDialog } from '../components/dialog.js';
import { toast } from '../components/toast.js';

const LIMIT = 25;
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const KINDS = {
  receivable: { tab: 'Por cobrar', party: 'Cliente', verb: 'cobro', done: 'Cobrado', empty: 'Aparecen aquí las ventas con forma de cobro «Venta a crédito».' },
  payable: { tab: 'Por pagar', party: 'Proveedor', verb: 'pago', done: 'Pagado', empty: 'Aparecen aquí las compras y gastos con forma de pago «Compra a crédito».' },
};

/** Cuentas por cobrar (1.1.02) y por pagar (2.1.01): saldo, antigüedad y abonos. */
export const creditPage = withClient((view, { signal }) => {
  const ui = { kind: 'receivable', q: '', settled: false, offset: 0 };
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  const tabs = h('div', { class: 'segmented', role: 'group', 'aria-label': 'Tipo de cuenta' }, Object.entries(KINDS).map(([kind, k]) => h('button', { class: 'segmented__btn', type: 'button', 'aria-pressed': String(kind === ui.kind), dataset: { kind }, onclick: () => {
    Object.assign(ui, { kind, offset: 0 });
    tabs.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.kind === kind)));
    load();
  } }, k.tab)));
  view.append(pageHeader('Por cobrar y por pagar', 'Ventas y compras a crédito pendientes, con su antigüedad y sus abonos.'),
    h('div', { class: 'toolbar' }, tabs, searchBox({ placeholder: 'Buscar por nombre, RNC o NCF', onSearch: (q) => { ui.q = q; ui.offset = 0; load(); } }),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', onchange: (e) => { ui.settled = e.target.checked; ui.offset = 0; load(); } }), 'Ver saldadas')), body);

  async function pay(row) {
    const k = KINDS[ui.kind];
    const saved = await openForm({
      title: `Registrar ${k.verb}`, description: `${row.third_party_name}${row.ncf ? ` · ${row.ncf}` : ''}. Pendiente: ${money(row.balance)}.`, submitLabel: `Registrar ${k.verb}`,
      values: { settlement_date: today(), amount: row.balance },
      fields: [
        { name: 'amount', label: 'Monto', type: 'money', required: true }, { name: 'settlement_date', label: 'Fecha', type: 'date', required: true },
        { name: 'register_cash', label: 'Flujo de caja', type: 'select', wide: true, options: [{ value: 'true', label: 'Registrar también el movimiento en Flujo de caja' }, { value: 'false', label: 'No: ya lo registré aparte' }], default: 'true' },
        { name: 'notes', label: 'Notas', type: 'text', wide: true },
      ],
      onSubmit: (v) => api(scoped(`/credit/${row.id}/settlements`), { method: 'POST', body: { ...v, register_cash: v.register_cash === 'true', notes: v.notes || null } }),
    });
    if (saved) { toast.success(`${k.done}.`); load(); }
  }

  async function history(row) {
    let items;
    try { ({ items } = await api(scoped(`/credit/${row.id}/settlements`))); } catch (err) { toast.error(err.message); return; }
    const dialog = h('dialog', { class: 'dialog dialog--form', 'aria-labelledby': 'st-title' },
      h('div', { class: 'dialog__body' }, h('h2', { class: 'dialog__title', id: 'st-title' }, `Abonos de ${row.third_party_name}`),
        items.length ? dataTable({ caption: 'Abonos', rows: items, columns: [
          { label: 'Fecha', cell: (s) => formatDate(s.settlement_date) }, { label: 'Monto', align: 'right', cell: (s) => money(s.amount) }, { label: 'Notas', cell: (s) => s.notes ?? (s.in_cash ? 'En flujo de caja' : '—') },
        ], actions: canWrite() && can('records.delete') ? () => [{ label: 'Eliminar', danger: true, onClick: async (s) => {
          if (!(await confirmDialog({ title: 'Eliminar abono', message: `Se eliminará el abono de ${money(s.amount)}${s.in_cash ? ' y su movimiento de caja' : ''}. El saldo volverá a quedar pendiente.`, confirmLabel: 'Eliminar', danger: true }))) return;
          try { await api(scoped(`/credit/${row.id}/settlements/${s.id}`), { method: 'DELETE' }); toast.success('Abono eliminado.'); dialog.close(); load(); } catch (err) { toast.error(err.message); }
        } }] : null }) : h('p', { class: 'note' }, 'Todavía no hay abonos.')),
      h('div', { class: 'dialog__actions' }, h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cerrar')));
    dialog.addEventListener('close', () => dialog.remove());
    document.body.append(dialog); dialog.showModal();
  }

  async function load() {
    body.replaceChildren(h('div', { class: 'skeleton skeleton--row' }), h('div', { class: 'skeleton skeleton--row' }));
    try {
      const k = KINDS[ui.kind];
      const d = await api(scoped('/credit', { kind: ui.kind, q: ui.q, settled: ui.settled, limit: LIMIT, offset: ui.offset, as_of: today() }), { signal });
      body.replaceChildren(
        totalsView([{ label: 'Pendiente', value: money(d.totals.balance) }, ...Object.entries(d.aging).map(([bucket, v]) => ({ label: `${bucket === '90+' ? 'Más de 90' : bucket} días`, value: money(v) }))]),
        d.items.length ? dataTable({ caption: k.tab, rows: d.items, columns: [
          { label: 'Fecha', cell: (r) => formatDate(r.transaction_date) }, { label: k.party, cell: (r) => h('span', {}, r.third_party_name, h('small', { class: 'cell-sub' }, r.ncf ?? 'Sin NCF')) },
          { label: 'Días', align: 'right', cell: (r) => h('span', { class: `badge ${r.age_days > 60 ? 'badge--danger' : r.age_days > 30 ? 'badge--warning' : ''}` }, String(r.age_days)) },
          { label: 'A crédito', align: 'right', cell: (r) => money(r.original) }, { label: 'Abonado', align: 'right', cell: (r) => money((Number(r.paid) + Number(r.credited)).toFixed(2)) },
          { label: 'Pendiente', align: 'right', cell: (r) => money(r.balance) },
        ], actions: (r) => [...(canWrite() && Number(r.balance) > 0 ? [{ label: ui.kind === 'receivable' ? 'Cobrar' : 'Pagar', onClick: pay }] : []), { label: 'Abonos', onClick: history }] })
          : emptyState({ icon: 'info', title: ui.q ? 'Sin resultados' : ui.settled ? 'No hay cuentas saldadas' : 'No hay nada pendiente', text: ui.q || ui.settled ? '' : k.empty }),
        d.total > LIMIT ? pagination({ total: d.total, limit: LIMIT, offset: ui.offset, onPage: (o) => { ui.offset = o; load(); } }) : '');
    } catch (err) {
      if (err.name === 'AbortError') return;
      body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, h('span', {}, err.message), h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
    }
  }
  load();
});
