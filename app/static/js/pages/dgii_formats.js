import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, upload, ApiError } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { money, formatDate } from '../core/format.js';
import { downloadFile } from '../core/download.js';
import { pageHeader } from '../components/page.js';
import { periodControl } from '../components/toolbar.js';
import { withClient } from '../components/guard.js';
import { totalsView } from '../components/crud.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';

const KINDS = {
  606: { title: 'Formato 606', what: 'Compras de bienes y servicios', source: 'Compras y gastos', link: '#/contabilidad/gastos' },
  607: { title: 'Formato 607', what: 'Ventas de bienes y servicios', source: 'Ventas', link: '#/contabilidad/ventas' },
  608: { title: 'Formato 608', what: 'Comprobantes anulados', source: 'Comprobantes anulados', link: '#/impuestos/anulados' },
};
const TYPE_LABEL = { sale: 'Venta', purchase: 'Compra', expense: 'Gasto' };

async function download(kind, format) {
  try {
    await downloadFile(scoped(`/taxes/${kind}/download`, withPeriod({ format })), `${kind}.${format}`);
  } catch (err) { toast.error(err.message); }
}

function issuesTable(rows, caption) {
  const shown = rows.slice(0, 25);
  return h('div', { class: 'stack stack--tight' },
    h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
      h('caption', { class: 'sr-only' }, caption),
      h('thead', {}, h('tr', {}, ['Fecha', 'NCF', 'Tercero', 'Qué falta'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', {}, shown.map((i) => h('tr', {}, h('td', {}, formatDate(i.transaction_date)), h('td', {}, i.ncf ?? '—'),
        h('td', {}, i.third_party_name ?? '—'), h('td', {}, i.reason)))))),
    rows.length > shown.length ? h('p', { class: 'note' }, `…y ${rows.length - shown.length} más. El Excel de control los lista todos.`) : null);
}

function formatCard(kind, check) {
  const k = KINDS[kind];
  const t = check.totals_included;
  const figures = kind === '608'
    ? [{ label: 'Comprobantes listos', value: String(check.rows_included) }, { label: 'Por corregir', value: String(check.rows_omitted) }]
    : [{ label: 'Comprobantes listos', value: String(check.rows_included) }, { label: 'Por corregir', value: String(check.rows_omitted) },
      { label: 'Monto facturado', value: money(t.billed) }, { label: 'ITBIS facturado', value: money(t.itbis) },
      ...(kind === '606' ? [{ label: 'ITBIS por adelantar', value: money(t.itbis_advance) }] : [])];
  const ready = check.txt_ready;
  const status = check.rows_included === 0 && check.rows_omitted === 0
    ? h('p', { class: 'note' }, `Sin registros en el período: preséntalo en cero en la Oficina Virtual (Declaraciones en cero → ${kind}).`)
    : null;
  return h('section', { class: 'card' },
    h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, `${k.title} · ${k.what}`),
      h('p', {}, `Se arma con ${k.source.toLowerCase()} del período`, check.period ? ` ${check.period.slice(0, 4)}-${check.period.slice(4)}` : '', '.'))),
    h('div', { class: 'card__body stack' },
      totalsView(figures), status,
      ...check.notes.map((n) => h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }), h('span', {}, n))),
      check.rows_omitted ? h('details', { class: 'reference', open: check.rows_omitted <= 5 },
        h('summary', {}, `${check.rows_omitted} comprobante${check.rows_omitted === 1 ? '' : 's'} no entra${check.rows_omitted === 1 ? '' : 'n'} al TXT hasta corregirlo`),
        issuesTable(check.issues, `Comprobantes por corregir del ${kind}`), h('p', { class: 'note' }, 'Corrígelos en ', h('a', { href: k.link }, k.source), '.')) : null,
      check.warnings.length ? h('details', { class: 'reference' }, h('summary', {}, `${check.warnings.length} aviso${check.warnings.length === 1 ? '' : 's'} para revisar`),
        issuesTable(check.warnings, `Avisos del ${kind}`)) : null,
      h('div', { class: 'toolbar' },
        h('button', { class: 'btn btn--primary', type: 'button', disabled: !ready, 'data-export': '', onclick: () => download(kind, 'txt'),
          title: ready ? 'Archivo listo para la Oficina Virtual' : 'Elige un solo mes con al menos un comprobante válido' },
        icon('download', { size: 18 }), 'TXT para la DGII'),
        h('button', { class: 'btn btn--secondary', type: 'button', 'data-export': '', onclick: () => download(kind, 'xlsx') }, icon('file-text', { size: 18 }), 'Excel de control'))));
}

