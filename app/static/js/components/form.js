import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { confirmDialog } from './dialog.js';
import { money } from '../core/format.js';

let uid = 0;
const MONEY_RE = /^-?\d+(\.\d{1,2})?$/;
const DECIMAL_RE = /^-?\d+(\.\d{1,3})?$/;

function buildItems(field, id) {
  // Repetidor de líneas (descripción, cantidad, precio) para cotizaciones.
  const list = h('div', { class: 'items' });
  const addBtn = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => addRow() }, icon('plus', { size: 16 }), 'Agregar línea');
  const rows = [];
  function addRow(v = {}) {
    const desc = h('input', { class: 'input', type: 'text', 'aria-label': 'Descripción', placeholder: 'Descripción', value: v.description ?? '' });
    const qty = h('input', { class: 'input', type: 'text', inputmode: 'decimal', 'aria-label': 'Cantidad', placeholder: 'Cantidad', value: v.quantity ?? '1' });
    const price = h('input', { class: 'input', type: 'text', inputmode: 'decimal', 'aria-label': 'Precio unitario', placeholder: 'Precio unitario', value: v.unit_price ?? '' });
    const remove = h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => { row.remove(); rows.splice(rows.indexOf(entry), 1); } }, 'Quitar');
    const row = h('div', { class: 'items__row' }, desc, qty, price, remove);
    const entry = { desc, qty, price };
    rows.push(entry);
    list.append(row);
  }
  (field.default ?? [{}]).forEach(addRow);
  return {
    input: addBtn,
    node: h('div', {}, list, addBtn),
    get: () => rows.map((r) => ({ description: r.desc.value.trim(), quantity: r.qty.value.trim().replace(/,/g, ''), unit_price: r.price.value.trim().replace(/,/g, '') })),
    set: (items) => { list.replaceChildren(); rows.length = 0; (items?.length ? items : [{}]).forEach(addRow); },
  };
}

function buildFile(field, id) {
  // Zona de arrastrar y soltar sobre un <input type=file> nativo (accesible con teclado y táctil).
  const input = h('input', { type: 'file', id, name: field.name, class: 'dropzone__input', multiple: field.multiple ? true : undefined, accept: field.accept });
  const names = h('ul', { class: 'dropzone__files' });
  const box = h('div', { class: 'dropzone' },
    h('p', { class: 'dropzone__text' }, field.multiple ? 'Arrastra los archivos aquí o elígelos:' : 'Arrastra el archivo aquí o elígelo:'), input, names);
  const refresh = () => names.replaceChildren(...Array.from(input.files).map((f) => h('li', {}, `${f.name} · ${(f.size / 1048576).toFixed(2)} MB`)));
  input.addEventListener('change', refresh);
  for (const ev of ['dragenter', 'dragover']) box.addEventListener(ev, (e) => { e.preventDefault(); box.classList.add('is-over'); });
  for (const ev of ['dragleave', 'drop']) box.addEventListener(ev, () => box.classList.remove('is-over'));
  box.addEventListener('drop', (e) => { e.preventDefault(); if (e.dataTransfer?.files?.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event('change', { bubbles: true })); } });
  return { input, node: box, get: () => Array.from(input.files), set: () => {} };
}

function buildControl(field, id) {
  if (field.type === 'items') return buildItems(field, id);
  if (field.type === 'file') return buildFile(field, id);
  const common = { id, name: field.name, class: field.type === 'select' ? 'select' : 'input' };
  let input;
  if (field.type === 'textarea') input = h('textarea', { ...common, class: 'input input--area', rows: 3 });
  else if (field.type === 'select') input = h('select', common, field.options.map((o) => h('option', { value: o.value }, o.label)));
  else if (field.type === 'date') input = h('input', { ...common, type: 'date' });
  else if (field.type === 'password') input = h('input', { ...common, type: 'password', autocomplete: field.autocomplete ?? 'off', spellcheck: 'false' });
  else input = h('input', { ...common, type: 'text', inputmode: field.type === 'money' || field.type === 'number' ? 'decimal' : undefined, autocomplete: 'off' });
  return {
    input, node: input,
    get: () => input.value,
    set: (v) => { input.value = v ?? ''; },
  };
}

