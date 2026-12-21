import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { state } from '../core/state.js';
import { money, formatDate, formatDateTime, plain } from '../core/format.js';
import { periodControl } from '../components/toolbar.js';
import { withClient } from '../components/guard.js';
import { emptyState } from '../components/empty.js';
import { barChart, lineChart, donutChart, chartCard, categoryLabel } from '../components/charts.js';

const num = (v) => (v === null || v === undefined ? null : Number(v));
const pct = (v) => {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  return `${n < 0 ? '−' : ''}${new Intl.NumberFormat('es-DO', { maximumFractionDigits: 1 }).format(Math.abs(n))} %`; // el signo se escribe
};
const MONTHS_LONG = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

const VERBS = { create: 'Creó', update: 'Modificó', archive: 'Archivó', delete: 'Eliminó', export: 'Exportó', login: 'Inició sesión', logout: 'Cerró sesión', download: 'Descargó', import: 'Importó' };
const NOUNS = {
  transaction: 'una transacción', inventory_item: 'un artículo de inventario', fixed_asset: 'un activo fijo', liability: 'un pasivo',
  equity_entry: 'una partida de patrimonio', cash_movement: 'un movimiento de caja', quotation: 'una cotización', client: 'el cliente',
  production_order: 'un lote de producción', settlement: 'un abono', account: 'el catálogo de cuentas', transaction_lines: 'los artículos de una factura',
  tax_export: 'un archivo 606/607', document: 'un documento',
};
const DOC_STATUS = { pending: 'Pendiente', classified: 'Clasificado', needs_review: 'Requiere revisión' };

// --------------------------------------------------------------------------- KPI
function delta(kpi, goodWhenUp) {
  if (kpi.change === null || kpi.change === undefined) return h('span', { class: 'delta delta--none' }, kpi.previous === null ? 'Sin comparación' : 'Sin base de comparación');
  const n = Number(kpi.change);
  if (n === 0) return h('span', { class: 'delta delta--neutral' }, 'Sin cambios vs. período anterior');
  const up = n > 0;
  const tone = goodWhenUp === null ? 'neutral' : (up === goodWhenUp ? 'good' : 'bad');
  const unit = kpi.change_kind === 'pts' ? 'pts' : '%';
  return h('span', { class: `delta delta--${tone}` },
    h('span', { 'aria-hidden': 'true' }, up ? '▲' : '▼'),
    `${up ? 'Aumentó' : 'Disminuyó'} ${new Intl.NumberFormat('es-DO', { maximumFractionDigits: 1 }).format(Math.abs(n))} ${unit}`,
    h('span', { class: 'delta__ref' }, ' vs. anterior'));
}

const REDUCED = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Cuenta animada desde 0 hasta el valor (solo presentación: al terminar se muestra el texto exacto del servidor). */
function countUp(node, target, format, finalText) {
  if (!Number.isFinite(target) || target === 0 || REDUCED()) { node.textContent = finalText; return; }
  const dur = 900;
  const t0 = performance.now();
  const step = (now) => {
    const p = Math.min(1, (now - t0) / dur);
    const eased = 1 - (1 - p) ** 4;
    node.textContent = p < 1 ? format(target * eased) : finalText;
    if (p < 1 && node.isConnected) requestAnimationFrame(step);
  };
  node.textContent = format(0);
  requestAnimationFrame(step);
}

function kpiCard({ label, value, raw = null, format = null, kpi, goodWhenUp = null, extra = null, icon: iconName = 'info', tone = 'blue' }) {
  const amount = h('span', { class: 'kpi__amount' }, value);
  if (raw !== null && format) requestAnimationFrame(() => countUp(amount, Number(raw), format, value));
  const negative = raw !== null && Number(raw) < 0;
  return h('div', { class: `kpi kpi--${tone}${negative ? ' kpi--neg' : ''}` },
    h('div', { class: 'kpi__top' },
      h('p', { class: 'kpi__label' }, label),
      h('span', { class: 'kpi__icon', 'aria-hidden': 'true' }, icon(iconName, { size: 16 }))),
    h('p', { class: 'kpi__value tabular' }, amount, extra),
    delta(kpi, goodWhenUp));
}