async function importExcel(onDone) {
  let file = null;
  let password = '';
  const previewed = await openForm({
    title: 'Importar control en Excel',
    description: 'Tu control «RELACIÓN 606» (.xlsm), o un Excel de control que hayas descargado aquí (606, 607 o 608). Primero verás una vista previa; no se guarda nada hasta confirmar. La contraseña solo se usa para abrir el archivo y no se guarda.',
    submitLabel: 'Ver vista previa',
    fields: [
      { name: 'file', label: 'Archivo de Excel', type: 'file', required: true, extensions: ['xlsx', 'xlsm'] },
      { name: 'password', label: 'Contraseña de apertura (si tiene)', type: 'password', autocomplete: 'off' },
    ],
    onSubmit: async (values, { setStatus }) => {
      file = values.file[0];
      password = values.password ?? '';
      setStatus('Leyendo el archivo…', 0);
      const preview = await send(true, (p) => setStatus(p < 100 ? `Subiendo… ${p} %` : 'Leyendo el archivo…', p));
      file.preview = preview;
    },
  });
  if (!previewed || !file?.preview) return;

  async function send(dryRun, onProgress) {
    const form = new FormData();
    form.append('file', file);
    if (password) form.append('password', password);
    form.append('dry_run', dryRun ? 'true' : 'false');
    return upload(scoped('/dgii/import'), form, { onProgress });
  }

  const p = file.preview;
  const confirm = h('button', { class: 'btn btn--primary', type: 'button', disabled: !p.rows_valid }, `Importar ${p.rows_valid} registro${p.rows_valid === 1 ? '' : 's'}`);
  const cancel = h('button', { class: 'btn btn--secondary', type: 'button' }, 'Cancelar');
  const dialog = h('dialog', { class: 'dialog dialog--form dialog--wide', 'aria-labelledby': 'imp-title' },
    h('div', { class: 'dialog__body' },
      h('h2', { class: 'dialog__title', id: 'imp-title' }, `Vista previa · formato ${p.kind} · hoja «${p.sheet}»`),
      totalsView([
        { label: 'Filas leídas', value: String(p.rows_read) }, { label: 'Se importarán', value: String(p.rows_valid) },
        { label: 'Ya existían', value: String(p.rows_duplicate) }, { label: 'Con errores', value: String(p.rows_error) },
        ...(p.directory_rows ? [{ label: 'Contribuyentes (hoja BD)', value: String(p.directory_rows) }] : []),
      ]),
      p.preview.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, ['Fila', 'Fecha', 'NCF', 'Tercero', 'Registro', 'Total'].map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', {}, p.preview.map((r) => h('tr', {}, h('td', {}, String(r.line)), h('td', {}, formatDate(r.date)), h('td', {}, r.ncf),
          h('td', {}, r.name ?? '—'), h('td', {}, TYPE_LABEL[r.type] ?? 'Anulado'), h('td', { class: 'is-num' }, r.total ? money(r.total) : '—')))))) : null,
      p.errors.length ? h('details', { class: 'reference', open: true }, h('summary', {}, 'Filas que no se importarán'),
        h('ul', { class: 'notes' }, p.errors.slice(0, 30).map((e) => h('li', {}, `Fila ${e.line}${e.ncf ? ` (${e.ncf})` : ''}: ${e.reason}`)))) : null,
      h('p', { class: 'note' }, 'Los registros entran como compras (tipo 09) o gastos (los demás tipos) del cliente activo, con su auditoría. Un NCF que ya existe se omite.')),
    h('div', { class: 'dialog__actions' }, cancel, confirm));
  cancel.addEventListener('click', () => dialog.close());
  confirm.addEventListener('click', async () => {
    confirm.disabled = true; confirm.classList.add('is-loading');
    try {
      const done = await send(false);
      toast.success(`Importados ${done.created} registros${done.directory ? ` y ${done.directory.added} contribuyentes nuevos` : ''}.`);
      dialog.close();
      onDone();
    } catch (err) {
      confirm.disabled = false; confirm.classList.remove('is-loading');
      toast.error(err instanceof ApiError ? err.message : 'No se pudo importar.');
    }
  });
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

export const dgiiFormatsPage = withClient((view, { signal }) => {
  const body = h('div', { class: 'stack', 'aria-live': 'polite' });
  view.append(
    pageHeader('Formatos 606 · 607 · 608', 'Valida, descarga el TXT para la Oficina Virtual o el Excel de control, e importa tus controles en Excel.'),
    periodControl(),
    h('div', { class: 'toolbar' }, h('div', { class: 'toolbar__spacer' }),
      h('button', { class: 'btn btn--secondary', type: 'button', 'data-write': '', onclick: () => importExcel(load) }, icon('upload', { size: 18 }), 'Importar Excel')),
    body,
    h('ul', { class: 'notes' },
      h('li', {}, 'El TXT es mensual: elige un solo mes en el período. Para otros rangos puedes descargar el Excel de control.'),
      h('li', {}, 'Antes del primer envío, pasa el TXT por la «Herramienta de Pre-validación» de la DGII.'),
      h('li', {}, 'Fecha límite: día 15 del mes siguiente (Norma General 07-2018). Sin operaciones, se presentan en cero.')));

  async function load() {
    body.replaceChildren(...[0, 1, 2].map(() => h('div', { class: 'skeleton skeleton--card' })));
    try {
      const checks = await Promise.all(['606', '607', '608'].map((k) => api(scoped(`/taxes/${k}/check`, withPeriod()), { signal })));
      body.replaceChildren(...checks.map((c) => formatCard(c.kind, c)));
    } catch (err) {
      if (err.name === 'AbortError') return;
      body.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message),
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
    }
  }
  load();
});
