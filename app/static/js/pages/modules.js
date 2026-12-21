import { h } from '../core/dom.js';
import { crudPage, totalsView } from '../components/crud.js';
import { money, formatDate, plain } from '../core/format.js';
import { state } from '../core/state.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { dataTable, pagination } from '../components/table.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';
import { CATEGORIES } from '../components/lines.js';

// ---------------------------------------------------------------- inventario
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const KINDS = { opening: 'Existencia inicial', purchase: 'Compra', sale: 'Venta', adjustment: 'Ajuste', waste: 'Merma', production_in: 'Producción (entrada)', production_out: 'Producción (consumo)' };
const signed = (v) => `${Number(v) < 0 ? '−' : '+'} ${plain(Math.abs(Number(v)), 3)}`;

/** Kardex: entradas y salidas de un artículo con su saldo. */
async function openKardex(row) {
  const body = h('div', { class: 'stack' });
  const dialog = h('dialog', { class: 'dialog dialog--form dialog--wide', 'aria-labelledby': 'kardex-title' },
    h('div', { class: 'dialog__body' }, h('h2', { class: 'dialog__title', id: 'kardex-title' }, `Kardex de ${row.name}`), body),
    h('div', { class: 'dialog__actions' }, h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cerrar')));
  dialog.addEventListener('close', () => dialog.remove());
  async function load(offset = 0) {
    try {
      const d = await api(scoped(`/inventory/${row.id}/movements`, { limit: 25, offset }));
      body.replaceChildren(
        totalsView([{ label: 'Existencia', value: `${plain(d.item.quantity, 3)} ${d.item.unit}` }, { label: 'Costo promedio', value: money(d.item.unit_cost) }, { label: 'Valor', value: money(d.item.subtotal) }]),
        d.items.length ? dataTable({ caption: `Movimientos de ${row.name}`, rows: d.items, columns: [
          { label: 'Fecha', cell: (m) => formatDate(m.movement_date) }, { label: 'Movimiento', cell: (m) => h('span', {}, KINDS[m.kind], m.notes ? h('small', { class: 'cell-sub' }, m.notes) : null) },
          { label: 'Cantidad', align: 'right', cell: (m) => signed(m.quantity) }, { label: 'Costo', align: 'right', cell: (m) => money(m.unit_cost) },
          { label: 'Importe', align: 'right', cell: (m) => money(m.total_cost) }, { label: 'Saldo', align: 'right', cell: (m) => plain(m.balance, 3) },
        ] }) : h('p', { class: 'note' }, 'Todavía no hay movimientos: aparecerán con la próxima compra, venta o ajuste.'),
        d.total > 25 ? pagination({ total: d.total, limit: 25, offset, onPage: load }) : '');
    } catch (err) { body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, err.message)); }
  }
  document.body.append(dialog); dialog.showModal();
  await load();
}

async function adjustStock(row, reload) {
  const saved = await openForm({
    title: `Ajuste o merma de ${row.name}`, description: `Existencia actual: ${plain(row.quantity, 3)} ${row.unit}. La merma se registra como pérdida del período; el ajuste solo corrige la cantidad.`,
    submitLabel: 'Registrar', values: { movement_date: today() },
    fields: [
      { name: 'kind', label: 'Qué pasó', type: 'select', options: [{ value: 'waste', label: 'Merma: vencido, roto o rechazado (sale)' }, { value: 'adjustment', label: 'Ajuste por conteo físico (+ o −)' }], default: 'waste', wide: true },
      { name: 'quantity', label: 'Cantidad', type: 'number', required: true, help: 'En un ajuste, usa el signo − para restar.' },
      { name: 'movement_date', label: 'Fecha', type: 'date', required: true },
      { name: 'notes', label: 'Motivo', type: 'text', wide: true },
    ],
    onSubmit: (v) => api(scoped(`/inventory/${row.id}/movements`), { method: 'POST', body: { ...v, notes: v.notes || null } }),
  });
  if (saved) { toast.success('Existencia actualizada.'); reload(); }
}

