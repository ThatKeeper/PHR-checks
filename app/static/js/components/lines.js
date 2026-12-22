import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { money, plain } from '../core/format.js';
import { attachSuggest } from './suggest.js';

export const CATEGORIES = [
  { value: 'merchandise', label: 'Mercancía para la venta' }, { value: 'raw_material', label: 'Materia prima e insumos' },
  { value: 'packaging', label: 'Empaques y materiales' }, { value: 'in_process', label: 'Producto en proceso' },
  { value: 'finished', label: 'Producto terminado' }, { value: 'in_transit', label: 'Inventario en tránsito' },
];
export const cleanNumber = (v) => String(v ?? '').trim().replace(/[,\s]/g, '').replace(/^RD\$/i, '');
const NUMBER = /^\d+(\.\d{1,6})?$/;
const same = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();

export const searchItems = async (q, signal) => (await api(scoped('/inventory', { q, limit: 8 }), { signal })).items;

/** Editor de artículos de una venta, compra o gasto. Cada línea busca en el inventario mientras se escribe:
 *  en una compra, lo que no existe se crea; en una venta, se avisa si no hay existencia.
 *  `kind()` devuelve sale | purchase | expense (en el escáner puede cambiar). onChange(total) avisa del nuevo total.
 *  `scan`: en el escáner una venta también crea en el inventario lo que falta. */