const moneyNum = (n) => money(n.toFixed(2));
const pctNum = (n) => pct(n.toFixed(1));

function kpiRow(d) {
  const k = d.kpis;
  const itbis = Number(k.itbis_balance.value);
  return h('div', { class: 'kpis', role: 'list', 'aria-label': 'Indicadores principales' }, [
    kpiCard({ label: 'Ventas', value: money(k.sales.value), raw: k.sales.value, format: moneyNum, kpi: k.sales, goodWhenUp: true, icon: 'trending-up', tone: 'green' }),
    kpiCard({ label: 'Compras', value: money(k.purchases.value), raw: k.purchases.value, format: moneyNum, kpi: k.purchases, goodWhenUp: false, icon: 'shopping-cart', tone: 'blue' }),
    kpiCard({ label: 'Gastos', value: money(k.expenses.value), raw: k.expenses.value, format: moneyNum, kpi: k.expenses, goodWhenUp: false, icon: 'credit-card', tone: 'amber' }),
    kpiCard({ label: 'Utilidad', value: money(k.profit.value), raw: k.profit.value, format: moneyNum, kpi: k.profit, goodWhenUp: true, icon: 'coins', tone: 'violet',
      extra: Number(k.profit.value) < 0 ? h('span', { class: 'badge badge--inline badge--loss' }, 'Pérdida') : null }),
    kpiCard({ label: 'Margen', value: pct(k.margin_pct.value), raw: k.margin_pct.value, format: pctNum, kpi: k.margin_pct, goodWhenUp: true, icon: 'percent', tone: 'cyan' }),
    kpiCard({ label: itbis < 0 ? 'Saldo a favor de ITBIS' : 'ITBIS por pagar', value: money(Math.abs(itbis).toString()), raw: Math.abs(itbis), format: moneyNum, kpi: k.itbis_balance, icon: 'receipt', tone: 'rose' }),
    kpiCard({ label: 'Saldo de caja', value: money(k.cash_balance.value), raw: k.cash_balance.value, format: moneyNum, kpi: k.cash_balance, goodWhenUp: true, icon: 'wallet', tone: 'green' }),
    kpiCard({ label: 'Inventario', value: money(k.inventory_value.value), raw: k.inventory_value.value, format: moneyNum, kpi: k.inventory_value, icon: 'package', tone: 'blue' }),
  ].map((c) => h('div', { role: 'listitem', class: 'kpis__cell' }, c)));
}

// --------------------------------------------------------------------------- gráficos
const labelsOf = (d) => d.keys.map((k, i) => categoryLabel(k, i));
const longLabel = (key) => (key.includes('-') ? `${MONTHS_LONG[Number(key.slice(5)) - 1]} ${key.slice(0, 4)}` : key);
const periodText = (d) => `${formatDate(d.period.date_from)} – ${formatDate(d.period.date_to)}`;
const unit = (d) => (d.period.granularity === 'month' ? 'mes' : 'año');
const allZero = (...lists) => lists.every((l) => l.every((v) => !v));

function salesPurchasesExpenses(d) {
  const S = d.monthly.map((m) => num(m.sales)); const P = d.monthly.map((m) => num(m.purchases)); const E = d.monthly.map((m) => num(m.expenses));
  const series = [{ name: 'Ventas', cls: 'ser--sales', values: S }, { name: 'Compras', cls: 'ser--purchases', values: P }, { name: 'Gastos', cls: 'ser--expenses', values: E }];
  return chartCard({
    title: `Ventas, compras y gastos por ${unit(d)}`, subtitle: periodText(d), legend: series, empty: allZero(S, P, E),
    body: barChart({ labels: labelsOf(d), series, description: `Gráfico de barras de ventas, compras y gastos por ${unit(d)}. Los datos están en la tabla siguiente.`,
      tooltip: (i) => ({ title: longLabel(d.keys[i]), rows: series.map((x) => ({ cls: x.cls, text: `${x.name}: ${money(x.values[i])}` })) }) }),
    table: { columns: ['Período', 'Ventas', 'Compras', 'Gastos'], rows: d.monthly.map((m) => [longLabel(m.key), money(m.sales), money(m.purchases), money(m.expenses)]) },
  });
}

