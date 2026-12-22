import { crudPage } from '../components/crud.js';
import { money, formatDate } from '../core/format.js';
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { draftKey, dropDraft, readDraft, saveDraft } from '../core/drafts.js';
import { toast } from '../components/toast.js';
import { attachTaxpayerLookup } from '../components/taxpayerLookup.js';
import {
  INCOME_TYPES, ISR_WITHHOLDING_TYPES, PURCHASE_CLASSES, PURCHASE_PAYMENT_METHODS, SALE_COLLECTIONS, SALE_PAYMENT_METHODS,
  isNote, options,
} from '../core/dgii.js';

const TREATMENTS = [
  { value: 'rate', label: 'Aplicar tasa de ITBIS' },
  { value: 'exempt', label: 'Exento de ITBIS' },
  { value: 'manual', label: 'Indicar monto de ITBIS' },
];
const TEXT = {
  sale: { title: 'Ventas', subtitle: 'Ventas facturadas en el período. Alimentan el formato 607.', item: 'Venta', add: 'Agregar venta', party: 'Cliente', masculine: false, empty: 'Registra la primera venta del período.' },
  purchase: { title: 'Compras', subtitle: 'Compras a proveedores en el período. Alimentan el formato 606.', item: 'Compra', add: 'Agregar compra', party: 'Proveedor', masculine: false, empty: 'Registra la primera compra del período.' },
  expense: { title: 'Gastos', subtitle: 'Gastos del período. Alimentan el formato 606.', item: 'Gasto', add: 'Agregar gasto', party: 'Proveedor o beneficiario', masculine: true, empty: 'Registra el primer gasto del período.' },
};
const DGII_AMOUNTS = ['services_amount', 'itbis_withheld', 'itbis_proportional', 'itbis_to_cost', 'itbis_perceived', 'isr_withheld',
  'isr_perceived', 'selective_tax', 'other_taxes', 'legal_tip', ...SALE_COLLECTIONS.map(([name]) => name)];
const DGII_TEXT = ['purchase_class', 'income_type', 'payment_method', 'isr_withholding_type', 'modified_ncf', 'payment_date'];
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const isCreditNote = (ncf) => ['B04', 'E34'].includes(String(ncf ?? '').toUpperCase().slice(0, 3));
let defaultRate = 18;      // solo para el total estimado del formulario; el servidor calcula el definitivo
const NCF_NAMES = { B01: 'Crédito fiscal', B02: 'Consumidor final', B03: 'Nota de débito', B04: 'Nota de crédito', B11: 'Compras', B12: 'Registro único de ingresos', B13: 'Gastos menores', B14: 'Régimen especial', B15: 'Gubernamental', B16: 'Exportaciones', B17: 'Pagos al exterior',
  E31: 'Crédito fiscal electrónico', E32: 'Consumo electrónico', E33: 'Nota de débito electrónica', E34: 'Nota de crédito electrónica', E41: 'Compras electrónico', E43: 'Gastos menores electrónico', E44: 'Regímenes especiales electrónico', E45: 'Gubernamental electrónico', E46: 'Exportaciones electrónico', E47: 'Pagos al exterior electrónico' };
const money0 = (name, label, extra = {}) => ({ name, label, type: 'money', default: '0.00', ...extra });

