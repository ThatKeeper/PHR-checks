import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { money, formatDate, plain } from '../core/format.js';
import { crudPage } from '../components/crud.js';
import { openForm } from '../components/form.js';
import { attachSuggest } from '../components/suggest.js';
import { cleanNumber, searchItems } from '../components/lines.js';
import { toast } from '../components/toast.js';

const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const QTY = /^\d+(\.\d{1,3})?$/;

/** Materiales del lote: cada fila busca un artículo del inventario. */
function materialsControl(onChange) {
  const list = h('div', { class: 'lines' });
  let rows = [];
  const add = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => addRow({}, true) }, icon('plus', { size: 16 }), 'Agregar material');
  function addRow(v = {}, focus = false) {
    const r = { item: v.item ?? null, id: v.item_id ?? null };
    r.name = h('input', { class: 'input', type: 'text', 'aria-label': 'Material', placeholder: 'Harina, envases…', value: v.name ?? '' });
    r.qty = h('input', { class: 'input is-num', type: 'text', inputmode: 'decimal', 'aria-label': 'Cantidad', placeholder: 'Cant.', value: v.quantity ? String(Number(v.quantity)) : '' });
    r.status = h('span', { class: 'lines__status' });
    const remove = h('button', { class: 'btn btn--ghost btn--sm btn--icon', type: 'button', 'aria-label': 'Quitar material', onclick: () => { r.el.remove(); rows = rows.filter((x) => x !== r); onChange(); } }, icon('x', { size: 16 }));
    r.el = h('div', { class: 'lines__row lines__row--material' }, h('div', { class: 'lines__desc' }, r.name), r.qty, remove, h('div', { class: 'lines__info' }, r.status));
    const paint = () => {
      const qty = Number(cleanNumber(r.qty.value)) || 0;
      if (!r.item) { r.status.textContent = r.name.value.trim() && !r.id ? 'Elige un artículo de la lista.' : ''; r.status.dataset.tone = 'warn'; return; }
      const short = qty > Number(r.item.quantity);
      r.status.textContent = short ? `Solo hay ${plain(r.item.quantity, 3)} ${r.item.unit}.` : `Hay ${plain(r.item.quantity, 3)} ${r.item.unit} · costo ${money(qty * Number(r.item.unit_cost))}`;
      r.status.dataset.tone = short ? 'warn' : 'ok';
    };
    attachSuggest(r.name, { minLength: 1, fetch: searchItems, view: (i) => ({ title: i.name, meta: `${i.code} · hay ${plain(i.quantity, 3)} ${i.unit} · ${money(i.unit_cost)}` }),
      onPick: (i) => { r.item = i; r.id = i.id; r.name.value = i.name; paint(); onChange(); r.qty.focus(); } });
    r.name.addEventListener('input', (e) => { if (e.isTrusted) { r.item = null; r.id = null; } });
    r.el.addEventListener('input', () => { paint(); onChange(); });
    rows.push(r); list.append(r.el);
    if (r.id && !r.item) api(scoped(`/inventory/${r.id}/movements`, { limit: 1 })).then((d) => { r.item = d.item; paint(); onChange(); }).catch(() => {});
    paint();
    if (focus) r.name.focus();
  }
  return {
    input: add, node: h('div', { class: 'lines-box' }, list, h('div', { class: 'lines__foot' }, add)),
    cost: () => rows.reduce((sum, r) => sum + (r.item ? (Number(cleanNumber(r.qty.value)) || 0) * Number(r.item.unit_cost) : 0), 0),
    get: () => rows.filter((r) => r.name.value.trim() || r.qty.value.trim()).map((r) => ({ item_id: r.id, quantity: cleanNumber(r.qty.value) })),
    draft: () => rows.map((r) => ({ item_id: r.id, name: r.name.value, quantity: cleanNumber(r.qty.value) })),
    set: (values) => { list.replaceChildren(); rows = []; (values?.length ? values : [{}]).forEach((v) => addRow(v)); },
    validate: (v) => (!v.length ? 'Agrega al menos un material.' : v.some((m) => !m.item_id) ? 'Elige cada material de la lista del inventario.' : v.some((m) => !QTY.test(m.quantity) || !Number(m.quantity)) ? 'Escribe la cantidad de cada material.' : null),
  };
}