function profitChart(d) {
  const U = d.monthly.map((m) => num(m.profit));
  const series = [{ name: 'Utilidad', cls: 'ser--profit', values: U, area: true }];
  return chartCard({
    title: `Utilidad y margen por ${unit(d)}`, subtitle: 'Incluye la depreciación del período', legend: series, empty: allZero(U),
    body: lineChart({ labels: labelsOf(d), series, description: `Gráfico de líneas de la utilidad por ${unit(d)}. Los datos están en la tabla siguiente.`,
      tooltip: (i) => ({ title: longLabel(d.keys[i]), rows: [{ cls: 'ser--profit', text: `Utilidad: ${money(U[i])}` }, { text: `Margen: ${d.monthly[i].margin_pct === null ? 'sin ventas' : pct(d.monthly[i].margin_pct)}` }] }) }),
    table: { columns: ['Período', 'Utilidad', 'Margen'], rows: d.monthly.map((m) => [longLabel(m.key), money(m.profit), m.margin_pct === null ? '—' : pct(m.margin_pct)]) },
  });
}

function cashChart(d) {
  const I = d.cash.map((c) => num(c.inflows)); const O = d.cash.map((c) => num(c.outflows));
  const series = [{ name: 'Entradas', cls: 'ser--inflow', values: I }, { name: 'Salidas', cls: 'ser--outflow', values: O }];
  return chartCard({
    title: `Flujo de caja por ${unit(d)}`, subtitle: 'Solo movimientos registrados', legend: series, empty: allZero(I, O),
    emptyText: 'No hay movimientos de caja registrados en este período.',
    body: barChart({ labels: labelsOf(d), series, description: `Gráfico de barras de entradas y salidas de caja por ${unit(d)}. Los datos están en la tabla siguiente.`,
      tooltip: (i) => ({ title: longLabel(d.keys[i]), rows: [...series.map((x) => ({ cls: x.cls, text: `${x.name}: ${money(x.values[i])}` })), { text: `Saldo final: ${money(d.cash[i].closing_balance)}` }] }) }),
    table: { columns: ['Período', 'Entradas', 'Salidas', 'Saldo final'], rows: d.cash.map((c) => [longLabel(c.key), money(c.inflows), money(c.outflows), money(c.closing_balance)]) },
  });
}

function itbisChart(d) {
  const B = d.monthly.map((m) => num(m.itbis_billed)); const A = d.monthly.map((m) => num(m.itbis_advanced));
  const series = [{ name: 'ITBIS facturado', cls: 'ser--billed', values: B }, { name: 'ITBIS adelantado', cls: 'ser--advanced', values: A }];
  return chartCard({
    title: `ITBIS facturado y adelantado por ${unit(d)}`, subtitle: periodText(d), legend: series, empty: allZero(B, A),
    body: barChart({ labels: labelsOf(d), series, description: `Gráfico de barras del ITBIS facturado y adelantado por ${unit(d)}. Los datos están en la tabla siguiente.`,
      tooltip: (i) => ({ title: longLabel(d.keys[i]), rows: series.map((x) => ({ cls: x.cls, text: `${x.name}: ${money(x.values[i])}` })) }) }),
    table: { columns: ['Período', 'Facturado', 'Adelantado'], rows: d.monthly.map((m) => [longLabel(m.key), money(m.itbis_billed), money(m.itbis_advanced)]) },
  });
}

