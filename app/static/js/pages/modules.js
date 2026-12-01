import { h } from '../core/dom.js';
import { crudPage, totalsView } from '../components/crud.js';
import { money, formatDate, plain } from '../core/format.js';
import { state } from '../core/state.js';

// ---------------------------------------------------------------- inventario
export const inventoryPage = crudPage({
  endpoint: '/inventory', title: 'Inventario', subtitle: 'Artículos, existencias y valor del inventario.',
  itemName: 'Artículo', masculine: true, addLabel: 'Nuevo artículo', searchPlaceholder: 'Buscar por código o nombre', archivable: true,
  emptyTitle: 'Todavía no hay artículos', emptyText: 'Registra el primer artículo del inventario. El inventario no se descuenta automáticamente por las ventas.',
  editTitle: (r) => `Editar ${r.name}`,
  formHelp: 'El valor de cada artículo es existencia × costo unitario.',
  columns: [
    { label: 'Código', cell: (r) => r.code },
    { label: 'Artículo', cell: (r) => r.name },
    { label: 'Existencia', align: 'right', cell: (r) => plain(r.quantity, 3) },
    { label: 'Costo unitario', align: 'right', cell: (r) => money(r.unit_cost) },
    { label: 'Precio de venta', align: 'right', cell: (r) => money(r.sale_price) },
    { label: 'Subtotal', align: 'right', cell: (r) => money(r.subtotal) },
  ],
  fields: [
    { name: 'code', label: 'Código', type: 'text', required: true, help: 'Único entre los artículos activos del cliente.' },
    { name: 'name', label: 'Artículo', type: 'text', required: true },
    { name: 'quantity', label: 'Existencia', type: 'number', default: '0' },
    { name: 'unit_cost', label: 'Costo unitario', type: 'money', default: '0.00' },
    { name: 'sale_price', label: 'Precio de venta', type: 'money', default: '0.00' },
  ],
  fromRow: (r) => ({ code: r.code, name: r.name, quantity: r.quantity, unit_cost: r.unit_cost, sale_price: r.sale_price }),
  totals: (d) => [{ label: 'Artículos', value: String(d.totals.count) }, { label: 'Valor total del inventario', value: money(d.totals.inventory_value) }],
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
  ],
  fromRow: (r) => ({ name: r.name, acquisition_date: r.acquisition_date, cost: r.cost, useful_life_years: r.useful_life_years, residual_value: r.residual_value }),
  header: (d) => h('p', { class: 'note' }, `Valores calculados al ${formatDate(d.as_of)}.`),
  totals: (d) => [
    { label: 'Activos', value: String(d.totals.count) }, { label: 'Costo total', value: money(d.totals.cost) },
    { label: 'Depreciación acumulada', value: money(d.totals.accumulated_depreciation) }, { label: 'Valor en libros', value: money(d.totals.book_value) },
  ],
});

// ---------------------------------------------------------------- pasivos y patrimonio
function conceptPage({ endpoint, title, subtitle, item, masculine, add, emptyText }) {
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
      { name: 'effective_date', label: 'Fecha', type: 'date', nullable: true, help: 'Opcional. Sin fecha, la partida cuenta en cualquier fecha de corte.' },
      { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
    ],
    fromRow: (r) => ({ concept: r.concept, amount: r.amount, effective_date: r.effective_date, notes: r.notes }),
    totals: (d) => [{ label: 'Partidas', value: String(d.totals.count) }, { label: 'Total', value: money(d.totals.amount) }],
  });
}
export const liabilitiesPage = conceptPage({ endpoint: '/liabilities', title: 'Pasivos', subtitle: 'Obligaciones y deudas del cliente.', item: 'Pasivo', masculine: true, add: 'Agregar pasivo', emptyText: 'Registra una obligación o deuda del cliente.' });
export const equityPage = conceptPage({ endpoint: '/equity', title: 'Patrimonio', subtitle: 'Partidas de patrimonio del cliente.', item: 'Partida', masculine: false, add: 'Agregar partida', emptyText: 'Registra una partida de patrimonio, como el capital inicial.' });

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
