import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

/* Lista desplegable con el estilo de la app, en lugar de la nativa del navegador.

   Mejora progresiva: el <select class="select"> original se queda en el documento (oculto), así que el resto del
   código no cambia: lee y asigna `.value`, escucha `change`, los formularios lo envían y la validación lo marca.
   Encima se dibuja un botón con el patrón ARIA "combobox de solo selección" y un listbox propio.
   Teclado: ↑ ↓ Inicio Fin para moverse, Intro/Espacio para elegir, Esc para cerrar, letras para saltar a una opción.
   Con más de SEARCH_FROM opciones aparece un campo para filtrar (p. ej. la lista de clientes). */

const SEARCH_FROM = 10;
const SIZER_MAX = 60;   // con más opciones no se calcula el ancho de la más larga (por rendimiento)
const proto = HTMLSelectElement.prototype;
const valueDesc = Object.getOwnPropertyDescriptor(proto, 'value');
const indexDesc = Object.getOwnPropertyDescriptor(proto, 'selectedIndex');
const enhanced = new WeakSet();
let uid = 0;
let openInstance = null;

const norm = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export function enhanceSelect(select) {
  if (enhanced.has(select) || select.multiple || select.size > 1 || select.closest('.cselect')) return;
  enhanced.add(select);
  const id = `cs-${++uid}`;
  const extra = [...select.classList].filter((c) => c !== 'select');

  const valueText = h('span', { class: 'cselect__text' });
  const sizer = h('span', { class: 'cselect__value' }, valueText);
  const button = h('button', {
    type: 'button', class: ['select', 'cselect__button', ...extra].join(' '), role: 'combobox',
    'aria-haspopup': 'listbox', 'aria-expanded': 'false', 'aria-controls': `${id}-list`,
  }, sizer, icon('chevron-down', { size: 16, class: 'cselect__chevron' }));
  const list = h('div', { class: 'cselect__list', role: 'listbox', id: `${id}-list`, tabindex: '-1' });
  const search = h('input', {
    class: 'input cselect__search', type: 'search', placeholder: 'Buscar…', autocomplete: 'off', spellcheck: 'false',
    role: 'combobox', 'aria-controls': `${id}-list`, 'aria-expanded': 'true', 'aria-autocomplete': 'list',
  });
  const empty = h('p', { class: 'cselect__empty', hidden: true }, 'Sin resultados');
  const menu = h('div', { class: 'cselect__menu', hidden: true }, h('div', { class: 'cselect__searchbox' }, icon('search', { size: 15 }), search), list, empty);
  const wrapper = h('div', { class: ['cselect', ...extra.map((c) => `cselect--${c.replace(/^select--/, '')}`)].join(' ') });

  select.replaceWith(wrapper);
  wrapper.append(select, button, menu);
  select.classList.add('cselect__native');
  select.tabIndex = -1;
  select.setAttribute('aria-hidden', 'true');

  // ---------------------------------------------------------------- nombre accesible (las <label for> del select)
  function syncName() {
    const labels = [...(select.labels ?? [])];
    labels.forEach((l, i) => { if (!l.id) l.id = `${id}-l${i}`; });
    if (labels.length) { button.setAttribute('aria-labelledby', labels.map((l) => l.id).join(' ')); button.removeAttribute('aria-label'); }
    else if (select.getAttribute('aria-label')) button.setAttribute('aria-label', select.getAttribute('aria-label'));
    for (const attr of ['aria-describedby', 'aria-invalid', 'aria-required']) {
      const v = select.getAttribute(attr);
      if (v === null) button.removeAttribute(attr); else button.setAttribute(attr, v);
    }
    if (select.required) button.setAttribute('aria-required', 'true');
    button.disabled = select.disabled;
    wrapper.classList.toggle('is-disabled', select.disabled);
  }

  // ---------------------------------------------------------------- opciones
  let items = [];       // { option, el, text }
  let active = -1;      // índice dentro de `visible`
  let visible = [];

  function optionsChanged() {
    const opts = [...select.options];
    items = opts.map((option, i) => {
      const text = option.textContent.trim();
      const el = h('div', { class: 'cselect__option', role: 'option', id: `${id}-o${i}`, 'aria-selected': 'false', 'aria-disabled': option.disabled ? 'true' : null },
        h('span', { class: 'cselect__label' }, text || ' '), icon('check', { size: 16, class: 'cselect__check' }));
      el.addEventListener('pointerdown', (e) => e.preventDefault()); // no robar el foco al botón o al buscador
      el.addEventListener('click', () => { if (!option.disabled) choose(option); });
      el.addEventListener('pointermove', () => setActive(visible.indexOf(el), false));
      return { option, el, text, key: norm(text) };
    });
    list.replaceChildren(...items.map((it) => it.el));
    // Ancho: el de la opción más larga, como la lista nativa (así el control no cambia de tamaño al elegir).
    sizer.replaceChildren(valueText, ...(items.length <= SIZER_MAX ? items.map((it) => h('span', { class: 'cselect__ghost', 'aria-hidden': 'true' }, it.text)) : []));
    wrapper.classList.toggle('has-search', items.length > SEARCH_FROM);
    refresh();
    if (!menu.hidden) filter();
  }

  function refresh() {
    const option = select.options[indexDesc.get.call(select)];
    valueText.textContent = option ? option.textContent.trim() : '';
    button.classList.toggle('is-placeholder', !option || option.value === '');
    for (const it of items) it.el.setAttribute('aria-selected', String(it.option === option));
    syncName();
  }

  function choose(option) {
    const changed = !option.selected;
    valueDesc.set.call(select, option.value);
    refresh();
    close(true);
    if (changed) {
      select.dispatchEvent(new Event('input', { bubbles: true }));
      select.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  // ---------------------------------------------------------------- abrir / cerrar
  const hasSearch = () => wrapper.classList.contains('has-search');
  const focusTarget = () => (hasSearch() ? search : button);

  function place() {
    const r = button.getBoundingClientRect();
    const vh = window.innerHeight;
    const below = vh - r.bottom - 12;
    const above = r.top - 12;
    const up = below < 220 && above > below;
    const max = Math.max(140, Math.min(340, up ? above : below));
    menu.style.minWidth = `${r.width}px`;
    menu.style.maxWidth = `${Math.max(r.width, Math.min(420, window.innerWidth - 16))}px`;
    menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - Math.max(r.width, menu.offsetWidth) - 8))}px`;
    menu.style.maxHeight = `${max}px`;
    if (up) { menu.style.top = 'auto'; menu.style.bottom = `${vh - r.top + 6}px`; }
    else { menu.style.bottom = 'auto'; menu.style.top = `${r.bottom + 6}px`; }
    menu.dataset.side = up ? 'top' : 'bottom';
  }

  function open() {
    if (select.disabled || !menu.hidden) return;
    if (openInstance && openInstance !== api) openInstance.close(false);
    openInstance = api;
    search.value = '';
    menu.hidden = false;
    menu.classList.remove('is-closing');
    filter();
    place();
    button.setAttribute('aria-expanded', 'true');
    wrapper.classList.add('is-open');
    const current = visible.findIndex((el) => el.getAttribute('aria-selected') === 'true');
    setActive(current >= 0 ? current : firstEnabled(0, 1), true);
    if (hasSearch()) search.focus({ preventScroll: true });
    document.addEventListener('pointerdown', onOutside, true);
    window.addEventListener('resize', onViewport);
    window.addEventListener('scroll', onScroll, true);
  }

  function close(returnFocus) {
    if (menu.hidden) return;
    if (openInstance === api) openInstance = null;
    button.setAttribute('aria-expanded', 'false');
    button.removeAttribute('aria-activedescendant');
    search.removeAttribute('aria-activedescendant');
    wrapper.classList.remove('is-open');
    document.removeEventListener('pointerdown', onOutside, true);
    window.removeEventListener('resize', onViewport);
    window.removeEventListener('scroll', onScroll, true);
    if (returnFocus) button.focus({ preventScroll: true });
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { menu.hidden = true; return; }
    menu.classList.add('is-closing');
    setTimeout(() => { if (menu.classList.contains('is-closing')) { menu.hidden = true; menu.classList.remove('is-closing'); } }, 120);
  }

  const onOutside = (e) => { if (!wrapper.contains(e.target)) close(false); };
  const onViewport = () => close(false);
  const onScroll = (e) => { if (!menu.contains(e.target)) close(false); };

  // ---------------------------------------------------------------- filtro y elemento activo
  function filter() {
    const q = norm(search.value.trim());
    visible = [];
    for (const it of items) {
      const show = !q || it.key.includes(q);
      it.el.hidden = !show;
      if (show) visible.push(it.el);
    }
    empty.hidden = visible.length > 0;
    if (q) setActive(firstEnabled(0, 1), true);
  }

  function firstEnabled(from, step) {
    for (let i = from; i >= 0 && i < visible.length; i += step) if (visible[i].getAttribute('aria-disabled') !== 'true') return i;
    return -1;
  }

  function setActive(index, scroll) {
    if (index < 0 || index === active && visible[index]?.classList.contains('is-active')) return;
    visible.forEach((el) => el.classList.remove('is-active'));
    active = index;
    const el = visible[index];
    if (!el) return;
    el.classList.add('is-active');
    focusTarget().setAttribute('aria-activedescendant', el.id);
    if (scroll) el.scrollIntoView({ block: 'nearest' });
  }

  // ---------------------------------------------------------------- teclado
  let typed = '';
  let typedTimer;
  function typeahead(ch) {
    typed += norm(ch);
    clearTimeout(typedTimer);
    typedTimer = setTimeout(() => { typed = ''; }, 600);
    const pool = menu.hidden ? items.map((it) => it.el) : visible;
    const start = typed.length === 1 ? (menu.hidden ? items.findIndex((it) => it.option.selected) : active) + 1 : 0;
    const order = [...pool.slice(start), ...pool.slice(0, start)];
    const hit = order.find((el) => el.getAttribute('aria-disabled') !== 'true' && items.find((it) => it.el === el).key.startsWith(typed));
    if (!hit) return;
    if (menu.hidden) choose(items.find((it) => it.el === hit).option);
    else setActive(visible.indexOf(hit), true);
  }

  function onKey(e) {
    const isOpen = !menu.hidden;
    const k = e.key;
    if (!isOpen) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(k) || (k === 'ArrowDown' && e.altKey)) { e.preventDefault(); open(); return; }
      if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); typeahead(k); }
      return;
    }
    if (k === 'ArrowDown') { e.preventDefault(); const n = firstEnabled(active + 1, 1); setActive(n >= 0 ? n : active, true); }
    else if (k === 'ArrowUp') { e.preventDefault(); if (e.altKey) { pick(); return; } const n = firstEnabled(active - 1, -1); setActive(n >= 0 ? n : active, true); }
    else if (k === 'Home' && e.target === button) { e.preventDefault(); setActive(firstEnabled(0, 1), true); }
    else if (k === 'End' && e.target === button) { e.preventDefault(); setActive(firstEnabled(visible.length - 1, -1), true); }
    else if (k === 'PageDown') { e.preventDefault(); const n = firstEnabled(Math.min(active + 8, visible.length - 1), -1); setActive(n, true); }
    else if (k === 'PageUp') { e.preventDefault(); const n = firstEnabled(Math.max(active - 8, 0), 1); setActive(n, true); }
    else if (k === 'Enter' || (k === ' ' && e.target === button)) { e.preventDefault(); pick(); }
    else if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }   // no cierra el diálogo que lo contiene
    else if (k === 'Tab') { pick(false); }
    else if (e.target === button && k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); typeahead(k); }
  }
  function pick(returnFocus = true) {
    const el = visible[active];
    const it = el && items.find((x) => x.el === el);
    if (it && !it.option.disabled) {
      if (!returnFocus) { valueDesc.set.call(select, it.option.value); refresh(); close(false); select.dispatchEvent(new Event('input', { bubbles: true })); select.dispatchEvent(new Event('change', { bubbles: true })); }
      else choose(it.option);
    } else close(returnFocus);
  }

  button.addEventListener('click', () => (menu.hidden ? open() : close(true)));
  button.addEventListener('keydown', onKey);
  search.addEventListener('keydown', onKey);
  search.addEventListener('input', filter);
  search.addEventListener('blur', () => setTimeout(() => { if (!wrapper.contains(document.activeElement)) close(false); }, 0));
  button.addEventListener('blur', () => setTimeout(() => { if (!menu.hidden && !wrapper.contains(document.activeElement)) close(false); }, 0));
  // Una <label for> o un `.focus()` del código apuntan al select oculto: el foco pasa al botón.
  select.addEventListener('focus', () => button.focus());
  select.addEventListener('change', refresh);
  select.form?.addEventListener('reset', () => setTimeout(refresh, 0));

  // El código existente asigna `select.value = …` sin evento: se intercepta para actualizar el texto visible.
  Object.defineProperty(select, 'value', { configurable: true, get() { return valueDesc.get.call(this); }, set(v) { valueDesc.set.call(this, v); refresh(); } });
  Object.defineProperty(select, 'selectedIndex', { configurable: true, get() { return indexDesc.get.call(this); }, set(v) { indexDesc.set.call(this, v); refresh(); } });

  new MutationObserver((records) => {
    if (records.some((r) => r.type === 'childList' || r.type === 'characterData' || r.target !== select)) optionsChanged();
    else syncName();
  }).observe(select, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['disabled', 'aria-invalid', 'aria-describedby', 'aria-label', 'required', 'selected', 'label'] });

  const api = { close };
  optionsChanged();
  return wrapper;
}

/** Mejora los <select class="select"> presentes y los que se añadan después (las vistas se pintan dinámicamente). */
export function autoEnhanceSelects(root = document.body) {
  const scan = (node) => {
    if (node.nodeType !== 1) return;
    if (node.matches('select.select')) enhanceSelect(node);
    else node.querySelectorAll?.('select.select').forEach(enhanceSelect);
  };
  scan(root);
  new MutationObserver((records) => {
    for (const r of records) r.addedNodes.forEach(scan);
  }).observe(root, { childList: true, subtree: true });
}