function buildSection(field) {
  // Encabezado que agrupa campos del formulario (no envía ningún valor).
  const wrap = h('div', { class: 'field field--wide field--section' },
    h('h3', { class: 'form-section__title' }, field.label), field.help ? h('p', { class: 'form-section__help' }, field.help) : null);
  const control = { input: wrap, node: wrap, get: () => '', set: () => {} };
  return { field, wrap, control, visible: true, section: true, value: () => '', setError() {} };
}

function buildField(field) {
  if (field.type === 'section') return buildSection(field);
  const id = `f-${++uid}`;
  const control = buildControl(field, id);
  const error = h('p', { class: 'field__error', id: `${id}-e`, hidden: true });
  const help = field.help ? h('p', { class: 'field__help', id: `${id}-h` }, field.help) : null;
  const label = h('label', { class: 'field__label', for: id }, field.label,
    field.required ? h('span', { class: 'field__req', 'aria-hidden': 'true' }, ' *') : null);
  // Importes: se repite la cifra ya formateada (RD$ 1,250,000.00) para detectar a simple vista un cero de más.
  const echo = field.type === 'money' ? h('p', { class: 'field__echo', 'aria-hidden': 'true' }) : null;
  if (echo) {
    const refresh = () => {
      const v = String(control.get() ?? '').trim().replace(/[,\s]/g, '');
      echo.textContent = MONEY_RE.test(v) && Number(v) !== 0 ? money(v) : '';
      echo.classList.toggle('is-neg', v.startsWith('-'));
    };
    control.input.addEventListener('input', refresh);
    control.refreshEcho = refresh;
  }
  const wrap = h('div', { class: `field ${field.wide ? 'field--wide' : ''}` }, label, control.node, echo, help, error);
  control.input.setAttribute?.('aria-describedby', [help && `${id}-h`, `${id}-e`].filter(Boolean).join(' '));
  return {
    field, wrap, control, visible: true,
    value: () => control.get(),
    setError(message) {
      error.textContent = message ?? '';
      error.hidden = !message;
      control.input.setAttribute?.('aria-invalid', message ? 'true' : 'false');
    },
  };
}

function normalize(field, raw) {
  if (field.type === 'items' || field.type === 'file' || field.type === 'password') return raw ?? '';
  const text = String(raw ?? '').trim();
  if (field.type === 'money' || field.type === 'number') return text.replace(/[,\s]/g, '');
  return text;
}

function validate(field, value) {
  if (field.type === 'file') {
    if (!value.length) return field.required ? 'Selecciona al menos un archivo.' : null;
    const allowed = (field.extensions ?? []).map((e) => e.toLowerCase());
    for (const f of value) {
      const ext = f.name.includes('.') ? f.name.split('.').pop().toLowerCase() : '';
      if (allowed.length && !allowed.includes(ext)) return `«${f.name}»: tipo no permitido. Se aceptan: ${allowed.join(', ').toUpperCase()}.`;
      if (field.maxBytes && f.size > field.maxBytes) return `«${f.name}» supera el límite de ${Math.round(field.maxBytes / 1048576)} MB.`;
    }
    return null;
  }
  if (field.type === 'items') {
    if (!value.length || value.some((i) => !i.description || !i.quantity || i.unit_price === '')) return 'Completa descripción, cantidad y precio en cada línea.';
    return null;
  }
  if (!value) return field.required ? 'Este campo es obligatorio.' : null;
  if (field.type === 'money' && !MONEY_RE.test(value.replace(/^-/, field.allowNegative ? '-' : '#'))) return 'Escribe un importe válido, con hasta 2 decimales.';
  if (field.type === 'number' && !DECIMAL_RE.test(value)) return 'Escribe un número válido.';
  return null;
}

/** Abre un formulario modal. `onSubmit(values)` debe lanzar ApiError si el servidor rechaza los datos.
 *  Devuelve una promesa con true si se guardó. */
