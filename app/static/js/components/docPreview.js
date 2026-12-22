import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, fetchBlob } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { formatBytes, formatDate, formatDateTime, money } from '../core/format.js';
import { confirmDialog } from './dialog.js';
import { openForm } from './form.js';
import { toast } from './toast.js';
import { scanPanel } from './scanData.js';
import { pickTransaction } from './pickTransaction.js';

const STATUS = { pending: 'Pendiente de clasificar', classified: 'Clasificado', needs_review: 'Sugerido: por revisar' };
const KIND = { pdf: 'PDF', image: 'Imagen', office: 'Word / Excel' };
const TYPE = { sale: 'Venta', purchase: 'Compra', expense: 'Gasto' };

export const downloadHref = (id, inline = false) => `/api/v1${scoped(`/documents/${id}/download`, { inline })}`;

export async function loadCategories() {
  const { items } = await api('/document-categories');
  return items.filter((c) => c.is_active);
}

/** Formulario para editar nombre, categoría, fecha y notas. Devuelve true si se guardó. */
export async function editDocumentData(doc) {
  let categories;
  try { categories = await loadCategories(); } catch (err) { toast.error(err.message); return false; }
  return openForm({
    title: 'Editar datos del documento', wide: true,
    description: 'Elegir una categoría confirma la clasificación.',
    fields: [
      { name: 'original_filename', label: 'Nombre', type: 'text', required: true, wide: true, help: 'La extensión del archivo no cambia.' },
      { name: 'category_id', label: 'Categoría', type: 'select', options: [{ value: '', label: 'Sin categoría' }, ...categories.map((c) => ({ value: c.id, label: c.name }))] },
      { name: 'document_date', label: 'Fecha del documento', type: 'date' },
      { name: 'notes', label: 'Notas', type: 'textarea', wide: true },
    ],
    values: { original_filename: doc.original_filename, category_id: doc.category_id ?? '', document_date: doc.document_date ?? '', notes: doc.notes ?? '' },
    onSubmit: async (v) => {
      await api(scoped(`/documents/${doc.id}`), { method: 'PATCH', body: {
        original_filename: v.original_filename, category_id: v.category_id || null, document_date: v.document_date || null, notes: v.notes || null } });
      toast.success('Datos guardados.');
    },
  });
}

