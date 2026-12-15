import { crudPage } from '../components/crud.js';
import { money, formatDate } from '../core/format.js';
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
const money0 = (name, label, extra = {}) => ({ name, label, type: 'money', default: '0.00', ...extra });

function fieldsFor(type, t) {
  const sale = type === 'sale';
  const voucher = [
    { type: 'section', label: 'Comprobante' },
    { name: 'transaction_date', label: 'Fecha del comprobante', type: 'date', required: true },
    { name: 'ncf', label: 'NCF', type: 'text', nullable: true, help: '11 posiciones (B…), 13 si es electrónico (E…).' },
    { name: 'modified_ncf', label: 'NCF modificado', type: 'text', nullable: true, showIf: (v) => isNote(v.ncf),
      help: 'El comprobante que afecta esta nota de crédito o débito.' },
    { name: 'third_party_rnc', label: 'RNC o cédula', type: 'text', nullable: true,
      help: sale ? 'Obligatorio en comprobantes de crédito fiscal (B01/E31).' : 'Se completa el nombre si está en el directorio.' },
    { name: 'third_party_name', label: t.party, type: 'text', required: true, wide: true, help: 'Escribe 3 letras para buscar en el directorio.' },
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
    return [...voucher, ...amounts,
      { type: 'section', label: 'Formato 607', help: 'Tipo de ingreso y forma de cobro: sin ellos la venta no entra al 607.' },
      { name: 'income_type', label: 'Tipo de ingreso', type: 'select', nullable: true, options: options(INCOME_TYPES), default: '01' },
      { name: 'payment_method', label: 'Forma de cobro', type: 'select', nullable: true, options: options(SALE_PAYMENT_METHODS), default: '01' },
      ...SALE_COLLECTIONS.map(([name, label]) => money0(name, label, { showIf: (v) => v.payment_method === '08' })),
      { type: 'section', label: 'Retenciones que te hicieron', help: 'Solo si el cliente te retuvo ITBIS o ISR.' },
      money0('itbis_withheld', 'ITBIS retenido por terceros'),
      money0('isr_withheld', 'Retención de renta por terceros'),
      { name: 'payment_date', label: 'Fecha de la retención', type: 'date', nullable: true, help: 'Obligatoria si hay retención.' },
      { type: 'section', label: 'Otros impuestos' },
      money0('selective_tax', 'Impuesto selectivo (ISC)'), money0('other_taxes', 'Otros impuestos/tasas'), money0('legal_tip', 'Propina legal (10 %)'),
      { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
    ];
  }
  return [...voucher, ...amounts,
    { type: 'section', label: 'Formato 606', help: 'Tipo de bien o servicio y forma de pago: sin ellos el registro no entra al 606.' },
    { name: 'purchase_class', label: 'Tipo de bienes y servicios', type: 'select', nullable: true, wide: true, options: options(PURCHASE_CLASSES), default: type === 'purchase' ? '09' : '02' },
    { name: 'payment_method', label: 'Forma de pago', type: 'select', nullable: true, options: options(PURCHASE_PAYMENT_METHODS), default: '01' },
    { name: 'payment_date', label: 'Fecha de pago', type: 'date', nullable: true, help: 'Obligatoria si retuviste ITBIS o ISR.' },
    { type: 'section', label: 'ITBIS y retenciones' },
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

export function transactionsPage(type) {
  const t = TEXT[type];
  const fields = fieldsFor(type, t);
  const names = new Set(fields.filter((f) => f.name).map((f) => f.name));
  return crudPage({
    endpoint: '/transactions', title: t.title, subtitle: t.subtitle, itemName: t.item, masculine: t.masculine,
    addLabel: t.add, searchPlaceholder: 'Buscar por NCF, nombre o RNC', usesPeriod: true,
    listParams: () => ({ type }), fixedBody: { type },
    emptyTitle: `No hay ${t.title.toLowerCase()} en este período`, emptyText: t.empty,
    editTitle: (r) => `Editar ${t.item.toLowerCase()} ${r.ncf ?? ''}`.trim(), wide: true,
    formHelp: 'El ITBIS, el total y las retenciones se calculan en el servidor al guardar.',
    columns: [
      { label: 'Fecha', cell: (r) => formatDate(r.transaction_date) },
      { label: 'NCF', cell: (r) => r.ncf ?? '—' },
      { label: t.party, cell: (r) => r.third_party_name },
      { label: 'Base imponible', align: 'right', cell: (r) => money(r.taxable_amount) },
      { label: 'ITBIS', align: 'right', cell: (r) => money(r.itbis_amount) },
      { label: 'Total', align: 'right', cell: (r) => money(r.total_amount) },
    ],
    fields,
    prepare: (controls) => attachTaxpayerLookup(controls),
    fromRow: (r) => {
      const out = { itbis_treatment: r.itbis_treatment };
      for (const name of names) if (name in r) out[name] = r[name] ?? '';
      return out;
    },
    // El servidor admite itbis_rate/itbis_amount solo con el tratamiento correspondiente.
    toBody: (body, editing) => {
      const out = { ...body };
      if (out.itbis_treatment !== 'rate') delete out.itbis_rate;
      if (out.itbis_treatment !== 'manual') delete out.itbis_amount;
      if (type === 'sale' && out.payment_method !== '08') for (const [name] of SALE_COLLECTIONS) delete out[name];
      for (const name of [...DGII_AMOUNTS, ...DGII_TEXT]) if (!names.has(name)) delete out[name];
      return editing ? out : { type, ...out };
    },
    deleteText: (r) => `Se eliminará ${t.item.toLowerCase() === 'gasto' ? 'el' : 'la'} ${t.item.toLowerCase()} ${r.ncf ?? ''} de ${r.third_party_name}. Cambiará los totales y el dashboard, y quedará registrado en la auditoría.`,
    totals: (d) => [
      { label: 'Registros', value: String(d.totals.count) },
      { label: 'Base imponible', value: money(d.totals.taxable_amount) },
      { label: 'ITBIS', value: money(d.totals.itbis_amount) },
      { label: 'Retenido', value: money(d.totals.withheld_amount) },
      { label: 'Total', value: money(d.totals.total_amount) },
    ],
  });
}
