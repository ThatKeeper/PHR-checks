import { h } from './dom.js';
import { api, setCsrfToken } from './api.js';
import { state, can, canWrite, setClients, setCollapsed, isDesktop, desktopQuery, on } from './state.js';
import { purgeDrafts } from './drafts.js';
import { ROUTES } from './nav.js';
import { createRouter } from './router.js';
import { createSidebar } from '../components/sidebar.js';
import { createHeader } from '../components/header.js';
import { toast } from '../components/toast.js';
import { createPalette } from '../components/palette.js';
import { toggleTheme } from './theme.js';
import { installShortcuts } from '../components/shortcuts.js';
import { ambienceOn, decorateApp, season, setAmbience } from '../components/ambience.js';
import { createTabbar } from '../components/tabbar.js';
import { autoEnhanceSelects } from '../components/select.js';

// Secciones visitadas hace poco: la paleta las muestra primero (solo rutas, nunca datos).
const RECENT_KEY = 'phr.recent';
const readRecent = () => { try { return JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch { return []; } };
function pushRecent(path) {
  const list = [path, ...readRecent().filter((p) => p !== path)].slice(0, 5);
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(list)); } catch { /* sin almacenamiento */ }
}
import { placeholderPage } from '../pages/placeholder.js';
import { renderSettings } from '../pages/settings.js';
import { clientsPage } from '../pages/clients.js';
import { transactionsPage } from '../pages/transactions.js';
import { inventoryPage, assetsPage, liabilitiesPage, equityPage, cashflowPage } from '../pages/modules.js';
import { statementsPage } from '../pages/statements.js';
import { taxesPage } from '../pages/taxes.js';
import { dgiiFormatsPage } from '../pages/dgii_formats.js';
import { voidedPage } from '../pages/voided.js';
import { taxpayersPage } from '../pages/taxpayers.js';
import { accountsPage } from '../pages/accounts.js';
import { creditPage } from '../pages/credit.js';
import { productionPage } from '../pages/production.js';
import { quotationsPage } from '../pages/quotations.js';
import { dashboardPage } from '../pages/dashboard.js';
import { documentsPage } from '../pages/documents.js';
import { scannerPage } from '../pages/scanner.js';

const PAGES = {
  '/dashboard': dashboardPage,
  '/documentos/archivo': documentsPage,
  '/documentos/escaner': scannerPage,
  '/clientes': clientsPage,
  '/contabilidad/ventas': transactionsPage('sale'),
  '/contabilidad/compras': transactionsPage('purchase'),
  '/contabilidad/gastos': transactionsPage('expense'),
  '/contabilidad/inventario': inventoryPage,
  '/contabilidad/produccion': productionPage,
  '/contabilidad/creditos': creditPage,
  '/contabilidad/cuentas': accountsPage,
  '/contabilidad/activos-fijos': assetsPage,
  '/contabilidad/pasivos': liabilitiesPage,
  '/contabilidad/patrimonio': equityPage,
  '/finanzas/estados-financieros': statementsPage,
  '/finanzas/flujo-de-caja': cashflowPage,
  '/impuestos': taxesPage,
  '/impuestos/formatos': dgiiFormatsPage,
  '/impuestos/anulados': voidedPage,
  '/impuestos/contribuyentes': taxpayersPage,
  '/cotizaciones': quotationsPage,
  '/configuracion': renderSettings,
};

const root = document.getElementById('app');

function showBootError(err) {
  root.removeAttribute('aria-busy');
  root.replaceChildren(
    h('div', { class: 'boot__panel', role: 'alert' },
      h('p', {}, err?.message ?? 'No se pudo cargar la aplicación.'),
      h('button', { class: 'btn btn--primary', type: 'button', onclick: () => window.location.reload() }, 'Reintentar'),
    ),
  );
}

async function logout() {
  try {
    await api('/auth/logout', { method: 'POST' });
  } catch (err) {
    if (err.status !== 401) { toast.error(err.message); return; }
  }
  window.location.assign('/login');
}

