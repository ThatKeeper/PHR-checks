import { crudPage } from '../components/crud.js';
import { formatDate } from '../core/format.js';
import { VOID_TYPES, label, options } from '../core/dgii.js';

/** Formato 608: comprobantes que el cliente emitió y anuló. */
export const voidedPage = crudPage({
  endpoint: '/voided-ncfs', title: 'Comprobantes anulados', subtitle: 'NCF emitidos y anulados en el período. Alimentan el formato 608.',
  itemName: 'Anulación', masculine: false, addLabel: 'Registrar anulación', searchPlaceholder: 'Buscar por NCF o nota', usesPeriod: true,
  emptyTitle: 'No hay comprobantes anulados en este período', emptyText: 'Registra aquí cada NCF que el cliente anule; si no anuló ninguno, el 608 se presenta en cero.',
  editTitle: (r) => `Editar anulación ${r.ncf}`,
  columns: [
    { label: 'Fecha del comprobante', cell: (r) => formatDate(r.voucher_date) },
    { label: 'NCF', cell: (r) => r.ncf },
    { label: 'Tipo de anulación', cell: (r) => label(VOID_TYPES, r.void_type) },
    { label: 'Notas', cell: (r) => r.notes ?? '—' },
  ],
  fields: [
    { name: 'ncf', label: 'NCF anulado', type: 'text', required: true },
    { name: 'voucher_date', label: 'Fecha del comprobante', type: 'date', required: true },
    { name: 'void_type', label: 'Tipo de anulación', type: 'select', required: true, wide: true, options: options(VOID_TYPES, 'Elige el motivo') },
    { name: 'notes', label: 'Notas', type: 'textarea', nullable: true, wide: true },
  ],
  fromRow: (r) => ({ ncf: r.ncf, voucher_date: r.voucher_date, void_type: r.void_type, notes: r.notes }),
  deleteText: (r) => `Se quitará la anulación del NCF ${r.ncf}. Dejará de aparecer en el 608 y quedará registrado en la auditoría.`,
});