/** Vista previa + metadatos + acciones de un documento. `onChanged` se llama al cerrar si algo cambió. */
export async function openDocumentPreview(docId, { onChanged = () => {} } = {}) {
  let doc;
  try { doc = await api(scoped(`/documents/${docId}`)); } catch (err) { toast.error(err.message); return; }

  let changed = false; let page = 1; let total = 1; let objectUrl = null; let controller = null; let actual = false;
  const viewerBody = h('div', { class: 'viewer__body' });
  const pager = h('div', { class: 'viewer__pager' });
  const side = h('div', { class: 'viewer-side' });
  const title = h('h2', { class: 'dialog__title', id: 'pv-title' }, doc.original_filename);
  const dialog = h('dialog', { class: 'dialog dialog--preview', 'aria-labelledby': 'pv-title' },
    h('div', { class: 'preview__head' }, title, h('button', { class: 'btn btn--ghost btn--icon', type: 'button', 'aria-label': 'Cerrar vista previa', onclick: () => dialog.close() }, icon('x'))),
    h('div', { class: 'preview__grid' }, h('div', { class: 'viewer' }, viewerBody, pager), side));

  // ---------------------------------------------------------------- visor
  function revoke() { if (objectUrl) { URL.revokeObjectURL(objectUrl); objectUrl = null; } }
  async function loadPage() {
    if (!doc.previewable) {
      viewerBody.replaceChildren(h('div', { class: 'viewer__none' }, icon('file-text', { size: 40 }),
        h('p', {}, 'Este tipo de archivo no tiene vista previa.'),
        h('a', { class: 'btn btn--primary', href: downloadHref(doc.id), download: '', 'data-export': '' }, icon('download', { size: 18 }), 'Descargar para abrirlo')));
      pager.replaceChildren();
      return;
    }
    controller?.abort();
    controller = new AbortController();
    viewerBody.replaceChildren(h('div', { class: 'skeleton viewer__skeleton' }));
    try {
      const { blob, headers } = await fetchBlob(scoped(`/documents/${doc.id}/preview`, { page }), { signal: controller.signal });
      total = Number(headers.get('X-Total-Pages') ?? 1);
      revoke();
      objectUrl = URL.createObjectURL(blob);
      viewerBody.replaceChildren(h('img', { class: `viewer__img ${actual ? 'is-actual' : ''}`, src: objectUrl, alt: `Vista previa de ${doc.original_filename}, página ${page} de ${total}` }));
      renderPager();
    } catch (err) {
      if (err.name === 'AbortError') return;
      viewerBody.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: loadPage }, 'Reintentar')));
    }
  }
  function renderPager() {
    pager.replaceChildren(...[   // sin los botones de página cuando hay una sola (replaceChildren escribiría «null»)
      total > 1 ? h('button', { class: 'btn btn--secondary btn--sm', type: 'button', disabled: page <= 1, onclick: () => { page -= 1; loadPage(); } }, 'Anterior') : null,
      h('span', { class: 'viewer__count', 'aria-live': 'polite' }, `Página ${page} de ${total}`),
      total > 1 ? h('button', { class: 'btn btn--secondary btn--sm', type: 'button', disabled: page >= total, onclick: () => { page += 1; loadPage(); } }, 'Siguiente') : null,
      h('button', { class: 'btn btn--ghost btn--sm', type: 'button', 'aria-pressed': String(actual), onclick: () => { actual = !actual; loadPage(); } }, actual ? 'Ajustar al ancho' : 'Tamaño real'),
    ].filter(Boolean));
  }

  // ---------------------------------------------------------------- panel lateral
  async function refresh() {
    doc = await api(scoped(`/documents/${doc.id}`));
    title.textContent = doc.original_filename;
    renderSide();
  }
  async function act(call, okMessage) {
    try { await call(); changed = true; if (okMessage) toast.success(okMessage); await refresh(); } catch (err) { toast.error(err.message); }
  }
  const row = (label, value) => [h('dt', {}, label), h('dd', {}, value ?? '—')];

  function renderSide() {
    const review = doc.classification_status === 'needs_review';
    side.replaceChildren(...[
      h('dl', { class: 'meta' },
        ...row('Categoría', doc.category_name ?? 'Sin categoría'),
        ...row('Clasificación', h('span', { class: `badge ${doc.classification_status === 'classified' ? 'badge--success' : ''}` }, STATUS[doc.classification_status])),
        ...row('Tipo', `${KIND[doc.kind]} (.${doc.extension})`),
        ...row('Tamaño', formatBytes(doc.size_bytes)),
        ...row('Fecha del documento', doc.document_date ? formatDate(doc.document_date) : null),
        ...row('Subido', formatDateTime(doc.uploaded_at)),
        ...row('Notas', doc.notes)),
      review ? h('div', { class: 'alert alert--info', role: 'note' }, icon('info', { size: 18 }), h('div', {},
        h('p', {}, `Sugerida por reglas: ${doc.category_name}. Confírmala o cámbiala.`),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => act(() => api(scoped(`/documents/${doc.id}`), { method: 'PATCH', body: { category_id: doc.category_id } }), 'Clasificación confirmada.') }, 'Confirmar clasificación'))) : null,
      scanPanel(doc),
      h('section', { class: 'links', 'aria-label': 'Transacciones vinculadas' },
        h('div', { class: 'links__head' }, h('h3', {}, 'Transacciones vinculadas'),
          h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: link }, 'Vincular')),
        doc.transactions.length
          ? h('ul', { class: 'plain-list' }, doc.transactions.map((t) => h('li', {}, h('span', {}, `${TYPE[t.type]} ${t.ncf ?? '(sin NCF)'} · ${t.third_party_name}`),
            h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => act(() => api(scoped(`/documents/${doc.id}/transactions/${t.id}`), { method: 'DELETE' }), 'Vínculo quitado.') }, 'Quitar'),
            h('span', { class: 'plain-list__meta' }, `${formatDate(t.transaction_date)} · ${money(t.total_amount)}`))))
          : h('p', { class: 'note' }, 'Sin vincular a ninguna transacción.')),
      h('div', { class: 'preview__actions' },
        h('a', { class: 'btn btn--primary', href: downloadHref(doc.id), download: '', 'data-export': '' }, icon('download', { size: 18 }), 'Descargar'),
        doc.previewable ? h('a', { class: 'btn btn--secondary', href: downloadHref(doc.id, true), target: '_blank', rel: 'noopener' }, 'Abrir en otra pestaña') : null,
        doc.drive_url ? h('a', { class: 'btn btn--secondary', href: doc.drive_url, target: '_blank', rel: 'noopener' }, icon('cloud', { size: 18 }), 'Abrir en Google Drive') : null,
        h('button', { class: 'btn btn--secondary', type: 'button', onclick: edit }, 'Editar datos'),
        h('button', { class: 'btn btn--danger', type: 'button', onclick: remove }, 'Eliminar')),
    ].filter(Boolean));
  }

  async function link() {
    const tx = await pickTransaction();
    if (tx) await act(() => api(scoped(`/documents/${doc.id}/transactions`), { method: 'POST', body: { transaction_id: tx.id } }), 'Documento vinculado.');
  }

  async function edit() {
    if (await editDocumentData(doc)) { changed = true; await refresh(); }
  }

  async function remove() {
    const ok = await confirmDialog({
      title: 'Eliminar documento',
      message: `Se eliminará «${doc.original_filename}» y su archivo de forma definitiva. Las transacciones vinculadas se conservan. Esta acción no se puede deshacer.`,
      confirmLabel: 'Eliminar definitivamente', danger: true });
    if (!ok) return;
    try { await api(scoped(`/documents/${doc.id}`), { method: 'DELETE' }); toast.success('Documento eliminado.'); changed = true; dialog.close(); } catch (err) { toast.error(err.message); }
  }

  dialog.addEventListener('close', () => { controller?.abort(); revoke(); dialog.remove(); if (changed) onChanged(); });
  document.body.append(dialog);
  renderSide();
  dialog.showModal();
  loadPage();
}
