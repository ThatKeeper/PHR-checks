// Barra inferior para el celular: lo que se hace con una mano (sobre todo, escanear comprobantes).
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

const TABS = [
  ['/dashboard', 'Inicio', 'home'],
  ['/documentos/escaner', 'Escanear', 'camera'],
  ['/contabilidad/ventas', 'Ventas', 'trending-up'],
  ['/documentos/archivo', 'Archivo', 'folder'],
];

export function createTabbar({ onMore }) {
  const links = TABS.map(([path, label, ic]) => h('a', { class: 'tabbar__item', href: `#${path}`, 'data-path': path }, icon(ic, { size: 22 }), label));
  const more = h('button', { class: 'tabbar__item', type: 'button', onclick: onMore, 'aria-label': 'Más secciones' }, icon('menu', { size: 22 }), 'Más');
  const element = h('nav', { class: 'tabbar', 'aria-label': 'Accesos principales' }, links, more);
  return {
    element,
    setActive(path) { links.forEach((a) => { if (a.dataset.path === path) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); }); },
  };
}