export function linesEditor({ kind, onChange = null, scan = false }) {
  const list = h('div', { class: 'lines', role: 'group', 'aria-label': 'Artículos' });
  const sum = h('output', { class: 'lines__sum tabular' });
  const addBtn = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => addRow({}, true) }, icon('plus', { size: 16 }), 'Agregar artículo');
  let rows = [];

  const amountOf = (r) => {
    const q = cleanNumber(r.qty.value); const p = cleanNumber(r.price.value);
    return NUMBER.test(q) && NUMBER.test(p) ? Math.round(Number(q) * Number(p) * 100 + 1e-7) / 100 : 0;
  };
  const filled = (r) => r.desc.value.trim() || cleanNumber(r.price.value);
  const total = () => Math.round(rows.reduce((acc, r) => acc + amountOf(r), 0) * 100) / 100;

  function describe(r) {
    const text = r.desc.value.trim();
    const type = kind();
    let status = ''; let tone = 'muted';
    r.category.hidden = true;
    if (type === 'none') status = '';
    else if (text && !r.track.checked) status = 'No mueve el inventario.';
    else if (r.item) {
      const stock = Number(r.item.quantity); const qty = Number(cleanNumber(r.qty.value)) || 0;
      if (type === 'sale') {
        const short = !r.saved && qty > stock;
        status = short ? `Solo hay ${plain(stock, 3)} ${r.item.unit}: ${scan ? 'al registrar podrás cubrir lo que falta' : 'no alcanza'}.` : `${r.item.code} · hay ${plain(stock, 3)} ${r.item.unit}; se descontará de la existencia.`;
        tone = short ? 'warn' : 'ok';
      } else { status = `${r.item.code} · hay ${plain(stock, 3)} ${r.item.unit}; se sumará a la existencia.`; tone = 'ok'; }
    } else if (text && type === 'purchase') { status = 'Artículo nuevo: se creará en el inventario como'; tone = 'new'; r.category.hidden = false; }
    else if (text && type === 'sale' && scan) { status = 'No está en el inventario: se creará y se descontará, como'; tone = 'new'; r.category.hidden = false; }
    else if (text) status = 'No está en el inventario: se registra sin mover existencia.';
    r.status.textContent = status; r.status.dataset.tone = tone;
    r.amount.textContent = money(amountOf(r));
  }
  function refresh(notify = true) {
    rows.forEach(describe);
    const t = total();
    sum.textContent = t ? `Suma de los artículos (sin ITBIS): ${money(t)}` : '';
    if (notify) onChange?.(t);
  }

  function addRow(v = {}, focus = false) {
    const r = { item: v.item ?? null, itemId: v.item_id ?? null, saved: Boolean(v.saved) };
    r.desc = h('input', { class: 'input', type: 'text', 'aria-label': 'Artículo', placeholder: 'Artículo o servicio', maxlength: '300', value: v.description ?? '' });
    r.qty = h('input', { class: 'input is-num', type: 'text', inputmode: 'decimal', 'aria-label': 'Cantidad', placeholder: 'Cant.', value: v.quantity ? (Number.isNaN(Number(v.quantity)) ? v.quantity : String(Number(v.quantity))) : v.quantity === '' ? '' : '1' });
    r.price = h('input', { class: 'input is-num', type: 'text', inputmode: 'decimal', 'aria-label': 'Precio unitario sin ITBIS', placeholder: 'Precio', value: v.unit_price ?? '' });
    r.amount = h('output', { class: 'lines__amount tabular' });
    r.track = h('input', { type: 'checkbox', checked: v.track !== false });
    r.category = h('select', { class: 'select--native', 'aria-label': 'Clase de inventario', hidden: true }, CATEGORIES.map((c) => h('option', { value: c.value }, c.label)));
    r.category.value = v.category ?? 'merchandise';
    r.status = h('span', { class: 'lines__status', 'aria-live': 'polite' });
    const remove = h('button', { class: 'btn btn--ghost btn--sm btn--icon', type: 'button', 'aria-label': 'Quitar artículo', title: 'Quitar', onclick: () => { r.el.remove(); rows = rows.filter((x) => x !== r); refresh(); list.dispatchEvent(new Event('input', { bubbles: true })); } }, icon('x', { size: 16 }));
    r.el = h('div', { class: 'lines__row' }, h('div', { class: 'lines__desc' }, r.desc), r.qty, r.price, r.amount, remove,
      h('div', { class: 'lines__info' }, h('label', { class: 'check check--compact' }, r.track, 'Inventario'), r.status, r.category));
    const pick = (item) => {
      r.item = item; r.itemId = item.id; r.desc.value = item.name;
      if (!cleanNumber(r.price.value)) { const p = kind() === 'sale' ? item.sale_price : item.unit_cost; if (Number(p)) r.price.value = p; }
      refresh(); r.qty.focus(); r.qty.select();
      list.dispatchEvent(new Event('input', { bubbles: true }));
    };
    attachSuggest(r.desc, {
      minLength: 1, delay: 120, autoSelect: false, fetch: searchItems, onPick: pick,
      view: (i) => ({ title: i.name, meta: `${i.code} · hay ${plain(i.quantity, 3)} ${i.unit} · ${money(kind() === 'sale' ? i.sale_price : i.unit_cost)}` }),
      onResults: (items, text) => { const exact = items.find((i) => same(i.name, text) || same(i.code, text)); if (exact) { r.item = exact; r.itemId = exact.id; refresh(); } },
    });
    r.desc.addEventListener('input', (e) => { if (e.isTrusted && r.item && !same(r.item.name, r.desc.value)) { r.item = null; r.itemId = null; } });
    r.el.addEventListener('input', () => { r.saved = false; refresh(); });
    r.el.addEventListener('change', () => refresh());
    r.price.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) { e.preventDefault(); if (rows[rows.length - 1] === r && filled(r)) addRow({}, true); } });
    rows.push(r);
    list.append(r.el);
    if (r.itemId && !r.item) {      // línea ya guardada: trae la existencia actual del artículo
      api(scoped(`/inventory/${r.itemId}/movements`, { limit: 1 })).then((d) => { r.item = d.item; refresh(false); }).catch(() => {});
    }
    refresh(false);
    if (focus) r.desc.focus();
  }

  return {
    input: addBtn,
    node: h('div', { class: 'lines-box' }, list, h('div', { class: 'lines__foot' }, addBtn, sum)),
    total,
    draft: () => rows.map((r) => ({ description: r.desc.value, quantity: r.qty.value, unit_price: r.price.value, item_id: r.itemId, item: r.item, track: r.track.checked, category: r.category.value, saved: r.saved })),
    refresh: () => refresh(false),
    get: () => rows.filter(filled).map((r) => ({
      description: r.desc.value.trim(), quantity: cleanNumber(r.qty.value), unit_price: cleanNumber(r.price.value),
      item_id: r.track.checked ? r.itemId : null, track: r.track.checked, category: r.category.value,
    })),
    set: (values) => { list.replaceChildren(); rows = []; (values || []).forEach((v) => addRow(v)); refresh(false); },
    validate: (values) => {
      const bad = values.findIndex((v) => !v.description || !NUMBER.test(v.quantity) || Number(v.quantity) <= 0 || !NUMBER.test(v.unit_price));
      return bad < 0 ? null : `Artículo ${bad + 1}: completa la descripción, una cantidad mayor que cero y el precio.`;
    },
  };
}
