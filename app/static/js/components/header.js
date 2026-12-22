import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { toast } from './toast.js';
import { ambienceItem } from './ambience.js';
import { avatar } from './avatar.js';
import { state, canWrite, setClient, setClients, on } from '../core/state.js';
import { getThemePref, setThemePref, THEME_LABELS, getDensity, setDensity, DENSITY_LABELS } from '../core/theme.js';

export function createHeader({ clients, onMenu, onLogout, onSearch, onHelp }) {
  const menuBtn = h('button', { class: 'btn btn--ghost btn--icon', type: 'button', 'aria-controls': 'sidebar', 'aria-label': 'Abrir menú', onclick: onMenu }, icon('menu'));

  const crumb = h('span', { class: 'header__crumb' });
  const title = h('span', { class: 'header__title' });
  const heading = h('div', { class: 'header__heading' }, crumb, title);

  // Selector del cliente activo. El servidor valida el cliente en cada petición.
  const clientSelect = h('select', { class: 'select', id: 'client-select', disabled: true }, h('option', {}, 'Cargando clientes…'));
  clientSelect.addEventListener('change', () => setClient(clientSelect.value || null));
  async function loadClients() {
    try {
      showClients((await api('/clients?limit=200')).items);
    } catch {
      clientSelect.replaceChildren(h('option', { value: '' }, 'No se pudo cargar la lista'));
    }
  }
  function showClients(items) {
    setClients(items);
    if (!items.length) {
      clientSelect.replaceChildren(h('option', { value: '' }, 'Sin clientes todavía'));
      clientSelect.disabled = true;
      if (state.clientId) setClient(null);
      return;
    }
    clientSelect.replaceChildren(h('option', { value: '' }, 'Selecciona un cliente'), ...items.map((c) => h('option', { value: c.id }, c.legal_name)));
    clientSelect.disabled = false;
    if (state.clientId && !items.some((c) => c.id === state.clientId)) setClient(null); // archivado o eliminado
    clientSelect.value = state.clientId ?? '';
  }
  on('clients-changed', loadClients);
  on('client-change', () => { clientSelect.value = state.clientId ?? ''; });
  showClients(clients);
  const client = h('div', { class: 'header__client' },
    h('label', { class: 'sr-only', for: 'client-select' }, 'Cliente activo'), clientSelect);

  const statusText = h('span', { class: 'status__text' }, 'Conectado');
  const status = h('div', { class: 'status', role: 'status', 'data-state': 'ok' }, h('span', { class: 'status__dot', 'aria-hidden': 'true' }), statusText);

  // Menú de la persona (incluye el tema de la interfaz)
  const THEME_ICONS = { system: 'monitor', dark: 'moon', light: 'sun' };
  const themeItems = Object.entries(THEME_LABELS).map(([pref, label]) => h('button', {
    class: 'dropdown__item', type: 'button', role: 'menuitemradio', 'data-pref': pref,
    onclick: () => { setThemePref(pref); syncThemeItems(); },
  }, icon(THEME_ICONS[pref], { size: 18 }), label));
  function syncThemeItems() {
    const pref = getThemePref();
    themeItems.forEach((b) => b.setAttribute('aria-checked', String(b.dataset.pref === pref)));
  }
  syncThemeItems();
  window.addEventListener('phr:theme', syncThemeItems);
  const densityItems = Object.entries(DENSITY_LABELS).map(([value, label]) => h('button', {
    class: 'dropdown__item', type: 'button', role: 'menuitemradio', 'data-density': value,
    onclick: () => { setDensity(value); syncDensity(); },
  }, icon(value === 'compact' ? 'rows-compact' : 'rows', { size: 18 }), label));
  function syncDensity() {
    const d = getDensity();
    densityItems.forEach((b) => b.setAttribute('aria-checked', String(b.dataset.density === d)));
  }
  syncDensity();
  const menuName = h('span', {});
  const menu = h('div', { class: 'dropdown__menu', role: 'menu', hidden: true },
    h('div', { class: 'dropdown__label' }, h('span', { class: 'dropdown__hint' }, 'Sesión iniciada como'), menuName),
    h('div', { class: 'dropdown__sep', role: 'separator' }),
    h('div', { class: 'dropdown__hint dropdown__hint--pad' }, 'Apariencia'),
    themeItems,
    h('div', { class: 'dropdown__hint dropdown__hint--pad' }, 'Filas de las tablas'),
    densityItems,
    ambienceItem(),
    h('div', { class: 'dropdown__sep', role: 'separator' }),
    h('a', { class: 'dropdown__item', role: 'menuitem', href: '#/configuracion', onclick: () => setMenuOpen(false) }, icon('user', { size: 18 }), 'Mi perfil'),
    h('button', { class: 'dropdown__item', type: 'button', role: 'menuitem', onclick: () => { setMenuOpen(false); onSearch(); } },
      icon('search', { size: 18 }), 'Buscar una sección', h('kbd', {}, 'Ctrl K')),
    h('button', { class: 'dropdown__item', type: 'button', role: 'menuitem', onclick: () => { setMenuOpen(false); onHelp(); } },
      icon('keyboard', { size: 18 }), 'Atajos de teclado', h('kbd', {}, '?')),
    h('button', { class: 'dropdown__item dropdown__item--danger', type: 'button', role: 'menuitem', onclick: onLogout }, icon('log-out', { size: 18 }), 'Cerrar sesión'),
  );
  const userBtn = h('button', { class: 'user-btn', type: 'button', 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'aria-label': 'Tu cuenta' });
  function showUser() {
    const u = state.user;
    userBtn.replaceChildren(avatar(u), h('span', { class: 'user-btn__email' }, u.full_name || u.email), icon('chevron-down', { size: 16 }));
    menuName.replaceChildren(u.full_name || u.email, h('small', { class: 'cell-sub' }, u.full_name ? `${u.email} · ${u.role_name}` : u.role_name));
  }
  showUser();
  on('profile-change', showUser);
  const dropdown = h('div', { class: 'dropdown' }, userBtn, menu);

  function setMenuOpen(open, { returnFocus = false } = {}) {
    menu.hidden = !open;
    userBtn.setAttribute('aria-expanded', String(open));
    if (open) menu.querySelector('[role^="menuitem"]')?.focus();
    else if (returnFocus) userBtn.focus();
  }
  userBtn.addEventListener('click', () => setMenuOpen(menu.hidden));
  document.addEventListener('click', (e) => { if (!menu.hidden && !dropdown.contains(e.target)) setMenuOpen(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !menu.hidden) setMenuOpen(false, { returnFocus: true }); });

  // Navegación con flechas dentro del menú
  menu.addEventListener('keydown', (e) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    const items = [...menu.querySelectorAll('[role^="menuitem"]')];
    const i = items.indexOf(document.activeElement);
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 : (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    items[next].focus();
  });

  const searchBtn = h('button', { class: 'btn btn--ghost btn--icon header__search', type: 'button', 'aria-label': 'Buscar secciones y acciones', onclick: onSearch }, icon('search'));
  // Aviso cuando este cliente (o la cuenta entera) es solo para ver: nadie debe preguntarse por qué no aparece «Agregar»
  const readonlyFlag = h('span', { class: 'readonly-flag', title: 'Puedes ver los datos de este cliente, pero no crear, cambiar ni borrar nada.' }, icon('eye', { size: 14 }), 'Solo ver');
  const syncFlag = () => { readonlyFlag.hidden = canWrite(); };
  syncFlag();
  on('client-change', syncFlag);
  const element = h('header', { class: 'header' }, menuBtn, heading, h('div', { class: 'header__spacer' }), readonlyFlag, client, searchBtn, status, dropdown);

  // Conexión: consulta /health cada 30 s (cada 5 s mientras está caída, para avisar en cuanto vuelva).
  // Sin conexión se muestra una franja con texto: un punto rojo solo no basta para saber que no se guardará nada.
  const retryBtn = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => ping() }, 'Reintentar ahora');
  const netbar = h('div', { class: 'netbar', role: 'alert', hidden: true }, icon('circle-alert', { size: 16 }),
    h('span', {}, 'Sin conexión con el servidor. Lo que guardes no se registrará hasta que vuelva.'), retryBtn);
  let timer = null;
  let wasDown = false;
  function setStatus(ok) {
    status.dataset.state = ok ? 'ok' : 'error';
    statusText.textContent = ok ? 'Conectado' : 'Sin conexión';
    netbar.hidden = ok;
    if (ok && wasDown) toast.success('Conexión recuperada.');
    wasDown = !ok;
    clearTimeout(timer);
    timer = setTimeout(ping, ok ? 30000 : 5000);
  }
  async function ping() {
    try { await api('/health'); setStatus(true); } catch { setStatus(false); }
  }
  timer = setTimeout(ping, 30000);
  window.addEventListener('online', ping);
  window.addEventListener('offline', () => setStatus(false));

  return {
    element,
    netbar,
    menuButton: menuBtn,
    setTitle(route) {
      crumb.textContent = route.group ? `${route.group} /` : '';
      title.textContent = route.title;
    },
    setMenuLabel(label, expanded) {
      menuBtn.setAttribute('aria-label', label);
      menuBtn.setAttribute('aria-expanded', String(expanded));
    },
  };
}
