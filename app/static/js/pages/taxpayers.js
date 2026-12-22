import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, upload } from '../core/api.js';
import { eachBatch } from '../core/rncList.js';
import { formatDate } from '../core/format.js';
import { crudPage } from '../components/crud.js';
import { openForm } from '../components/form.js';
import { can } from '../core/state.js';
import { toast } from '../components/toast.js';

/** Directorio de contribuyentes (la hoja «BD» del control 606): RNC/cédula → nombre, común a toda la oficina. */
export const taxpayersPage = crudPage({
  endpoint: '/taxpayers', scoped: false, title: 'Contribuyentes',
  subtitle: 'Directorio de RNC y cédulas de la oficina. Completa los nombres al registrar compras y ventas.',
  allow: Object.fromEntries(['create', 'edit', 'archive', 'remove'].map((k) => [k, () => can('directory')])),
  itemName: 'Contribuyente', masculine: true, addLabel: 'Agregar contribuyente', searchPlaceholder: 'Buscar por nombre o RNC',
  emptyTitle: 'El directorio está vacío', emptyText: 'Se llena solo al guardar compras y ventas, o impórtalo de tu Excel (hoja BD) o del listado de RNC de la DGII.',
  editTitle: (r) => `Editar ${r.rnc}`,
  header: (d) => h('p', { class: 'note' }, `${(d.directory_size ?? d.total).toLocaleString('es-DO')} contribuyentes en el directorio.`),
  toolbarExtra: () => h('button', { class: 'btn btn--secondary', type: 'button', onclick: importDirectory }, icon('upload', { size: 18 }), 'Importar'),
  columns: [
    { label: 'RNC/Cédula', cell: (r) => r.rnc },
    { label: 'Nombre', cell: (r) => r.name },
    { label: 'Origen', cell: (r) => r.source_label },
    { label: 'Actualizado', cell: (r) => formatDate(String(r.updated_at).slice(0, 10)) },
  ],
  fields: [
    { name: 'rnc', label: 'RNC o cédula', type: 'text', required: true, help: '9 dígitos (RNC) u 11 (cédula).' },
    { name: 'name', label: 'Nombre o razón social', type: 'text', required: true, wide: true },
  ],
  fromRow: (r) => ({ rnc: r.rnc, name: r.name }),
  toBody: (body, editing) => (editing ? { name: body.name } : body),
  deleteText: (r) => `Se quitará ${r.name} (${r.rnc}) del directorio. Los registros contables no cambian.`,
});

async function importDirectory() {
  let result = null;
  const saved = await openForm({
    title: 'Importar contribuyentes',
    description: 'Sube el listado de RNC de la DGII (DGII_RNC.zip o .txt, descarga pública en dgii.gov.do) o un control en Excel con la hoja «BD». Un nombre escrito a mano nunca se reemplaza.',
    submitLabel: 'Importar',
    fields: [
      { name: 'file', label: 'Archivo', type: 'file', required: true, extensions: ['zip', 'txt', 'csv', 'xlsx', 'xlsm'] },
      { name: 'password', label: 'Contraseña del Excel (si tiene)', type: 'password', autocomplete: 'off' },
    ],
    onSubmit: async (values, { setStatus }) => {
      const file = values.file[0];
      if (!/\.xls[xm]$/i.test(file.name)) {      // listado de la DGII: se abre aquí y se envía por partes
        result = { added: 0, updated: 0, total: 0 };
        const read = await eachBatch(file, async (rows, done) => {
          const r = await api('/taxpayers/batch', { method: 'POST', body: { rows } });
          result.added += r.added; result.updated += r.updated;
          setStatus(`Importando… ${(result.added + result.updated + r.skipped).toLocaleString('es-DO')} contribuyentes. No cierres esta ventana.`, Math.round(done * 100));
        });
        if (!read) throw new Error('No se reconoció el formato del listado de RNC de la DGII.');
        result.total = (await api('/taxpayers?limit=1')).directory_size;
        return;
      }
      const form = new FormData();
      form.append('file', file);
      if (values.password) form.append('password', values.password);
      setStatus('Subiendo…', 0);
      result = await upload('/taxpayers/import', form, { onProgress: (p) => setStatus(p < 100 ? `Subiendo… ${p} %` : 'Procesando…', p) });
    },
  });
  if (saved && result) {
    toast.success(`Directorio actualizado: ${result.added} nuevos, ${result.updated} actualizados. Total: ${result.total.toLocaleString('es-DO')}.`);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  }
}