function expenseDonut(d) {
  const items = d.expense_distribution.map((x, i) => ({ name: x.name, value: Number(x.amount), cls: `ser--p${i}` }));
  const total = items.reduce((a, b) => a + b.value, 0);
  return chartCard({
    title: 'Distribución de gastos', subtitle: 'Por proveedor o beneficiario (los gastos no tienen categoría)', empty: !items.length,
    emptyText: 'No hay gastos registrados en este período.',
    body: h('div', { class: 'donut' },
      donutChart({ items, total: money(total.toString()), centerLabel: 'Total gastos', description: 'Gráfico circular de gastos por proveedor. Los datos están en la tabla siguiente.',
        tooltip: (i) => ({ title: items[i].name, rows: [{ cls: items[i].cls, text: `${money(items[i].value.toString())} · ${pct(items[i].value / total * 100)}` }] }) }),
      h('ul', { class: 'chart__legend chart__legend--col' }, items.map((it) => h('li', {}, h('span', { class: `chart__swatch ${it.cls}`, 'aria-hidden': 'true' }), `${it.name} — ${pct(it.value / total * 100)}`)))),
    table: { columns: ['Proveedor o beneficiario', 'Monto', 'Porcentaje'], rows: items.map((it) => [it.name, money(it.value.toString()), pct(it.value / total * 100)]) },
  });
}

function topCustomers(d) {
  const top = Math.max(...d.top_customers.map((c) => Number(c.amount)), 1);
  return chartCard({
    title: 'Los 10 clientes que más compran', subtitle: `${periodText(d)} · ventas sin ITBIS, menos notas de crédito`, wide: true,
    empty: !d.top_customers.length, emptyText: 'No hay ventas a clientes identificados en este período.',
    body: h('ol', { class: 'ranking' }, d.top_customers.map((c, i) => {
      const bar = h('span', { class: 'ranking__bar', 'aria-hidden': 'true' });
      bar.style.width = `${Math.max(1, (Number(c.amount) / top) * 100)}%`;
      return h('li', { class: 'ranking__row' }, h('span', { class: 'ranking__n tabular', 'aria-hidden': 'true' }, String(i + 1)),
        h('div', { class: 'ranking__who' }, h('span', { class: 'ranking__name' }, c.name),
          h('small', { class: 'cell-sub' }, [c.rnc ? `RNC ${c.rnc}` : 'Sin RNC', `${c.invoices} ${c.invoices === 1 ? 'factura' : 'facturas'}`, c.share_pct === null ? null : `${pct(c.share_pct)} de las ventas`].filter(Boolean).join(' · ')),
          h('span', { class: 'ranking__track' }, bar)),
        h('strong', { class: 'ranking__amount tabular' }, money(c.amount)));
    })),
  });
}

function yearComparison(d) {
  const yc = d.year_comparison;
  const metrics = { sales: 'Ventas', purchases: 'Compras', expenses: 'Gastos' };
  let metric = 'sales';
  const holder = h('div', {});
  const select = h('select', { class: 'select select--inline', 'aria-label': 'Métrica a comparar', onchange: (e) => { metric = e.target.value; paint(); } },
    Object.entries(metrics).map(([v, l]) => h('option', { value: v }, l)));
  const labels = MONTHS_LONG.map((m) => ({ main: m, sub: '' }));
  function paint() {
    const cur = yc[metric].current.map(num); const prev = yc[metric].previous.map(num);
    const series = [{ name: String(yc.year), cls: 'ser--cur', values: cur }, { name: String(yc.previous_year), cls: 'ser--prev', values: prev }];
    holder.replaceChildren(chartCard({
      title: `Comparación anual de ${metrics[metric].toLowerCase()}`, subtitle: `${yc.year} frente a ${yc.previous_year}`, legend: series, empty: allZero(cur, prev),
      actions: select,
      body: barChart({ labels, series, description: `Gráfico de barras comparando ${metrics[metric].toLowerCase()} de ${yc.year} y ${yc.previous_year} por mes. Los datos están en la tabla siguiente.`,
        tooltip: (i) => ({ title: MONTHS_LONG[i], rows: series.map((x) => ({ cls: x.cls, text: `${x.name}: ${money(x.values[i])}` })) }) }),
      table: { columns: ['Mes', String(yc.year), String(yc.previous_year)], rows: MONTHS_LONG.map((m, i) => [m, money(cur[i]), money(prev[i])]) },
    }));
  }
  paint();
  return holder;
}