export const inventoryPage = crudPage({
  endpoint: '/inventory', title: 'Inventario', subtitle: 'Las compras suman existencia y las ventas la descuentan automáticamente, a costo promedio.',
  itemName: 'Artículo', masculine: true, addLabel: 'Nuevo artículo', searchPlaceholder: 'Buscar por código o nombre', archivable: true,
  emptyTitle: 'Todavía no hay artículos', emptyText: 'Registra una compra con sus artículos y aparecerán aquí solos, o crea el primero a mano.',
  editTitle: (r) => `Editar ${r.name}`,
  formHelp: 'El valor de cada artículo es existencia × costo promedio. Si cambias la existencia aquí, queda en el kardex como ajuste.',
  filters: [
    { name: 'category', label: 'Todas las clases', options: CATEGORIES },
    { name: 'low', label: 'Cualquier existencia', options: [{ value: 'true', label: 'Solo existencia baja' }] },
  ],
  extraActions: (row, { reload }) => [
    { label: 'Kardex', readOnly: true, onClick: () => openKardex(row) },
    ...(row.archived_at ? [] : [{ label: 'Ajustar', onClick: () => adjustStock(row, reload) }]),
  ],
  columns: [
    { label: 'Código', cell: (r) => r.code },
    { label: 'Artículo', cell: (r) => h('span', {}, r.name, h('small', { class: 'cell-sub' }, CATEGORIES.find((c) => c.value === r.category)?.label ?? '')) },
    { label: 'Existencia', align: 'right', cell: (r) => h('span', {}, `${plain(r.quantity, 3)} ${r.unit}`, r.low_stock ? h('span', { class: 'badge badge--warning badge--inline' }, icon('triangle-alert', { size: 12 }), 'Baja') : null) },
    { label: 'Costo promedio', align: 'right', cell: (r) => money(r.unit_cost) },
    { label: 'Precio de venta', align: 'right', cell: (r) => money(r.sale_price) },
    { label: 'Subtotal', align: 'right', cell: (r) => money(r.subtotal) },
  ],
  fields: [
    { name: 'name', label: 'Artículo', type: 'text', required: true },
    { name: 'code', label: 'Código', type: 'text', help: 'Vacío = se asigna el siguiente libre.' },
    { name: 'category', label: 'Clase', type: 'select', options: CATEGORIES, default: 'merchandise' },
    { name: 'unit', label: 'Unidad', type: 'text', default: 'unidad', help: 'unidad, lb, kg, saco, galón…' },
    { name: 'quantity', label: 'Existencia', type: 'number', default: '0' },
    { name: 'min_stock', label: 'Existencia mínima', type: 'number', default: '0', help: 'Avisa cuando llegue a esta cantidad.' },
    { name: 'unit_cost', label: 'Costo unitario', type: 'cost', default: '0.00' },
    { name: 'sale_price', label: 'Precio de venta', type: 'money', default: '0.00' },
  ],
  fromRow: (r) => ({ code: r.code, name: r.name, category: r.category, unit: r.unit, min_stock: r.min_stock, quantity: r.quantity, unit_cost: r.unit_cost, sale_price: r.sale_price }),
  totals: (d) => [{ label: 'Artículos', value: String(d.totals.count) }, { label: 'Valor total del inventario', value: money(d.totals.inventory_value) },
    ...(d.totals.low_stock ? [{ label: 'Con existencia baja', value: String(d.totals.low_stock) }] : [])],
});