async function editor(preset, { reload }) {
  let materials; let product = preset ? { id: preset.item_id, name: preset.item_name } : null;
  let labor; let overhead; let quantity;
  const costs = h('p', { class: 'lines__sum tabular', 'aria-live': 'polite' });
  const paint = () => {
    if (!labor) return;
    const n = (c) => Number(cleanNumber(c.value())) || 0;
    const total = materials.cost() + n(labor) + n(overhead);
    costs.textContent = total ? `Costo estimado del lote: ${money(total.toFixed(2))}${n(quantity) ? ` · ${money((total / n(quantity)).toFixed(2))} por unidad` : ''}` : '';
  };
  materials = materialsControl(paint);
  const saved = await openForm({
    title: 'Registrar producción', wide: true, submitLabel: 'Registrar lote',
    description: 'Los materiales salen del inventario a su costo promedio y el producto terminado entra con el costo total del lote.',
    values: { order_date: today(), item: product?.name, materials: preset?.materials, quantity: preset ? String(Number(preset.quantity)) : '', labor_cost: preset?.labor_cost, overhead_cost: preset?.overhead_cost },
    fields: [
      { name: 'item', label: 'Producto terminado', type: 'text', required: true, placeholder: 'Pan sobao 1 lb', help: 'Si no existe, se crea en el inventario.' },
      { name: 'quantity', label: 'Cantidad producida', type: 'number', required: true },
      { name: 'order_date', label: 'Fecha', type: 'date', required: true },
      { name: 'lot', label: 'Lote', type: 'text' },
      { type: 'section', label: 'Materiales consumidos', help: 'Materia prima y empaques, según la receta.' },
      { name: 'materials', label: 'Materiales', type: 'custom', control: materials, wide: true },
      { type: 'section', label: 'Otros costos del lote', help: 'Pasan de gasto a costo del producto. Registra también la nómina y los servicios en Gastos.' },
      { name: 'labor_cost', label: 'Mano de obra directa', type: 'money', default: '0.00' },
      { name: 'overhead_cost', label: 'Costos indirectos (CIF)', type: 'money', default: '0.00', help: 'Energía, gas, mantenimiento, limpieza de planta…' },
      { name: 'notes', label: 'Notas', type: 'textarea', wide: true },
    ],
    prepare: (controls) => {
      const get = (name) => controls.find((c) => c.field.name === name);
      labor = get('labor_cost'); overhead = get('overhead_cost'); quantity = get('quantity');
      const item = get('item');
      attachSuggest(item.control.input, { minLength: 1, autoSelect: false, fetch: searchItems, view: (i) => ({ title: i.name, meta: `${i.code} · hay ${plain(i.quantity, 3)} ${i.unit}` }),
        onPick: (i) => { product = i; item.control.set(i.name); } });
      item.control.input.addEventListener('input', (e) => { if (e.isTrusted) product = null; });
      get('materials').wrap.append(costs);
      for (const c of [labor, overhead, quantity]) c.wrap.addEventListener('input', paint);
      paint();
    },
    onSubmit: async (v) => {
      const res = await api(scoped('/production'), { method: 'POST', body: {
        order_date: v.order_date, lot: v.lot || null, quantity: v.quantity, materials: v.materials, labor_cost: v.labor_cost || '0.00', overhead_cost: v.overhead_cost || '0.00',
        notes: v.notes || null, ...(product?.id && product.name === v.item ? { item_id: product.id } : { item_name: v.item }) } });
      for (const w of res.warnings) toast.info(w.message);
      toast.success(`Lote registrado: ${plain(res.item.quantity, 3)} ${res.item.unit} a ${money(res.item.unit_cost)} cada uno.`);
    },
  });
  if (saved) reload();
}

export const productionPage = crudPage({
  endpoint: '/production', title: 'Producción', itemName: 'Lote', masculine: true, addLabel: 'Registrar producción', usesPeriod: true, editable: false,
  subtitle: 'Convierte materias primas y empaques en producto terminado, con el costo real de cada lote.',
  searchPlaceholder: 'Buscar por producto o lote', emptyTitle: 'No hay lotes en este período',
  emptyText: 'Registra un lote: descuenta los materiales y da entrada al producto con su costo.',
  editor, extraActions: (row, ctx) => [{ label: 'Repetir', onClick: () => editor(row, ctx) }],
  columns: [
    { label: 'Fecha', cell: (r) => formatDate(r.order_date) },
    { label: 'Producto', cell: (r) => h('span', {}, r.item_name, r.lot ? h('small', { class: 'cell-sub' }, `Lote ${r.lot}`) : null, h('small', { class: 'cell-sub' }, r.materials.map((m) => `${plain(m.quantity, 3)} ${m.unit} de ${m.name}`).join(', '))) },
    { label: 'Cantidad', align: 'right', cell: (r) => `${plain(r.quantity, 3)} ${r.unit}` },
    { label: 'Materiales', align: 'right', cell: (r) => money(r.materials_cost) }, { label: 'MOD + CIF', align: 'right', cell: (r) => money((Number(r.labor_cost) + Number(r.overhead_cost)).toFixed(2)) },
    { label: 'Costo total', align: 'right', cell: (r) => money(r.total_cost) }, { label: 'Costo unitario', align: 'right', cell: (r) => money(r.unit_cost) },
  ],
  fields: [],
  totals: (d) => [{ label: 'Lotes', value: String(d.totals.count) }, { label: 'Materiales', value: money(d.totals.materials_cost) }, { label: 'Mano de obra', value: money(d.totals.labor_cost) },
    { label: 'Costos indirectos', value: money(d.totals.overhead_cost) }, { label: 'Costo de producción', value: money(d.totals.total_cost) }],
  deleteText: (r) => `Se deshará el lote de ${r.item_name}: los materiales vuelven al inventario y se retiran ${plain(r.quantity, 3)} ${r.unit} del producto. Solo se puede si no se han vendido.`,
});