// --------------------------------------------------------------------------- tabla de comparación, alertas, actividad
function comparisonTable(d) {
  const k = d.kpis;
  const prev = d.previous_period;
  const rows = [
    ['Ventas', k.sales], ['Compras', k.purchases], ['Gastos', k.expenses], ['Utilidad', k.profit], ['Margen', k.margin_pct],
    ['ITBIS neto (facturado − adelantado)', k.itbis_balance], ['Saldo de caja al cierre', k.cash_balance],
  ];
  const fmt = (label, v) => (v === null || v === undefined ? '—' : label === 'Margen' ? pct(v) : money(v));
  const change = (kpi) => (kpi.change === null ? '—' : `${Number(kpi.change) > 0 ? '+' : Number(kpi.change) < 0 ? '−' : ''}${plain(Math.abs(Number(kpi.change)), 1)} ${kpi.change_kind === 'pts' ? 'pts' : '%'}`);
  return chartCard({
    title: 'Período actual frente al anterior', subtitle: prev ? `${periodText(d)} frente a ${formatDate(prev.date_from)} – ${formatDate(prev.date_to)}` : 'No hay un período anterior comparable',
    wide: true, empty: !prev, emptyText: 'Elige un período con fechas de inicio y fin para compararlo con el anterior.',
    body: h('div', { class: 'table-wrap', role: 'region', tabindex: '0', 'aria-label': 'Comparación entre períodos' },
      h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, ['Indicador', 'Período actual', 'Período anterior', 'Variación'].map((c, i) => h('th', { scope: 'col', class: i ? 'is-num' : '' }, c)))),
        h('tbody', {}, rows.map(([label, kpi]) => h('tr', {}, h('th', { scope: 'row' }, label), h('td', { class: 'is-num' }, fmt(label, kpi.value)), h('td', { class: 'is-num' }, fmt(label, kpi.previous)), h('td', { class: 'is-num' }, change(kpi))))))),
  });
}

function sidePanels(d) {
  const alerts = d.alerts.length
    ? h('ul', { class: 'alerts' }, d.alerts.map((a) => h('li', { class: `alerts__item alerts__item--${a.level}` },
      icon(a.level === 'warning' ? 'triangle-alert' : 'info', { size: 18 }), h('span', {}, a.message, ' ', h('a', { href: a.link }, 'Revisar')))))
    : h('p', { class: 'chart__empty' }, 'Sin alertas por ahora.');
  const docs = d.recent_documents.length
    ? h('ul', { class: 'plain-list' }, d.recent_documents.map((x) => h('li', {}, h('span', {}, x.original_filename), h('span', { class: 'badge badge--inline' }, DOC_STATUS[x.classification_status] ?? x.classification_status), h('span', { class: 'plain-list__meta' }, formatDateTime(x.uploaded_at)))))
    : h('p', { class: 'chart__empty' }, 'Todavía no hay documentos. El archivo documental llega en una fase posterior.');
  const activity = d.recent_activity.length
    ? h('ul', { class: 'plain-list' }, d.recent_activity.map((x) => h('li', {}, h('span', {}, `${VERBS[x.action] ?? x.action} ${NOUNS[x.entity_type] ?? x.entity_type}`), h('span', { class: 'plain-list__meta' }, formatDateTime(x.created_at)))))
    : h('p', { class: 'chart__empty' }, 'Sin actividad registrada.');
  const panel = (title, body) => h('section', { class: 'card', 'aria-label': title }, h('div', { class: 'card__header' }, h('h2', {}, title)), h('div', { class: 'card__body' }, body));
  return h('div', { class: 'dash-side' }, panel('Alertas', alerts), panel('Documentos recientes', docs), panel('Actividad reciente', activity));
}