// ---------------------------------------------------------------- activos fijos
export const assetsPage = crudPage({
  endpoint: '/assets', title: 'Activos fijos', itemName: 'Activo', masculine: true, addLabel: 'Nuevo activo',
  subtitle: 'Depreciación contable en línea recta, calculada por meses completos hasta la fecha de corte del período.',
  usesPeriod: true, searchPlaceholder: 'Buscar por nombre', archivable: true,
  listParams: () => ({ as_of: state.period.to ?? undefined }),
  emptyTitle: 'Todavía no hay activos fijos', emptyText: 'Registra un activo con su costo, fecha de adquisición y vida útil.',
  editTitle: (r) => `Editar ${r.name}`,
  formHelp: 'Método de depreciación: línea recta (el único disponible por ahora). No equivale a la depreciación fiscal por categorías.',
  columns: [
    { label: 'Activo', cell: (r) => r.name },
    { label: 'Adquisición', cell: (r) => formatDate(r.acquisition_date) },
    { label: 'Costo', align: 'right', cell: (r) => money(r.cost) },
    { label: 'Vida útil (años)', align: 'right', cell: (r) => plain(r.useful_life_years) },
    { label: 'Dep. mensual', align: 'right', cell: (r) => money(r.monthly_depreciation) },
    { label: 'Dep. acumulada', align: 'right', cell: (r) => money(r.accumulated_depreciation) },
    { label: 'Valor en libros', align: 'right', cell: (r) => h('span', {}, money(r.book_value), r.fully_depreciated ? h('span', { class: 'badge badge--inline' }, 'Depreciado') : null) },
  ],
  fields: [
    { name: 'name', label: 'Activo', type: 'text', required: true, wide: true },
    { name: 'acquisition_date', label: 'Fecha de adquisición', type: 'date', required: true },
    { name: 'cost', label: 'Costo', type: 'money', required: true },
    { name: 'useful_life_years', label: 'Vida útil (años)', type: 'number', required: true },
    { name: 'residual_value', label: 'Valor residual', type: 'money', default: '0.00' },
    { name: 'account_code', label: 'Cuenta contable', type: 'account', nullable: true, groups: ['asset'], help: 'Opcional. Por ejemplo 1.2.03, maquinaria.' },
  ],
  fromRow: (r) => ({ name: r.name, acquisition_date: r.acquisition_date, cost: r.cost, useful_life_years: r.useful_life_years, residual_value: r.residual_value, account_code: r.account_code }),
  header: (d) => h('p', { class: 'note' }, `Valores calculados al ${formatDate(d.as_of)}.`),
  totals: (d) => [
    { label: 'Activos', value: String(d.totals.count) }, { label: 'Costo total', value: money(d.totals.cost) },
    { label: 'Depreciación acumulada', value: money(d.totals.accumulated_depreciation) }, { label: 'Valor en libros', value: money(d.totals.book_value) },
  ],
});