export function openForm({ title, description = null, fields, values = {}, submitLabel = 'Guardar', onSubmit, wide = false, prepare = null }) {
  return new Promise((resolve) => {
    const titleId = `form-title-${++uid}`;
    const controls = fields.map(buildField);
    controls.forEach((c) => { c.control.set(values[c.field.name] ?? c.field.default ?? ''); c.control.refreshEcho?.(); });
    prepare?.(controls);

    const alertBox = h('div', { class: 'alert alert--danger', role: 'alert', hidden: true });
    const statusText = h('span', {});
    const progress = h('progress', { max: '100', value: '0', hidden: true });
    const statusBox = h('div', { class: 'form__status', 'aria-live': 'polite', hidden: true }, statusText, progress);
    const setStatus = (text, percent = null) => {
      statusBox.hidden = !text;
      statusText.textContent = text ?? '';
      progress.hidden = percent === null;
      if (percent !== null) progress.value = percent;
    };
    const cancel = h('button', { class: 'btn btn--secondary', type: 'button' }, 'Cancelar');
    const submit = h('button', { class: 'btn btn--primary', type: 'submit', title: 'Ctrl + Enter' }, submitLabel);
    const form = h('form', { class: 'form', novalidate: true },
      h('div', { class: 'form-grid' }, controls.map((c) => c.wrap)), statusBox, alertBox,
      h('div', { class: 'dialog__actions dialog__actions--flush' }, cancel, submit));
    const dialog = h('dialog', { class: `dialog dialog--form ${wide ? 'dialog--wide' : ''}`, 'aria-labelledby': titleId },
      h('div', { class: 'dialog__body' }, h('h2', { class: 'dialog__title', id: titleId }, title),
        description ? h('p', { class: 'dialog__text' }, description) : null, form));

    let dirty = false;
    const all = () => Object.fromEntries(controls.filter((c) => !c.section).map((c) => [c.field.name, normalize(c.field, c.value())]));
    function applyVisibility() {
      const current = all();
      for (const c of controls) {
        c.visible = !c.field.showIf || c.field.showIf(current);
        c.wrap.hidden = !c.visible;
      }
    }
    form.addEventListener('input', () => { dirty = true; applyVisibility(); });
    form.addEventListener('change', () => { dirty = true; applyVisibility(); });
    applyVisibility();

    async function requestClose() {
      if (!dirty || await confirmDialog({ title: 'Descartar cambios', message: 'Tienes cambios sin guardar. Si cierras, se perderán.', confirmLabel: 'Descartar', cancelLabel: 'Seguir editando', danger: true })) dialog.close('cancel');
    }
    cancel.addEventListener('click', requestClose);
    // Ctrl/⌘ + Enter guarda desde cualquier campo (también desde las notas)
    form.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); form.requestSubmit(); } });
    dialog.addEventListener('cancel', (e) => { e.preventDefault(); requestClose(); });
    dialog.addEventListener('close', () => { dialog.remove(); resolve(dialog.returnValue === 'saved'); });

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      alertBox.hidden = true;
      controls.forEach((c) => c.setError(null));
      const current = all();
      let firstInvalid = null;
      for (const c of controls) {
        if (!c.visible || c.section) continue;
        const message = validate(c.field, current[c.field.name]);
        if (message) { c.setError(message); firstInvalid ||= c; }
      }
      if (firstInvalid) { firstInvalid.control.input.focus(); return; }

      const body = {};
      for (const c of controls) if (c.visible && !c.section) body[c.field.name] = current[c.field.name];
      submit.disabled = true; submit.classList.add('is-loading');
      try {
        await onSubmit(body, { setStatus });
        dialog.close('saved');
      } catch (err) {
        submit.disabled = false; submit.classList.remove('is-loading'); setStatus(null);
        const unmatched = [];
        for (const d of err.details ?? []) {
          const target = controls.find((c) => !c.section && (d.field === c.field.name || d.field?.startsWith(`${c.field.name}.`)));
          if (target) { target.setError(d.message); firstInvalid ||= target; } else unmatched.push(d.message);
        }
        if (firstInvalid) firstInvalid.control.input.focus();
        if (!firstInvalid || unmatched.length) {
          alertBox.replaceChildren(icon('circle-alert', { size: 18 }), h('span', {}, unmatched.join(' ') || err.message));
          alertBox.hidden = false;
        }
      }
    });

    document.body.append(dialog);
    dialog.showModal();
    controls.find((c) => c.visible && !c.section)?.control.input.focus();
  });
}