function fieldsFor(type, t) {
  const sale = type === 'sale';
  const expense = type === 'expense';
  const accounts = sale ? ['income'] : ['expense', 'production', 'cost', 'asset'];
  const lines = [
    { type: 'section', label: expense ? 'Artículos del gasto' : 'Artículos', collapsed: expense,
      help: sale ? 'Se descuentan del inventario al guardar.' : expense ? 'Opcional. Los que existan en el inventario le suman existencia.' : 'Entran al inventario al guardar; los nuevos se crean solos.' },
    { name: 'lines', label: 'Detalle', type: 'lines', kind: type, wide: true },
  ];
  const account = { name: 'account_code', label: 'Cuenta contable', type: 'account', nullable: true, groups: accounts, wide: true,
    help: 'Escribe parte del código o del nombre. El catálogo se carga en Contabilidad → Catálogo de cuentas.' };
  const voucher = [
    ...(expense ? [{ name: 'concept', label: '¿Qué gasto es?', type: 'text', nullable: true, wide: true, placeholder: 'Escríbelo con tus palabras: combustible del camión, luz de noviembre…' }] : []),
    { type: 'section', label: 'Comprobante' },
    { name: 'transaction_date', label: 'Fecha del comprobante', type: 'date', required: true },
    { name: 'ncf', label: 'NCF', type: 'text', nullable: true, help: '11 posiciones (B…), 13 si es electrónico (E…).' },
    { name: 'modified_ncf', label: 'NCF modificado', type: 'text', nullable: true, showIf: (v) => isNote(v.ncf),
      help: 'El comprobante que afecta esta nota de crédito o débito.' },
    { name: 'third_party_rnc', label: 'RNC o cédula', type: 'text', nullable: true,
      help: sale ? 'Obligatorio en crédito fiscal (B01/E31). El nombre aparece mientras escribes.' : 'El nombre aparece mientras escribes el número.' },
    { name: 'third_party_name', label: t.party, type: 'text', required: !expense, nullable: true, help: expense ? 'Opcional: vacío se guarda como «Sin proveedor».' : 'También puedes buscar por nombre.' },
  ];
  const amounts = [
    { type: 'section', label: 'Montos' },
    { name: 'taxable_amount', label: 'Base imponible', type: 'money', required: true, allowNegative: true, help: 'Negativo en notas de crédito.' },
    { name: 'itbis_treatment', label: 'Tratamiento del ITBIS', type: 'select', options: TREATMENTS, default: 'rate' },
    { name: 'itbis_rate', label: 'Tasa de ITBIS (%)', type: 'number', nullable: true, showIf: (v) => v.itbis_treatment === 'rate', help: 'Vacío = tasa predeterminada.' },
    { name: 'itbis_amount', label: 'Monto de ITBIS', type: 'money', nullable: true, showIf: (v) => v.itbis_treatment === 'manual' },
    money0('exempt_amount', 'Monto exento'),
    ...(sale ? [] : [money0('services_amount', 'Parte que es servicio', { help: 'Del monto sin ITBIS, cuánto es servicio; el resto se reporta como bienes.' })]),
  ];
  if (sale) {
    return [...voucher, ...lines, ...amounts,
      { type: 'section', label: 'Formato 607', help: 'Tipo de ingreso y forma de cobro: sin ellos la venta no entra al 607.' },
      { name: 'income_type', label: 'Tipo de ingreso', type: 'select', nullable: true, options: options(INCOME_TYPES), default: '01' },
      { name: 'payment_method', label: 'Forma de cobro', type: 'select', nullable: true, options: options(SALE_PAYMENT_METHODS), default: '01' },
      ...SALE_COLLECTIONS.map(([name, label]) => money0(name, label, { showIf: (v) => v.payment_method === '08' })),
      account,
      { type: 'section', label: 'Retenciones que te hicieron', collapsed: true, help: 'Solo si el cliente te retuvo ITBIS o ISR.' },
      money0('itbis_withheld', 'ITBIS retenido por terceros'),
      money0('isr_withheld', 'Retención de renta por terceros'),
      { name: 'payment_date', label: 'Fecha de la retención', type: 'date', nullable: true, help: 'Obligatoria si hay retención.' },
      { type: 'section', label: 'Otros impuestos' },
      money0('selective_tax', 'Impuesto selectivo (ISC)'), money0('other_taxes', 'Otros impuestos/tasas'), money0('legal_tip', 'Propina legal (10 %)'),
      { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
    ];
  }
  return [...voucher, ...lines, ...amounts,
    { type: 'section', label: 'Formato 606', help: 'Tipo de bien o servicio y forma de pago: sin ellos el registro no entra al 606.' },
    { name: 'purchase_class', label: 'Tipo de bienes y servicios', type: 'select', nullable: true, wide: true, options: options(PURCHASE_CLASSES), default: type === 'purchase' ? '09' : '02' },
    { name: 'payment_method', label: 'Forma de pago', type: 'select', nullable: true, options: options(PURCHASE_PAYMENT_METHODS), default: '01' },
    { name: 'payment_date', label: 'Fecha de pago', type: 'date', nullable: true, help: 'Obligatoria si retuviste ITBIS o ISR.' },
    account,
    { type: 'section', label: 'ITBIS y retenciones', collapsed: true },
    money0('itbis_withheld', 'ITBIS retenido'),
    money0('itbis_to_cost', 'ITBIS llevado al costo', { help: 'El que no tomarás como adelanto.' }),
    money0('itbis_proportional', 'ITBIS sujeto a proporcionalidad (Art. 349)'),
    { name: 'isr_withholding_type', label: 'Tipo de retención ISR', type: 'select', nullable: true, options: options(ISR_WITHHOLDING_TYPES, 'Sin retención'), default: '' },
    money0('isr_withheld', 'Monto retenido de ISR'),
    { type: 'section', label: 'Otros impuestos' },
    money0('selective_tax', 'Impuesto selectivo (ISC)'), money0('other_taxes', 'Otros impuestos/tasas'), money0('legal_tip', 'Propina legal (10 %)'),
    { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
  ];
}

/** Barra de gasto rápido: una frase libre se convierte en un gasto prellenado. */
function quickExpense({ open }) {
  const input = h('input', { class: 'input quickadd__input', type: 'text', id: 'quick-expense', maxlength: '500', autocomplete: 'off', placeholder: 'Combustible del camión 2,500 con tarjeta ayer' });
  const button = h('button', { class: 'btn btn--primary', type: 'submit' }, icon('plus', { size: 18 }), 'Añadir gasto');
  const form = h('form', { class: 'quickadd', novalidate: true }, h('label', { class: 'quickadd__label', for: 'quick-expense' }, 'Escribe el gasto'),
    h('div', { class: 'quickadd__row' }, input, button),
    h('p', { class: 'field__help' }, 'Con tus palabras. Se detectan el importe, la fecha, la forma de pago y la cuenta; lo revisas antes de guardar.'));
  const draft = draftKey('gasto-rapido');
  input.value = readDraft(draft)?.text ?? '';
  input.addEventListener('input', () => (input.value.trim() ? saveDraft(draft, { text: input.value }) : dropDraft(draft)));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    button.disabled = true;
    try {
      const p = await api(scoped('/transactions/parse-expense'), { method: 'POST', body: { text } });
      input.value = ''; dropDraft(draft);
      // El importe escrito es lo que se pagó; sin comprobante no hay ITBIS que adelantar, así que va como exento
      open({ concept: p.concept ?? text, transaction_date: p.date ?? today(), itbis_treatment: 'exempt', taxable_amount: '0.00', exempt_amount: p.amount ?? '0.00',
        ...(p.payment_method ? { payment_method: p.payment_method } : {}), ...(p.account_code ? { account_code: p.account_code } : {}), ...(p.purchase_class ? { purchase_class: p.purchase_class } : {}) });
    } catch (err) { toast.error(err.details?.[0]?.message ?? err.message); } finally { button.disabled = false; }
  });
  return form;
}