// ---------------------------------------------------------------- pasivos y patrimonio
function conceptPage({ endpoint, title, subtitle, item, masculine, add, emptyText, group }) {
  return crudPage({
    endpoint, title, subtitle, itemName: item, masculine, addLabel: add, searchPlaceholder: 'Buscar por concepto',
    emptyTitle: `Todavía no hay ${title.toLowerCase()}`, emptyText, editTitle: (r) => `Editar ${r.concept}`,
    columns: [
      { label: 'Concepto', cell: (r) => r.concept },
      { label: 'Fecha', cell: (r) => formatDate(r.effective_date) },
      { label: 'Monto', align: 'right', cell: (r) => money(r.amount) },
      { label: 'Notas', cell: (r) => r.notes ?? '—' },
    ],
    fields: [
      { name: 'concept', label: 'Concepto', type: 'text', required: true, wide: true },
      { name: 'amount', label: 'Monto', type: 'money', required: true, allowNegative: true },
      { name: 'account_code', label: 'Cuenta contable', type: 'account', nullable: true, groups: [group], help: 'Opcional.' },
      { name: 'effective_date', label: 'Fecha', type: 'date', nullable: true, help: 'Opcional. Sin fecha, la partida cuenta en cualquier fecha de corte.' },
      { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
    ],
    fromRow: (r) => ({ concept: r.concept, amount: r.amount, effective_date: r.effective_date, account_code: r.account_code, notes: r.notes }),
    totals: (d) => [{ label: 'Partidas', value: String(d.totals.count) }, { label: 'Total', value: money(d.totals.amount) }],
  });
}
export const liabilitiesPage = conceptPage({ group: 'liability', endpoint: '/liabilities', title: 'Pasivos', subtitle: 'Obligaciones y deudas del cliente.', item: 'Pasivo', masculine: true, add: 'Agregar pasivo', emptyText: 'Registra una obligación o deuda del cliente.' });
export const equityPage = conceptPage({ group: 'equity', endpoint: '/equity', title: 'Patrimonio', subtitle: 'Partidas de patrimonio del cliente.', item: 'Partida', masculine: false, add: 'Agregar partida', emptyText: 'Registra una partida de patrimonio, como el capital inicial.' });

// ---------------------------------------------------------------- flujo de caja
const DIRECTIONS = { inflow: 'Entrada', outflow: 'Salida' };
export const cashflowPage = crudPage({
  endpoint: '/cash-movements', title: 'Flujo de caja', itemName: 'Movimiento', masculine: true, addLabel: 'Registrar movimiento',
  subtitle: 'Entradas y salidas de efectivo REGISTRADAS. No se generan movimientos a partir de ventas, compras ni del balance.',
  usesPeriod: true, searchPlaceholder: 'Buscar por descripción o categoría', filtersFromData: true,
  emptyTitle: 'No hay movimientos en este período', emptyText: 'Registra las entradas y salidas de efectivo para ver el saldo.',
  editTitle: (r) => `Editar movimiento del ${formatDate(r.movement_date)}`,
  filters: [
    { name: 'direction', label: 'Entradas y salidas', options: [{ value: 'inflow', label: 'Solo entradas' }, { value: 'outflow', label: 'Solo salidas' }] },
    { name: 'category', label: 'Todas las categorías', options: (d) => d?.categories ?? [] },
  ],
  columns: [
    { label: 'Fecha', cell: (r) => formatDate(r.movement_date) },
    { label: 'Tipo', cell: (r) => DIRECTIONS[r.direction] },
    { label: 'Categoría', cell: (r) => r.category },
    { label: 'Descripción', cell: (r) => r.description },
    { label: 'Monto', align: 'right', cell: (r) => `${r.direction === 'outflow' ? '−' : '+'} ${money(r.amount)}` },
  ],
  fields: [
    { name: 'movement_date', label: 'Fecha', type: 'date', required: true },
    { name: 'direction', label: 'Tipo', type: 'select', required: true, options: [{ value: 'inflow', label: 'Entrada' }, { value: 'outflow', label: 'Salida' }], default: 'inflow' },
    { name: 'category', label: 'Categoría', type: 'text', required: true },
    { name: 'amount', label: 'Monto', type: 'money', required: true, help: 'Siempre positivo: el tipo indica si entra o sale.' },
    { name: 'description', label: 'Descripción', type: 'text', required: true, wide: true },
  ],
  fromRow: (r) => ({ movement_date: r.movement_date, direction: r.direction, category: r.category, amount: r.amount, description: r.description }),
  header: (d) => h('div', {},
    h('p', { class: 'note' }, 'Movimientos registrados. El resumen depende solo del período, no de los demás filtros.'),
    totalsView([
      { label: 'Saldo inicial', value: money(d.summary.opening_balance) }, { label: 'Entradas', value: money(d.summary.inflows) },
      { label: 'Salidas', value: money(d.summary.outflows) }, { label: 'Saldo final', value: money(d.summary.closing_balance) },
    ]),
    h('details', { class: 'reference' }, h('summary', {}, 'Referencia devengada (NO es caja)'),
      h('p', { class: 'note' }, 'Totales facturados en el período, según ventas, compras y gastos registrados. No son cobros ni pagos.'),
      totalsView([
        { label: 'Ventas facturadas', value: money(d.accrual_reference.sale) }, { label: 'Compras facturadas', value: money(d.accrual_reference.purchase) },
        { label: 'Gastos facturados', value: money(d.accrual_reference.expense) },
      ]))),
});
