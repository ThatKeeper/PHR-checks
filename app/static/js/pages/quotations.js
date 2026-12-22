import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { money, formatDate } from '../core/format.js';
import { crudPage } from '../components/crud.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';
import { draftKey } from '../core/drafts.js';
import { downloadFile } from '../core/download.js';

// Estructura PROVISIONAL (ver app/models/quotation.py): los campos se confirmarán contra la app original.
const FIELDS = [
  { name: 'quotation_number', label: 'Número', type: 'text', required: true },
  { name: 'issue_date', label: 'Fecha de emisión', type: 'date', required: true },
  { name: 'valid_until', label: 'Válida hasta', type: 'date', nullable: true },
  { name: 'status', label: 'Estado', type: 'text', required: true, default: 'borrador', help: 'Texto libre por ahora.' },
  { name: 'tax_amount', label: 'Impuesto (monto)', type: 'money', default: '0.00', help: 'Se indica manualmente; el subtotal y el total se calculan al guardar.' },
  { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
  { name: 'items', label: 'Líneas', type: 'items', required: true, wide: true },
];

function toBody(values) {
  const body = {};
  for (const f of FIELDS) {
    const v = values[f.name];
    if (v === '' || v === null || v === undefined) { if (f.nullable) body[f.name] = null; continue; }
    body[f.name] = v;
  }
  return body;
}

export const quotationsPage = crudPage({
  endpoint: '/quotations', title: 'Cotizaciones', itemName: 'Cotización', masculine: false, addLabel: 'Nueva cotización',
  subtitle: 'Cotizaciones del cliente activo. Estructura provisional, pendiente de confirmar con la aplicación original.',
  searchPlaceholder: 'Buscar por número o estado', archivable: true,
  emptyTitle: 'Todavía no hay cotizaciones', emptyText: 'Crea la primera cotización con sus líneas.',
  editTitle: (r) => `Editar cotización ${r.quotation_number}`,
  columns: [
    { label: 'Número', cell: (r) => r.quotation_number },
    { label: 'Emisión', cell: (r) => formatDate(r.issue_date) },
    { label: 'Válida hasta', cell: (r) => formatDate(r.valid_until) },
    { label: 'Estado', cell: (r) => r.status },
    { label: 'Subtotal', align: 'right', cell: (r) => money(r.subtotal) },
    { label: 'Impuesto', align: 'right', cell: (r) => money(r.tax_amount) },
    { label: 'Total', align: 'right', cell: (r) => money(r.total) },
  ],
  fields: FIELDS,
  extraActions: (row) => [{
    label: 'Exportar PDF', readOnly: true, exports: true,
    onClick: async () => {
      try {
        await downloadFile(scoped(`/quotations/${row.id}/pdf`), `Cotizacion_${row.quotation_number}.pdf`);
        toast.success('PDF generado.');
      } catch (err) { toast.error(err.message); }
    },
  }],
  editor: async (row, { reload }) => {
    let values = {};
    if (row) {
      try { values = await api(scoped(`/quotations/${row.id}`)); } catch (err) { toast.error(err.message); return; }
    }
    const saved = await openForm({
      title: row ? `Editar cotización ${row.quotation_number}` : 'Nueva cotización', fields: FIELDS, wide: true,
      values: row ? { ...values, items: undefined } : {}, // las líneas se cargan en el repetidor
      draft: draftKey(`/quotations|${row ? row.id : 'nuevo'}`),
      submitLabel: row ? 'Guardar cambios' : 'Crear cotización',
      onSubmit: async (v) => {
        const body = toBody(v);
        await api(row ? scoped(`/quotations/${row.id}`) : scoped('/quotations'), { method: row ? 'PATCH' : 'POST', body });
        toast.success(row ? 'Cotización actualizada.' : 'Cotización guardada.');
      },
      prepare: row ? (controls) => controls.find((c) => c.field.name === 'items').control.set(values.items) : null,
    });
    if (saved) reload();
  },
});
