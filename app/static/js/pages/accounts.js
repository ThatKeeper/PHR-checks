import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { money } from '../core/format.js';
import { canWrite } from '../core/state.js';
import { crudPage } from '../components/crud.js';
import { loadAccounts } from '../components/accountPicker.js';
import { toast } from '../components/toast.js';

const GROUPS = [
  { value: 'asset', label: 'Activos' }, { value: 'liability', label: 'Pasivos' }, { value: 'equity', label: 'Patrimonio' }, { value: 'income', label: 'Ingresos' },
  { value: 'production', label: 'Costos de producción' }, { value: 'cost', label: 'Costo de ventas' }, { value: 'expense', label: 'Gastos' },
];
const NATURES = { debit: 'Deudora', credit: 'Acreedora', both: 'Acreedora / Deudora' };
const label = (a) => h('span', { class: `account account--l${Math.min(a.level, 4)}` }, a.name);

async function loadTemplate(reload) {
  try {
    const { added } = await api(scoped('/accounts/template/food'), { method: 'POST' });
    toast.success(added ? `Se añadieron ${added} cuentas de manufactura de alimentos.` : 'El catálogo ya tenía todas las cuentas de la plantilla.');
    loadAccounts({ fresh: true }).catch(() => {});
    reload();
  } catch (err) { toast.error(err.message); }
}

/** Cuánto hay en cada cuenta en el período, calculado de los registros. */
function summaryPanel({ reload, signal }) {
  const body = h('div', { class: 'card__body stack' });
  const box = h('details', { class: 'card summary-card' }, h('summary', { class: 'card__header' }, h('div', {}, h('h2', {}, 'Resumen por cuenta'), h('p', {}, 'Cuánto hay en cada cuenta según ventas, compras, gastos, inventario y producción.'))), body);
  const view = async () => {
    body.replaceChildren(h('div', { class: 'skeleton skeleton--row' }));
    try {
      const d = await api(scoped('/accounts/summary', withPeriod()), { signal });
      const rows = d.items.filter((a) => Number(a.amount) !== 0);
      const line = (code, name, amount, strong) => h('tr', { class: strong ? 'is-group' : '' }, h('th', { scope: 'row', class: 'table__primary' }, code), h('td', {}, name), h('td', { class: `is-num tabular${Number(amount) < 0 ? ' is-neg' : ''}` }, money(amount)));
      body.replaceChildren(
        rows.length || d.unassigned.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('caption', { class: 'sr-only' }, 'Resumen por cuenta'),
          h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Cuenta'), h('th', { scope: 'col' }, 'Nombre'), h('th', { scope: 'col', class: 'is-num' }, 'Importe'))),
          h('tbody', {}, rows.map((a) => line(a.code, label(a), a.amount, a.level <= 2)), d.unassigned.map((u) => line('—', u.label, u.amount, false)))))
          : h('p', { class: 'note' }, 'Todavía no hay importes en este período.'),
        h('ul', { class: 'notes' }, d.notes.map((n) => h('li', {}, n))));
    } catch (err) { if (err.name !== 'AbortError') body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, err.message)); }
  };
  box.addEventListener('toggle', () => { if (box.open) view(); });
  return box;
}

export const accountsPage = crudPage({
  endpoint: '/accounts', title: 'Catálogo de cuentas', itemName: 'Cuenta', masculine: false, addLabel: 'Nueva cuenta', usesPeriod: true,
  subtitle: 'Cuentas contables del cliente activo. Asígnalas a ventas, compras, gastos, activos, pasivos y patrimonio.',
  searchPlaceholder: 'Buscar por código, nombre o uso', emptyTitle: 'Todavía no hay cuentas',
  emptyText: 'Carga la plantilla de manufactura de alimentos (54 cuentas) con el botón de arriba o crea las tuyas.',
  top: summaryPanel,
  toolbarExtra: ({ reload }) => (canWrite() ? h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => loadTemplate(reload) }, icon('download', { size: 18 }), 'Plantilla manufactura de alimentos') : null),
  editTitle: (r) => `Editar ${r.code}`,
  columns: [
    { label: 'Código', cell: (r) => r.code },
    { label: 'Cuenta', cell: (r) => h('span', {}, label(r), r.usage ? h('small', { class: 'cell-sub' }, r.usage) : null) },
    { label: 'Grupo', cell: (r) => r.group_label },
    { label: 'Naturaleza', cell: (r) => NATURES[r.nature] },
    { label: 'Estado', cell: (r) => h('span', { class: `badge ${r.is_active ? 'badge--success' : ''}` }, r.is_active ? 'Activa' : 'Inactiva') },
  ],
  fields: [
    { name: 'code', label: 'Código', type: 'text', required: true, placeholder: '7.1.05', help: 'El nivel sale de los puntos: 7.1.05 cuelga de 7.1. No se puede cambiar después.' },
    { name: 'name', label: 'Nombre', type: 'text', required: true },
    { name: 'group_key', label: 'Grupo', type: 'select', options: GROUPS, default: 'expense' },
    { name: 'nature', label: 'Naturaleza', type: 'select', options: Object.entries(NATURES).map(([value, text]) => ({ value, label: text })), default: 'debit' },
    { name: 'is_active', label: 'Estado', type: 'select', options: [{ value: 'true', label: 'Activa' }, { value: 'false', label: 'Inactiva (no se ofrece al registrar)' }], default: 'true' },
    { name: 'usage', label: 'Para qué se usa', type: 'textarea', nullable: true, wide: true },
  ],
  fromRow: (r) => ({ code: r.code, name: r.name, group_key: r.group_key, nature: r.nature, is_active: String(r.is_active), usage: r.usage }),
  prepare: (controls, { editing }) => { if (editing) controls.find((c) => c.field.name === 'code').control.input.readOnly = true; },
  toBody: (body, editing) => { const out = { ...body, is_active: body.is_active === 'true' }; if (editing) delete out.code; return out; },
  onChanged: () => { loadAccounts({ fresh: true }).catch(() => {}); },
  deleteText: (r) => `Se eliminará la cuenta ${r.code} ${r.name}. Si tiene registros o subcuentas no se podrá: desactívala.`,
});
