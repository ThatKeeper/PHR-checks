import { h } from '../core/dom.js';

let uid = 0;

/** Sugerencias debajo de un campo de texto, mientras se escribe (patrón ARIA combobox).
 *  - fetch(text, signal) → lista de opciones (puede ser síncrona o una promesa)
 *  - view(option) → { title, meta }
 *  - onPick(option): se eligió con ↵, Tab o un clic. onResults(options, text): llegó una respuesta.
 *  Teclado: ↑ ↓ para moverse, ↵ o Tab para aceptar, Esc para cerrar la lista (sin cerrar el diálogo). */
export function attachSuggest(input, { fetch, view, onPick, onResults = null, minLength = 1, delay = 140, autoSelect = true, openOnFocus = false }) {
  const id = `sg-${++uid}`;
  const list = h('ul', { class: 'suggest__list', id, role: 'listbox', hidden: true });
  const wrap = h('div', { class: 'suggest' });
  input.replaceWith(wrap);
  wrap.append(input, list);
  for (const [k, v] of Object.entries({ role: 'combobox', autocomplete: 'off', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': id })) input.setAttribute(k, v);

  let options = []; let active = -1; let timer = null; let controller = null;
  const isOpen = () => !list.hidden;
  function close() {
    list.hidden = true; active = -1;
    input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant');
  }
  function cancel() { clearTimeout(timer); controller?.abort(); controller = null; }
  function setActive(i) {
    active = i;
    [...list.children].forEach((el, n) => { el.setAttribute('aria-selected', String(n === i)); if (n === i) el.scrollIntoView({ block: 'nearest' }); });
    if (i >= 0) input.setAttribute('aria-activedescendant', `${id}-${i}`); else input.removeAttribute('aria-activedescendant');
  }
  function pick(option) { cancel(); close(); onPick(option); }
  function show(items) {
    options = items;
    if (!items.length || document.activeElement !== input) { close(); return; }
    list.replaceChildren(...items.map((o, i) => {
      const { title, meta } = view(o);
      const el = h('li', { class: 'suggest__item', role: 'option', id: `${id}-${i}`, 'aria-selected': 'false' }, h('span', { class: 'suggest__title' }, title), meta ? h('span', { class: 'suggest__meta' }, meta) : null);
      el.addEventListener('pointerdown', (e) => e.preventDefault()); // no quitar el foco al campo
      el.addEventListener('click', () => pick(o));
      return el;
    }));
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    setActive(autoSelect ? 0 : -1);
  }
  async function search() {
    const text = input.value.trim();
    cancel();
    if (text.length < minLength) { options = []; close(); onResults?.([], text); return; }
    const mine = new AbortController(); controller = mine;
    try {
      const items = await fetch(text, mine.signal);
      if (mine.signal.aborted || input.value.trim() !== text) return;      // ya se escribió otra cosa
      show(items);
      onResults?.(items, text);
    } catch { if (!mine.signal.aborted) close(); /* sin sugerencias: se escribe a mano */ }
  }
  input.addEventListener('input', (e) => { if (!e.isTrusted && !e.detail?.search) return; clearTimeout(timer); timer = setTimeout(search, delay); });
  input.addEventListener('focus', () => { if (openOnFocus) search(); });
  input.addEventListener('blur', () => { cancel(); close(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && !isOpen()) { e.preventDefault(); search(); return; }
    if (!isOpen()) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((active + 1) % options.length); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((active - 1 + options.length) % options.length); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey && active >= 0) { e.preventDefault(); e.stopPropagation(); pick(options[active]); }
    else if (e.key === 'Tab' && !e.shiftKey && active >= 0) pick(options[active]);
  });
  return { close, wrap, refresh: search };
}
