import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { upload } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { state } from '../core/state.js';
import { formatBytes, formatDate, formatDateTime } from '../core/format.js';
import { crudPage } from '../components/crud.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';
import { openDocumentPreview, editDocumentData, loadCategories, downloadHref } from '../components/docPreview.js';

import { dataHref, docThumb, scanSummary } from '../components/scanData.js';
import { LIMITS, mb } from '../core/limits.js';

const MAX_BYTES = LIMITS.upload;
const EXTENSIONS = ['pdf', 'jpg', 'jpeg', 'png', 'webp', 'docx', 'xlsx'];
const KIND = { pdf: 'PDF', image: 'Imagen', office: 'Word / Excel' };
const STATUS = { pending: 'Pendiente', classified: 'Clasificado', needs_review: 'Por revisar' };

async function uploadDialog(reload) {
  let categories = [];
  try { categories = await loadCategories(); } catch (err) { toast.error(err.message); return; }
  const saved = await openForm({
    title: 'Subir documento', wide: true, submitLabel: 'Subir',
    description: `Se guardará en el cliente activo: ${state.clientNames[state.clientId] ?? ''}`,
    fields: [
      { name: 'files', label: 'Archivos', type: 'file', multiple: true, required: true, wide: true, accept: EXTENSIONS.map((e) => `.${e}`).join(','),
        extensions: EXTENSIONS, maxBytes: MAX_BYTES, help: `PDF, JPG, PNG, WEBP, DOCX o XLSX. Máximo ${mb(MAX_BYTES)} por archivo.` },
      { name: 'category_id', label: 'Categoría', type: 'select', options: [{ value: '', label: 'Sin categoría (se sugerirá por reglas)' }, ...categories.map((c) => ({ value: c.id, label: c.name }))] },
      { name: 'document_date', label: 'Fecha del documento', type: 'date' },
      { name: 'notes', label: 'Notas', type: 'textarea', wide: true },
    ],
    onSubmit: async (v, { setStatus }) => {
      const files = v.files;
      for (const [i, file] of files.entries()) {
        const label = `Subiendo ${i + 1} de ${files.length}: ${file.name}`;
        setStatus(label, 0);
        const fd = new FormData();
        fd.append('file', file, file.name);
        for (const key of ['category_id', 'document_date', 'notes']) if (v[key]) fd.append(key, v[key]);
        try {
          const res = await upload(scoped('/documents'), fd, { onProgress: (p) => setStatus(p < 100 ? label : `Procesando ${file.name}…`, p) });
          for (const w of res.warnings ?? []) toast.warning(w.message);
        } catch (err) {
          if (i > 0) reload(); // los anteriores ya se guardaron
          err.message = `«${file.name}»: ${err.message}`;
          throw err;
        }
      }
      toast.success(files.length === 1 ? 'Documento guardado.' : `${files.length} documentos guardados.`);
    },
  });
  if (saved) reload();
}

async function editDialog(row, reload) {
  if (await editDocumentData(row)) reload();
}

export const documentsPage = crudPage({
  endpoint: '/documents', title: 'Archivo documental', itemName: 'Documento', masculine: true, addLabel: 'Subir documento',
  subtitle: 'Facturas, contratos y otros archivos del cliente activo, separados por cliente. Con Google Drive conectado (Configuración), se guardan en tu Drive.',
  searchPlaceholder: 'Buscar por nombre de archivo', filtersFromData: true, dateFilters: true,
  emptyTitle: 'Todavía no hay documentos', emptyText: 'Sube facturas, contratos y otros archivos del cliente, o escanéalos con la cámara.',
  filters: [
    { name: 'category_id', label: 'Todas las categorías', options: (d) => (d?.categories ?? []).map((c) => ({ value: c.id, label: c.name })) },
    { name: 'kind', label: 'Todos los tipos', options: [{ value: 'pdf', label: 'PDF' }, { value: 'image', label: 'Imágenes' }, { value: 'office', label: 'Word / Excel' }] },
    { name: 'status', label: 'Cualquier clasificación', options: Object.entries(STATUS).map(([value, label]) => ({ value, label })) },
    { name: 'unlinked', label: 'Vinculación', options: [{ value: 'true', label: 'Sin vincular a una transacción' }] },
  ],
  columns: [
    { label: 'Nombre', cell: (r) => h('div', { class: 'doc-cell' }, docThumb(r), h('div', {}, h('span', { class: 'doc-name' }, r.original_filename,
      r.drive_url ? h('span', { class: 'doc-name__drive', title: 'Guardado en Google Drive' }, icon('cloud', { size: 14 }), h('span', { class: 'sr-only' }, ' (en Google Drive)')) : null), scanSummary(r) ? h('span', { class: 'doc-cell__data' }, scanSummary(r)) : null)) },
    { label: 'Categoría', cell: (r) => h('span', {}, r.category_name ?? '—', h('span', { class: `badge badge--inline ${r.classification_status === 'classified' ? 'badge--success' : ''}` }, STATUS[r.classification_status])) },
    { label: 'Tipo', cell: (r) => `${KIND[r.kind]} .${r.extension}` },
    { label: 'Fecha del documento', cell: (r) => formatDate(r.document_date) },
    { label: 'Tamaño', align: 'right', cell: (r) => formatBytes(r.size_bytes) },
    { label: 'Subido', cell: (r) => formatDateTime(r.uploaded_at) },
  ],
  fields: [],
  editor: (row, { reload }) => (row ? editDialog(row, reload) : uploadDialog(reload)),
  extraActions: (row, { reload }) => [
    { label: 'Ver', readOnly: true, onClick: () => openDocumentPreview(row.id, { onChanged: reload }) },
    ...(row.scan?.fields ? [{ label: 'Datos', readOnly: true, onClick: () => window.open(dataHref(row.id), '_blank', 'noopener') }] : []),
    { label: 'Descargar', readOnly: true, exports: true, onClick: () => { const a = h('a', { href: downloadHref(row.id), download: '' }); document.body.append(a); a.click(); a.remove(); } },
    ...(row.drive_url ? [{ label: 'Abrir en Drive', readOnly: true, onClick: () => window.open(row.drive_url, '_blank', 'noopener') }] : []),
  ],
  deleteText: (r) => `Se eliminará «${r.original_filename}» y su archivo de forma definitiva. Las transacciones vinculadas se conservan. Esta acción no se puede deshacer.`,
  toolbarExtra: () => h('a', { class: 'btn btn--secondary', href: '#/documentos/escaner' }, icon('camera', { size: 18 }), 'Escanear'),
  totals: (d) => [{ label: 'Documentos', value: String(d.totals.count) }, { label: 'Espacio usado', value: formatBytes(d.totals.size_bytes) }],
});