function buildApp(me, clients) {
  state.user = me.user;
  state.sessionId = me.session.id;
  setClients(clients);
  purgeDrafts();
  // Se ocultan los controles que esta persona no puede usar con el cliente activo (el servidor además los rechaza siempre).
  const syncAccess = () => {
    document.body.classList.toggle('is-readonly', !canWrite());
    document.body.classList.toggle('no-export', !can('export'));
  };
  syncAccess();
  on('client-change', syncAccess);

  const shell = h('div', { class: 'shell' });
  const scrim = h('div', { class: 'scrim', 'aria-hidden': 'true' });
  const content = h('main', { class: 'content', id: 'main', tabindex: '-1' });

  // Paleta de comandos: secciones + acciones rápidas
  const recentFirst = () => {
    const recent = readRecent();
    const rank = (r) => { const i = recent.indexOf(r.path); return i === -1 ? 99 : i; };
    return [...ROUTES].sort((a, b) => rank(a) - rank(b));
  };
  const palette = createPalette(() => [
    ...recentFirst().map((r) => ({
      id: r.path, label: r.title, hint: r.group ? `${r.group}: ${r.description ?? ''}` : r.description, icon: r.icon,
      keywords: r.path.replaceAll('/', ' ').replaceAll('-', ' '), run: () => { location.hash = `#${r.path}`; },
    })),
    { id: 'help', label: 'Ver atajos de teclado', hint: 'Moverte sin el ratón', icon: 'keyboard', keywords: 'teclado ayuda shortcuts', run: () => shortcuts.help() },
    { id: 'theme', label: document.documentElement.dataset.theme === 'light' ? 'Cambiar a tema oscuro' : 'Cambiar a tema claro',
      hint: 'Apariencia de la aplicación', icon: document.documentElement.dataset.theme === 'light' ? 'moon' : 'sun', keywords: 'tema modo noche dia claro oscuro', run: toggleTheme },
    ...(season ? [{ id: 'ambience', label: ambienceOn() ? 'Quitar la decoración de temporada' : 'Poner la decoración de temporada', hint: season.label, icon: 'sparkles', keywords: 'navidad nieve fiesta adornos', run: () => setAmbience(!ambienceOn()) }] : []),
    { id: 'menu', label: isDesktop() && !state.collapsed ? 'Contraer el menú lateral' : 'Mostrar el menú lateral', hint: 'Más espacio para trabajar',
      icon: 'panel-left', keywords: 'sidebar barra lateral', run: onMenuClick },
    { id: 'reload', label: 'Actualizar los datos de esta sección', hint: 'Vuelve a pedirlos al servidor', icon: 'rotate-cw', keywords: 'recargar refrescar', run: () => router.refresh() },
    { id: 'logout', label: 'Cerrar sesión', hint: me.user.email, icon: 'log-out', keywords: 'salir', run: logout },
  ]);

  const sidebar = createSidebar({
    onCloseDrawer: () => setDrawer(false, true),
    onRequestExpand: () => setCollapsedUi(false),
    onSearch: () => palette.open(),
    onToggleTheme: toggleTheme,
  });
  const shortcuts = installShortcuts({ onPalette: () => palette.open() });
  const header = createHeader({ clients, onMenu: onMenuClick, onLogout: logout, onSearch: () => palette.open(), onHelp: () => shortcuts.help() });
  const tabbar = createTabbar({ onMore: () => setDrawer(true) });
  const main = h('div', { class: 'main' }, header.element, header.netbar, content, tabbar.element);
  shell.append(sidebar.element, scrim, main);

  // ----- sidebar (escritorio) y drawer (móvil)
  function syncMenuLabel() {
    if (isDesktop()) header.setMenuLabel(state.collapsed ? 'Expandir menú' : 'Contraer menú', !state.collapsed);
    else header.setMenuLabel(state.drawerOpen ? 'Cerrar menú' : 'Abrir menú', state.drawerOpen);
  }
  function syncInert() {
    // El menú fuera de pantalla no debe ser alcanzable con el teclado; el fondo se bloquea con el drawer abierto.
    sidebar.element.inert = !isDesktop() && !state.drawerOpen;
    main.inert = !isDesktop() && state.drawerOpen;
  }
  function setCollapsedUi(value) {
    setCollapsed(value);
    shell.dataset.collapsed = String(value);
    syncMenuLabel();
    sidebar.relayout();
  }
  function setDrawer(open, returnFocus = false) {
    state.drawerOpen = open;
    shell.dataset.drawer = open ? 'open' : 'closed';
    syncInert();
    syncMenuLabel();
    if (open) sidebar.firstFocusable()?.focus();
    else if (returnFocus) header.menuButton.focus();
  }
  function onMenuClick() {
    if (isDesktop()) setCollapsedUi(!state.collapsed);
    else setDrawer(!state.drawerOpen, true);
  }

  shell.dataset.collapsed = String(state.collapsed);
  shell.dataset.drawer = 'closed';
  scrim.addEventListener('click', () => setDrawer(false, true));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && state.drawerOpen) setDrawer(false, true); });
  desktopQuery.addEventListener('change', () => { if (isDesktop() && state.drawerOpen) setDrawer(false); syncInert(); syncMenuLabel(); });
  syncInert();
  syncMenuLabel();

  // ----- rutas
  const routes = ROUTES.map((r) => ({
    ...r,
    render: PAGES[r.path] ?? placeholderPage(r),
  }));
  const router = createRouter({
    outlet: content,
    routes,
    onNavigate: ({ path, route }) => {
      sidebar.setActive(path);
      tabbar.setActive(path);
      header.setTitle(route);
      if (route.group !== undefined && route.title !== 'Página no encontrada') pushRecent(path);
      document.title = `${route.title} · PHR Consultas`;
      if (state.drawerOpen) setDrawer(false);
    },
  });

  // Al cambiar de cliente (fases siguientes) las vistas vuelven a pedir sus datos.
  on('client-change', () => router.refresh());
  on('period-change', () => router.refresh());

  // La pantalla de carga se desvanece y entra la aplicación
  const mount = () => {
    root.removeAttribute('aria-busy');
    root.className = '';
    root.replaceChildren(shell);
    router.start();
    decorateApp(shell, { notify: toast.info });
  };
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) mount();
  else { root.classList.add('is-leaving'); setTimeout(mount, 200); }
}

// Listas desplegables con el estilo de la app (también en diálogos y en las vistas que se pintan después)
autoEnhanceSelects(document.body);

async function boot() {
  try {
    const [me, clients] = await Promise.all([api('/auth/me'), api('/clients?limit=200')]);
    setCsrfToken(me.csrf_token);
    buildApp(me, clients.items);
  } catch (err) {
    if (err.status === 401) return; // api.js ya redirige a /login
    showBootError(err);
  }
}

boot();