/** Ayudas mientras se registra: NCF, tercero, última forma de pago usada y base imponible sumada de los artículos. */
function assist(type, controls, { editing, preset }) {
  const get = (name) => controls.find((c) => c.field.name === name);
  const touched = new Set(Object.keys(preset ?? {}));
  for (const c of controls) if (!c.section && c.control.input.addEventListener) c.wrap.addEventListener('input', (e) => { if (e.isTrusted) touched.add(c.field.name); });
  for (const c of controls) if (!c.section) c.wrap.addEventListener('change', () => touched.add(c.field.name));

  const ncf = get('ncf');
  const kind = h('p', { class: 'lookup-hint', 'aria-live': 'polite' });
  ncf.wrap.append(kind);
  const showNcf = () => {
    const el = ncf.control.input; const v = el.value.replace(/[\s-]/g, '').toUpperCase();
    if (el.value !== v) { const at = el.selectionStart; el.value = v; el.setSelectionRange(at, at); }
    const want = v.startsWith('E') ? 13 : 11; const label = NCF_NAMES[v.slice(0, 3)];
    kind.dataset.tone = v.length >= 3 && !label ? 'warn' : 'ok';
    kind.textContent = v.length < 3 ? '' : !label ? 'Ese tipo de comprobante no existe: revisa los tres primeros caracteres.' : `${label}${v.length < want ? ` · faltan ${want - v.length}` : v.length > want ? ` · sobran ${v.length - want}` : ''}`;
  };
  ncf.control.input.addEventListener('input', showNcf); showNcf();

  attachTaxpayerLookup(controls, { onParty: async (rnc) => {
    if (editing) return;
    try {
      const last = await api(scoped('/transactions/party-defaults', { type, rnc }));
      if (!last.found) return;
      for (const name of ['purchase_class', 'income_type', 'payment_method', 'account_code', 'concept']) {
        const c = get(name);
        if (c && last[name] && !touched.has(name)) { c.control.set(last[name]); c.control.input.dispatchEvent(new Event('change', { bubbles: false })); }
      }
    } catch { /* es una ayuda: si falla, se escribe a mano */ }
  } });

  const lines = get('lines'); const base = get('taxable_amount'); const exempt = get('exempt_amount');
  const number = (c) => Number(String(c.value()).replace(/[,\s]/g, '')) || 0;
  let auto = editing ? null : '';
  const fill = () => {
    const total = lines.control.total();
    if (!total && !auto) return;
    const current = String(base.value()).trim();
    if (current && current !== auto && !(auto === '' && Number(current) === 0)) return;      // lo escribió una persona
    const value = Math.max(0, total - number(exempt)) * (isCreditNote(ncf.value()) ? -1 : 1);
    auto = value ? value.toFixed(2) : '';
    base.control.set(auto); base.control.refreshEcho?.();
  };
  for (const c of [lines, exempt, ncf]) c.wrap.addEventListener('input', fill);
}

