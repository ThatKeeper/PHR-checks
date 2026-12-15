import { h } from '../core/dom.js';
import { icon, logo } from '../core/icons.js';
import { NAV } from '../core/nav.js';
import { state, setGroupOpen, isDesktop } from '../core/state.js';

export function createSidebar({ onCloseDrawer, onRequestExpand, onSearch, onToggleTheme }) {
  const links = new Map(); // path -> <a>
  const groups = new Map(); // id -> { li, button, list, paths }

  function buildLink(item) {
    const a = h('a', { class: 'nav__item', href: `#${item.path}`, 'data-tooltip': item.label },
      icon(item.icon), h('span', { class: 'nav__label' }, item.label));
    links.set(item.path, a);
    return h('li', {}, a);
  }

  function buildGroup(item) {
    const listId = `grp-${item.id}`;
    const subLinks = item.children.map((c) => {
      const a = h('a', { class: 'nav__subitem', href: `#${c.path}` }, c.label);
      links.set(c.path, a);
      return h('li', {}, a);
    });
    const list = h('ul', { class: 'nav__sub' }, subLinks);
    // Envoltorio animable: la altura pasa de 0 a la natural con grid-template-rows (sin medir en JS).
    const wrap = h('div', { class: 'nav__subwrap', id: listId }, list);
    const button = h('button', {
      class: 'nav__item', type: 'button', 'aria-controls': listId, 'data-tooltip': item.label,
      onclick: () => {
        if (isDesktop() && state.collapsed) {
          onRequestExpand(); // al contraer, tocar un grupo expande el menú y abre el grupo
          setGroupOpen(item.id, true);
        } else {
          setGroupOpen(item.id, !state.openGroups.has(item.id));
        }
        sync();
      },
    }, icon(item.icon), h('span', { class: 'nav__label' }, item.label), icon('chevron-right', { size: 16, class: 'nav__chevron' }));
    const li = h('li', { class: 'nav__group' }, button, wrap);
    groups.set(item.id, { li, button, wrap, paths: item.children.map((c) => c.path) });
    return li;
  }

  function sync() {
    for (const [id, g] of groups) {
      const open = state.openGroups.has(id);
      g.li.dataset.open = String(open);
      g.button.setAttribute('aria-expanded', String(open));
      g.wrap.inert = !open;   // cerrado: fuera del orden de tabulación y del lector de pantalla
    }
    placeIndicator();
  }

  // Marca de la sección activa: una sola regla de tinta azul que se desliza hasta la entrada actual.
  const indicator = h('li', { class: 'nav__indicator', role: 'presentation', 'aria-hidden': 'true' });
  let activePath = null;
  function indicatorTarget() {
    const link = links.get(activePath);
    if (!link) return null;
    for (const [id, g] of groups) {
      if (!g.paths.includes(activePath)) continue;
      const collapsed = isDesktop() && state.collapsed;
      return state.openGroups.has(id) && !collapsed ? link : g.button;
    }
    return link;
  }
  function placeIndicator() {
    const target = indicatorTarget();
    if (!target || !navList.isConnected) { indicator.style.opacity = '0'; return; }
    const top = target.getBoundingClientRect().top - navList.getBoundingClientRect().top;
    const sub = target.classList.contains('nav__subitem');
    indicator.style.opacity = '1';
    indicator.style.height = `${target.offsetHeight - 16}px`;
    indicator.style.transform = `translate(${sub ? 28 : 0}px, ${top + 8}px)`;
  }

  const navList = h('ul', { class: 'nav' }, NAV.map((item) => (item.children ? buildGroup(item) : buildLink(item))));
  navList.prepend(indicator);
  // La posición cambia mientras un grupo se abre o el menú se contrae: se sigue cuadro a cuadro.
  new ResizeObserver(() => placeIndicator()).observe(navList);
  const themeBtn = h('button', { class: 'btn btn--ghost btn--icon theme-btn', type: 'button', onclick: onToggleTheme });
  const closeBtn = h('button', { class: 'btn btn--ghost btn--icon sidebar__close', type: 'button', 'aria-label': 'Cerrar menú', onclick: onCloseDrawer }, icon('x'));
  const element = h('aside', { class: 'sidebar', id: 'sidebar', 'aria-label': 'Navegación principal' },
    h('div', { class: 'sidebar__top' },
      h('span', { class: 'brand-mark', 'aria-hidden': 'true' }, logo()),
      h('span', { class: 'sidebar__name' }, 'PHR Consultas', h('small', {}, 'Servidor local')),
      closeBtn,
    ),
    h('nav', { class: 'sidebar__nav', 'aria-label': 'Secciones' }, navList),
    h('div', { class: 'sidebar__foot' },
      h('button', { class: 'sidebar__search', type: 'button', onclick: onSearch, 'aria-label': 'Buscar secciones y acciones (Ctrl+K)', 'aria-keyshortcuts': 'Control+K' },
        icon('search', { size: 16 }), h('span', {}, 'Buscar…'), h('kbd', {}, 'Ctrl K')),
      themeBtn,
    ),
  );
  function syncTheme() {
    const light = document.documentElement.dataset.theme === 'light';
    themeBtn.replaceChildren(icon(light ? 'moon' : 'sun', { size: 18 }));
    themeBtn.setAttribute('aria-label', light ? 'Cambiar a tema oscuro' : 'Cambiar a tema claro');
    themeBtn.dataset.tooltip = light ? 'Tema oscuro' : 'Tema claro';
  }
  window.addEventListener('phr:theme', syncTheme);
  syncTheme();
  sync();

  return {
    element,
    firstFocusable: () => element.querySelector('a, button:not(.sidebar__close)'),
    relayout: placeIndicator,
    setActive(path) {
      activePath = path;
      for (const [p, a] of links) {
        if (p === path) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
      }
      for (const [id, g] of groups) {
        const active = g.paths.includes(path);
        g.li.dataset.active = String(active);
        if (active && !state.openGroups.has(id)) setGroupOpen(id, true);
      }
      sync();
    },
  };
}
