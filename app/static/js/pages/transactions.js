import { crudPage } from '../components/crud.js';
import { money, formatDate } from '../core/format.js';

const TREATMENTS = [
  { value: 'rate', label: 'Aplicar tasa de ITBIS' },
  { value: 'exempt', label: 'Exento de ITBIS' },
  { value: 'manual', label: 'Indicar monto de ITBIS' },
];
const TEXT = {
  sale: { title: 'Ventas', subtitle: 'Ventas facturadas en el período.', item: 'Venta', add: 'Agregar venta', party: 'Cliente', masculine: false, empty: 'Registra la primera venta del período.' },
  purchase: { title: 'Compras', subtitle: 'Compras a proveedores en el período.', item: 'Compra', add: 'Agregar compra', party: 'Proveedor', masculine: false, empty: 'Registra la primera compra del período.' },
  expense: { title: 'Gastos', subtitle: 'Gastos del período.', item: 'Gasto', add: 'Agregar gasto', party: 'Proveedor o beneficiario', masculine: true, empty: 'Registra el primer gasto del período.' },
};

export function transactionsPage(type) {
  const t = TEXT[type];
  return crudPage({
    endpoint: '/transactions', title: t.title, subtitle: t.subtitle, itemName: t.item, masculine: t.masculine,
    addLabel: t.add, searchPlaceholder: 'Buscar por NCF o nombre', usesPeriod: true,
    listParams: () => ({ type }), fixedBody: { type },
    emptyTitle: `No hay ${t.title.toLowerCase()} en este período`, emptyText: t.empty,
    editTitle: (r) => `Editar ${t.item.toLowerCase()} ${r.ncf ?? ''}`.trim(), wide: true,
    formHelp: 'El ITBIS y el total se calculan en el servidor al guardar.',
    columns: [
      { label: 'Fecha', cell: (r) => formatDate(r.transaction_date) },
      { label: 'NCF', cell: (r) => r.ncf ?? '—' },
      { label: t.party, cell: (r) => r.third_party_name },
      { label: 'Base imponible', align: 'right', cell: (r) => money(r.taxable_amount) },
      { label: 'ITBIS', align: 'right', cell: (r) => money(r.itbis_amount) },
      { label: 'Total', align: 'right', cell: (r) => money(r.total_amount) },
    ],
    fields: [
      { name: 'transaction_date', label: 'Fecha', type: 'date', required: true },
      { name: 'ncf', label: 'NCF', type: 'text', nullable: true, help: 'Entre 11 y 19 letras o números.' },
      { name: 'third_party_name', label: t.party, type: 'text', required: true, wide: true },
      { name: 'third_party_rnc', label: 'RNC o cédula', type: 'text', nullable: true },
      { name: 'taxable_amount', label: 'Base imponible', type: 'money', required: true, allowNegative: true, help: 'Usa un valor negativo para notas de crédito.' },
      { name: 'itbis_treatment', label: 'Tratamiento del ITBIS', type: 'select', options: TREATMENTS, default: 'rate' },
      { name: 'itbis_rate', label: 'Tasa de ITBIS (%)', type: 'number', nullable: true, showIf: (v) => v.itbis_treatment === 'rate', help: 'Vacío = tasa predeterminada (se configura en Configuración).' },
      { name: 'itbis_amount', label: 'Monto de ITBIS', type: 'money', nullable: true, showIf: (v) => v.itbis_treatment === 'manual' },
      { name: 'exempt_amount', label: 'Monto exento', type: 'money', default: '0.00' },
      { name: 'withheld_amount', label: 'Monto retenido', type: 'money', default: '0.00' },
      { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
    ],
    fromRow: (r) => ({
      transaction_date: r.transaction_date, ncf: r.ncf, third_party_name: r.third_party_name, third_party_rnc: r.third_party_rnc,
      taxable_amount: r.taxable_amount, itbis_treatment: r.itbis_treatment, itbis_rate: r.itbis_rate, itbis_amount: r.itbis_amount,
      exempt_amount: r.exempt_amount, withheld_amount: r.withheld_amount, notes: r.notes,
    }),
    // El servidor admite itbis_rate/itbis_amount solo con el tratamiento correspondiente.
    toBody: (body, editing) => {
      const out = { ...body };
      if (out.itbis_treatment !== 'rate') delete out.itbis_rate;
      if (out.itbis_treatment !== 'manual') delete out.itbis_amount;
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
