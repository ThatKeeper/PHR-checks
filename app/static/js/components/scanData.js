import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { scoped } from '../core/scope.js';
import { downloadFile } from '../core/download.js';
import { formatDate, money } from '../core/format.js';
import { toast } from './toast.js';

// Datos que el escáner guarda con cada documento, y los formatos en que se pueden sacar.
export const SCAN_FORMATS = [['pdf', 'PDF'], ['docx', 'Word (.docx)'], ['xlsx', 'Excel (.xlsx)'], ['csv', 'CSV'], ['json', 'JSON'], ['txt', 'Texto (.txt)']];
const FIELDS = [
  ['name', 'Emisor'], ['rnc', 'RNC o cédula'], ['ncf', 'NCF'], ['modified_ncf', 'NCF modificado'], ['date', 'Fecha'],
  ['subtotal', 'Subtotal'], ['exempt', 'Exento'], ['itbis', 'ITBIS'], ['tip', 'Propina legal'], ['other_taxes', 'ISC y otros impuestos'],
  ['itbis_withheld', 'ITBIS retenido'], ['isr_withheld', 'ISR retenido'], ['total', 'Total'],
];
const TEXT = new Set(['name', 'rnc', 'ncf', 'modified_ncf']);
// Se guardan como texto, tal como se leyeron: lo que no sea un número o una fecha se muestra sin tocar
const amount = (v) => (/^\d+(\.\d+)?$/.test(v) ? money(v) : v);
const show = (key, v) => (TEXT.has(key) ? v : key === 'date' ? (/^\d{4}-\d{2}-\d{2}$/.test(v) ? formatDate(v) : v) : amount(v));

export const dataHref = (id) => `/api/v1${scoped(`/documents/${id}/data`, { format: 'pdf', inline: true })}`;

/** Una línea con lo esencial (emisor, NCF y total), sin repetir lo que ya dice el nombre del archivo. */
export function scanSummary({ scan, original_filename: filename }) {
  const f = scan?.fields;
  return f ? [f.name, f.ncf, f.total && `Total ${amount(f.total)}`].filter((v) => v && !filename.includes(v)).join(' · ') : '';
}

/** Foto en miniatura de un escaneo; en los demás documentos, un icono del mismo tamaño. */
export function docThumb(doc) {
  const fallback = () => h('span', { class: 'doc-thumb doc-thumb--icon', 'aria-hidden': 'true' }, icon('file-text', { size: 20 }));
  if (!doc.scan) return fallback();
  const img = h('img', { class: 'doc-thumb', src: `/api/v1${scoped(`/documents/${doc.id}/thumbnail`)}`, alt: '', loading: 'lazy', width: 44, height: 56 });
  img.addEventListener('error', () => img.replaceWith(fallback()), { once: true });
  return img;
}

/** Panel «Datos escaneados»: los datos, los artículos y el documento para abrir o descargar. */
export function scanPanel(doc) {
  const { scan } = doc;
  if (!scan) return null;
  const title = h('h3', {}, 'Datos escaneados');
  if (!scan.fields) return h('section', { class: 'links', 'aria-label': 'Datos escaneados' }, h('div', { class: 'links__head' }, title), h('p', { class: 'note' }, 'Se guardó la foto sin leer sus datos.'));
  const found = FIELDS.filter(([key]) => scan.fields[key]);
  const format = h('select', { class: 'select', 'aria-label': 'Formato del documento de datos' }, SCAN_FORMATS.map(([v, l]) => h('option', { value: v }, l)));
  const download = async () => {
    try { await downloadFile(scoped(`/documents/${doc.id}/data`, { format: format.value }), `Datos de ${doc.original_filename.replace(/\.[^.]+$/, '')}.${format.value}`); } catch (err) { toast.error(err.message); }
  };
  return h('section', { class: 'links', 'aria-label': 'Datos escaneados' },
    h('div', { class: 'links__head' }, title, h('a', { class: 'btn btn--secondary btn--sm', 'data-export': '', href: dataHref(doc.id), target: '_blank', rel: 'noopener' }, icon('file-text', { size: 16 }), 'Abrir documento')),
    found.length ? h('dl', { class: 'meta' }, found.map(([key, label]) => [h('dt', {}, label), h('dd', {}, show(key, scan.fields[key]))]))
      : h('p', { class: 'note' }, 'No se reconocieron datos de factura; el documento incluye el texto leído.'),
    scan.items.length ? h('ul', { class: 'plain-list scan-items' }, scan.items.map((i) => h('li', {}, h('span', {}, i.description || 'Sin descripción'),
      h('span', { class: 'plain-list__meta' }, [i.quantity, i.unit_price && amount(i.unit_price)].filter(Boolean).join(' × '))))) : null,
    h('div', { class: 'toolbar scan-download', 'data-export': '' }, format, h('button', { class: 'btn btn--secondary', type: 'button', onclick: download }, icon('download', { size: 18 }), 'Descargar datos')));
}