// --------------------------------------------------------------------------- página
function skeleton() {
  return h('div', { class: 'stack', 'aria-hidden': 'true' },
    h('div', { class: 'kpis' }, [0, 1, 2, 3, 4, 5, 6, 7].map(() => h('div', { class: 'skeleton skeleton--kpi' }))),
    h('div', { class: 'dash-grid' }, [0, 1, 2, 3].map(() => h('div', { class: 'skeleton skeleton--chart' }))));
}

// --------------------------------------------------------------------------- bienvenida
function welcome() {
  const now = new Date();
  const hr = now.getHours();
  const greet = hr < 12 ? 'Buenos días' : hr < 19 ? 'Buenas tardes' : 'Buenas noches';
  let today;
  try { today = new Intl.DateTimeFormat('es-DO', { weekday: 'long', day: 'numeric', month: 'long' }).format(now); } catch { today = now.toLocaleDateString(); }
  const clientName = state.clientNames[state.clientId];
  const quick = [
    ['Registrar venta', '#/contabilidad/ventas', 'trending-up'],
    ['Escanear documento', '#/documentos/escaner', 'scan-line'],
    ['Impuestos DGII', '#/impuestos', 'receipt'],
    ['Estados financieros', '#/finanzas/estados-financieros', 'landmark'],
  ];
  return h('section', { class: 'welcome', 'aria-labelledby': 'dash-title' },
    h('div', { class: 'welcome__text' },
      h('p', { class: 'welcome__eyebrow' }, `${greet}. Hoy es ${today}.`),
      h('h1', { id: 'dash-title', tabindex: '-1' }, clientName ? clientName : 'Dashboard')),
    h('nav', { class: 'welcome__quick', 'aria-label': 'Accesos rápidos' },
      quick.map(([label, href, ic]) => h('a', { class: 'quick', href }, icon(ic, { size: 17 }), h('span', {}, label)))));
}

export const dashboardPage = withClient((view, { signal }) => {
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  view.append(welcome(), periodControl(), body);

  async function load() {
    body.setAttribute('aria-busy', 'true');
    body.replaceChildren(skeleton());
    try {
      const d = await api(scoped('/dashboard', withPeriod()), { signal });
      body.removeAttribute('aria-busy');
      if (!d.has_data) {
        body.replaceChildren(emptyState({
          icon: 'layout-dashboard', title: 'Este cliente todavía no tiene registros',
          text: 'Cuando registres ventas, compras, gastos, movimientos de caja o inventario, aquí verás sus indicadores y gráficos.',
          action: h('a', { class: 'btn btn--primary', href: '#/contabilidad/ventas' }, 'Registrar una venta'),
        }));
        return;
      }
      body.replaceChildren(
        kpiRow(d),
        h('div', { class: 'dash-main' },
          h('div', { class: 'dash-grid' }, salesPurchasesExpenses(d), profitChart(d), cashChart(d), expenseDonut(d)),
          sidePanels(d)),
        topCustomers(d),
        comparisonTable(d),
        h('details', { class: 'more-charts' }, h('summary', {}, 'Más gráficos: ITBIS y comparación anual'),
          h('div', { class: 'dash-grid' }, itbisChart(d), yearComparison(d))),
        h('ul', { class: 'notes' }, d.notes.map((n) => h('li', {}, n))),
      );
    } catch (err) {
      if (err.name === 'AbortError') return;
      body.removeAttribute('aria-busy');
      body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
    }
  }
  load();
});
