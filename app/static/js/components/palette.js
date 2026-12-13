// Paleta de comandos (Ctrl+K / ⌘K): busca secciones y acciones escribiendo unas letras.
// Usa <dialog> nativo (foco atrapado, Escape y fondo) y un listbox accesible con flechas.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

const norm = (t) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** items: [{ id, label, hint, icon, keywords, run }] */
export function createPalette(getItems) {
  let items = [];
  let shown = [];
  let active = 0;

  const input = h('input', {
    class: 'palette__input', type: 'text', placeholder: 'Busca una sección o acción…', autocomplete: 'off', spellcheck: 'false',
    role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'palette-list', 'aria-autocomplete': 'list', 'aria-label': 'Buscar',
  });
  const list = h('ul', { class: 'palette__list', id: 'palette-list', role: 'listbox', 'aria-label': 'Resultados' });
  const empty = h('p', { class: 'palette__empty', hidden: true }, 'Sin resultados. Prueba con otra palabra.');
  const dialog = h('dialog', { class: 'palette', 'aria-label': 'Buscar secciones y acciones' },
    h('div', { class: 'palette__search' }, icon('search', { size: 18 }), input, h('kbd', {}, 'Esc')),
    list, empty,
    h('div', { class: 'palette__foot' },
      h('span', {}, h('kbd', {}, '↑'), h('kbd', {}, '↓'), ' para moverte'),
      h('span', {}, h('kbd', {}, 'Enter'), ' para abrir'),
      h('span', { class: 'palette__foot-end' }, h('kbd', {}, 'Ctrl'), h('kbd', {}, 'K'), ' en cualquier momento')),
  );
  document.body.append(dialog);

  function score(item, q) {
    if (!q) return 1;
    const hay = norm(`${item.label} ${item.hint ?? ''} ${item.keywords ?? ''}`);
    const label = norm(item.label);
    const words = q.split(/\s+/).filter(Boolean);
    if (!words.every((w) => hay.includes(w))) return 0;
    return (label.startsWith(q) ? 3 : 0) + (label.includes(q) ? 2 : 0) + 1;
  }

  function render() {
    const q = norm(input.value.trim());
    shown = items.map((it) => [it, score(it, q)]).filter(([, sc]) => sc > 0).sort((a, b) => b[1] - a[1]).map(([it]) => it);
    active = Math.min(active, Math.max(0, shown.length - 1));
    list.replaceChildren(...shown.map((it, i) => {
      const li = h('li', { class: 'palette__item', role: 'option', id: `pal-${i}`, 'aria-selected': String(i === active) },
        h('span', { class: 'palette__icon' }, icon(it.icon ?? 'arrow-right', { size: 18 })),
        h('span', { class: 'palette__label' }, it.label, it.hint ? h('small', {}, it.hint) : null),
        i === active ? icon('corner-down-left', { size: 16, class: 'palette__enter' }) : null);
      li.addEventListener('pointermove', () => { if (active !== i) { active = i; render(); } });
      li.addEventListener('click', () => choose(i));
      return li;
    }));
    empty.hidden = shown.length > 0;
    input.setAttribute('aria-activedescendant', shown.length ? `pal-${active}` : '');
    list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }

  function choose(i) {
    const it = shown[i];
    if (!it) return;
    dialog.close();
    it.run();
  }

  input.addEventListener('input', () => { active = 0; render(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!shown.length) return;
      active = (active + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length;
      render();
    } else if (e.key === 'Enter') { e.preventDefault(); choose(active); }
  });
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });

  function open() {
    if (dialog.open) return;
    items = getItems();
    input.value = '';
    active = 0;
    render();
    dialog.showModal();
    input.focus();
  }

  // Atajos globales: Ctrl/⌘+K abre; "/" también, si no se está escribiendo en un campo.
  document.addEventListener('keydown', (e) => {
    const typing = e.target.closest?.('input, textarea, select, .cselect, [contenteditable="true"]');
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (dialog.open) dialog.close(); else open(); }
    else if (e.key === '/' && !typing && !document.querySelector('dialog[open]')) { e.preventDefault(); open(); }
  });

  return { open };
}
