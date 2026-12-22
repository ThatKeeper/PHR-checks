import { h } from '../core/dom.js';
import { api, ApiError } from '../core/api.js';
import { state, setClient, emit, can } from '../core/state.js';
import { crudPage } from '../components/crud.js';
import { confirmDialog } from '../components/dialog.js';
import { toast } from '../components/toast.js';
import { attachTaxpayerLookup } from '../components/taxpayerLookup.js';

const TABLE_NAMES = {
  transactions: 'ventas, compras y gastos', inventory_items: 'artículos de inventario', fixed_assets: 'activos fijos',
  liabilities: 'pasivos', equity_entries: 'partidas de patrimonio', cash_movements: 'movimientos de caja',
  accounts: 'cuentas contables', transaction_lines: 'líneas de factura', inventory_movements: 'movimientos de inventario',
  production_orders: 'órdenes de producción', settlements: 'abonos', voided_ncfs: 'comprobantes anulados',
  quotations: 'cotizaciones', quotation_items: 'líneas de cotización', documents: 'documentos', document_transactions: 'vínculos de documentos',
  document_scans: 'datos de escaneos',
};
const describeUsage = (usage) => Object.entries(usage).filter(([t]) => t !== 'document_transactions' && t !== 'document_scans' && t !== 'quotation_items')
  .map(([t, n]) => `${n} ${TABLE_NAMES[t] ?? t}`).join(', ');

export const clientsPage = crudPage({
  scoped: false,
  endpoint: '/clients',
  title: 'Clientes',
  subtitle: 'Empresas cuya contabilidad administras. Cada una mantiene sus datos separados.',
  itemName: 'Cliente', masculine: true, addLabel: 'Nuevo cliente', searchPlaceholder: 'Buscar por razón social, RNC o teléfono',
  emptyTitle: 'Todavía no hay clientes', emptyText: 'Crea el primer cliente para empezar a registrar su contabilidad.',
  archivable: true,
  allow: { create: () => can('clients.create'), edit: (r) => r?.access === 'write' && can('clients.edit'), archive: (r) => r?.access === 'write' && can('clients.delete'), remove: (r) => r?.access === 'write' && can('clients.delete') },
  prepare: (controls) => attachTaxpayerLookup(controls, { rncField: 'rnc', nameField: 'legal_name' }),
  editTitle: (r) => `Editar ${r.legal_name}`,
  columns: [
    { label: 'Razón social', cell: (r) => h('span', {}, r.legal_name, r.id === state.clientId ? h('span', { class: 'badge badge--success badge--inline' }, 'Activo') : null,
      r.access === 'read' ? h('span', { class: 'badge badge--warning badge--inline' }, 'Solo ver') : null) },
    { label: 'RNC', cell: (r) => r.rnc },
    { label: 'Régimen', cell: (r) => r.tax_regime },
    { label: 'Teléfono', cell: (r) => r.phone },
    { label: 'Correo', cell: (r) => r.email ?? '—' },
  ],
  fields: [
    { name: 'rnc', label: 'RNC o cédula', type: 'text', required: true, help: '9 dígitos (RNC) u 11 (cédula). El nombre aparece mientras escribes.' },
    { name: 'legal_name', label: 'Razón social', type: 'text', required: true },
    { name: 'tax_regime', label: 'Régimen tributario', type: 'text', required: true, help: 'Texto libre.' },
    { name: 'phone', label: 'Teléfono', type: 'text', required: true },
    { name: 'email', label: 'Correo electrónico', type: 'text', nullable: true },
    { name: 'address', label: 'Dirección', type: 'textarea', nullable: true, wide: true },
  ],
  fromRow: (r) => ({ legal_name: r.legal_name, rnc: r.rnc, tax_regime: r.tax_regime, phone: r.phone, email: r.email, address: r.address }),
  archiveText: (r) => `«${r.legal_name}» dejará de aparecer entre los clientes activos. Sus datos y documentos NO se borran y podrás restaurarlo.`,
  extraActions: (row) => (row.archived_at ? [] : [{ label: 'Abrir', readOnly: true, onClick: () => { setClient(row.id); toast.success(`Cliente activo: ${row.legal_name}.`); } }]),
  afterSave: (res, { editing }) => {
    if (editing) return false;
    toast.success(`Cliente guardado: ${res.legal_name}.`, { action: { label: 'Abrir cliente', onClick: () => setClient(res.id) } });
    return true;
  },
  onChanged: () => emit('clients-changed'),
  remove: async (row, { reload }) => {
    if (!(await confirmDialog({ title: 'Eliminar cliente', message: `Se eliminará «${row.legal_name}» de forma definitiva. Si prefieres conservar sus datos, usa Archivar.`, confirmLabel: 'Eliminar', danger: true }))) return;
    const done = () => { toast.success('Cliente eliminado.'); if (state.clientId === row.id) setClient(null); emit('clients-changed'); reload(); };
    try {
      await api(`/clients/${row.id}`, { method: 'DELETE' });
      done();
    } catch (err) {
      if (!(err instanceof ApiError) || err.code !== 'client_has_data') { toast.error(err.message); return; }
      const sure = await confirmDialog({
        title: 'Este cliente tiene datos',
        message: `Tiene ${describeUsage(err.details)}. Si continúas, se eliminarán TODOS de forma definitiva junto con el cliente. Esta acción no se puede deshacer.`,
        confirmLabel: 'Eliminar cliente y todos sus datos', danger: true,
      });
      if (!sure) return;
      try { await api(`/clients/${row.id}?cascade=true`, { method: 'DELETE' }); done(); } catch (e2) { toast.error(e2.message); }
    }
  },
});