function estimate(v) {
  const n = (name) => Number(String(v[name] ?? '').replace(/[,\s]/g, '')) || 0;
  const itbis = v.itbis_treatment === 'exempt' ? 0 : v.itbis_treatment === 'manual' ? n('itbis_amount') : n('taxable_amount') * ((v.itbis_rate ? n('itbis_rate') : defaultRate) / 100);
  const total = n('taxable_amount') + n('exempt_amount') + itbis + n('selective_tax') + n('other_taxes') + n('legal_tip');
  return [['ITBIS', money(itbis.toFixed(2))], ['Total estimado', money(total.toFixed(2))]];
}

export function transactionsPage(type) {
  const t = TEXT[type];
  const fields = fieldsFor(type, t);
  const names = new Set(fields.filter((f) => f.name).map((f) => f.name));
  const page = crudPage({
    endpoint: '/transactions', title: t.title, subtitle: t.subtitle, itemName: t.item, masculine: t.masculine,
    addLabel: t.add, searchPlaceholder: 'Buscar por NCF, nombre o RNC', usesPeriod: true,
    draftName: `/transactions/${type}`, listParams: () => ({ type }), fixedBody: { type },
    emptyTitle: `No hay ${t.title.toLowerCase()} en este período`, emptyText: t.empty,
    editTitle: (r) => `Editar ${t.item.toLowerCase()} ${r.ncf ?? ''}`.trim(), wide: true,
    formHelp: 'El ITBIS, el total y las retenciones se calculan en el servidor al guardar.',
    columns: [
      { label: 'Fecha', cell: (r) => formatDate(r.transaction_date) },
      { label: 'NCF', cell: (r) => r.ncf ?? '—' },
      { label: type === 'expense' ? 'Gasto' : t.party, cell: (r) => h('span', {}, r.concept || r.third_party_name,
        r.concept ? h('small', { class: 'cell-sub' }, r.third_party_name) : null,
        r.lines.length ? h('small', { class: 'cell-sub' }, `${r.lines.length} ${r.lines.length === 1 ? 'artículo' : 'artículos'}${r.lines.some((l) => l.item_id) ? ' · en inventario' : ''}`) : null) },
      { label: 'Base imponible', align: 'right', cell: (r) => money(r.taxable_amount) },
      { label: 'ITBIS', align: 'right', cell: (r) => money(r.itbis_amount) },
      { label: 'Total', align: 'right', cell: (r) => money(r.total_amount) },
    ],
    fields,
    top: type === 'expense' ? quickExpense : null,
    defaults: () => ({ transaction_date: today(), lines: type === 'expense' ? [] : [{}] }),
    againLabel: 'Guardar y otro', keepForNext: (v) => ({ transaction_date: v.transaction_date }),
    summary: estimate,
    prepare: (controls, ctx) => assist(type, controls, ctx),
    fromRow: (r) => {
      const out = { itbis_treatment: r.itbis_treatment };
      for (const name of names) if (name in r) out[name] = r[name] ?? '';
      out.lines = r.lines.map((l) => ({ ...l, track: Boolean(l.item_id), saved: true }));
      return out;
    },
    // El servidor admite itbis_rate/itbis_amount solo con el tratamiento correspondiente.
    toBody: (body, editing) => {
      const out = { ...body };
      if (type === 'expense' && !out.third_party_name) delete out.third_party_name;
      if (out.itbis_treatment !== 'rate') delete out.itbis_rate;
      if (out.itbis_treatment !== 'manual') delete out.itbis_amount;
      if (type === 'sale' && out.payment_method !== '08') for (const [name] of SALE_COLLECTIONS) delete out[name];
      for (const name of [...DGII_AMOUNTS, ...DGII_TEXT]) if (!names.has(name)) delete out[name];
      return editing ? out : { type, ...out };
    },
    deleteText: (r) => `Se eliminará ${t.item.toLowerCase() === 'gasto' ? 'el' : 'la'} ${t.item.toLowerCase()} ${r.ncf ?? ''} de ${r.third_party_name}. Si movió el inventario, la existencia volverá a como estaba. Cambiará los totales y el dashboard, y quedará registrado en la auditoría.`,
    totals: (d) => [
      { label: 'Registros', value: String(d.totals.count) },
      { label: 'Base imponible', value: money(d.totals.taxable_amount) },
      { label: 'ITBIS', value: money(d.totals.itbis_amount) },
      { label: 'Retenido', value: money(d.totals.withheld_amount) },
      { label: 'Total', value: money(d.totals.total_amount) },
    ],
  });
  return (view, ctx) => {
    api('/settings/tax').then((t) => { defaultRate = Number(t.itbis_default_rate); }).catch(() => {});
    return page(view, ctx);
  };
}
