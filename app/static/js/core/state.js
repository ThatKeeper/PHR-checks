// Estado de interfaz. Las preferencias (sidebar, cliente activo, período) se guardan en localStorage;
// aquí nunca se guardan tokens (los borradores, en core/drafts.js). El servidor valida el cliente en cada petición.
const KEY_COLLAPSED = 'phr.sidebar.collapsed';
const KEY_GROUPS = 'phr.sidebar.groups';
const KEY_CLIENT = 'phr.client';
const KEY_PERIOD = 'phr.period';

function read(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? fallback : JSON.parse(raw);
  } catch { return fallback; }
}
function write(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* almacenamiento no disponible */ }
}

export const state = {
  user: null,
  sessionId: null,
  clientId: read(KEY_CLIENT, null),
  clientNames: {}, // id → razón social (lo llena el selector del encabezado)
  clientAccess: {}, // id → 'read' | 'write' (lo que esta persona puede hacer con cada cliente)
  collapsed: read(KEY_COLLAPSED, false) === true,
  openGroups: new Set(read(KEY_GROUPS, ['contabilidad'])),
  drawerOpen: false,
  period: null,
};

const bus = new EventTarget();
/** `options.signal` da de baja el aviso al salir de la página. */
export const on = (name, fn, options) => bus.addEventListener(name, fn, options);
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));

export const desktopQuery = window.matchMedia('(min-width: 900px)');
export const isDesktop = () => desktopQuery.matches;

export function setCollapsed(value) {
  state.collapsed = value;
  write(KEY_COLLAPSED, value);
  emit('collapsed-change', value);
}

export function setGroupOpen(id, open) {
  if (open) state.openGroups.add(id); else state.openGroups.delete(id);
  write(KEY_GROUPS, [...state.openGroups]);
}

export function setClient(clientId) {
  // Al cambiar de cliente, las vistas descartan los datos anteriores y vuelven a pedirlos.
  state.clientId = clientId;
  write(KEY_CLIENT, clientId);
  emit('client-change', clientId);
}

// ---------- período (solo fechas; los cálculos los hace el servidor)
export const PERIOD_LABELS = {
  month: 'Este mes',
  prev_month: 'Mes anterior',
  year: 'Este año',
  prev_year: 'Año anterior',
  all: 'Todo el historial',
  custom: 'Rango personalizado',
};
const pad = (n) => String(n).padStart(2, '0');
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function presetRange(key, today = new Date()) {
  const y = today.getFullYear();
  const m = today.getMonth();
  switch (key) {
    case 'month': return { from: iso(new Date(y, m, 1)), to: iso(new Date(y, m + 1, 0)) };
    case 'prev_month': return { from: iso(new Date(y, m - 1, 1)), to: iso(new Date(y, m, 0)) };
    case 'prev_year': return { from: `${y - 1}-01-01`, to: `${y - 1}-12-31` };
    case 'all': return { from: null, to: null };
    default: return { from: `${y}-01-01`, to: `${y}-12-31` };
  }
}

function initialPeriod() {
  const saved = read(KEY_PERIOD, null);
  if (saved && saved.key === 'custom') return { key: 'custom', from: saved.from ?? null, to: saved.to ?? null };
  const key = saved && PERIOD_LABELS[saved.key] && saved.key !== 'custom' ? saved.key : 'year';
  return { key, ...presetRange(key) }; // los preajustes se recalculan con la fecha de hoy
}
state.period = initialPeriod();

export function setPeriod(key, from = null, to = null) {
  state.period = key === 'custom' ? { key, from, to } : { key, ...presetRange(key) };
  write(KEY_PERIOD, state.period);
  emit('period-change', state.period);
}

/** ¿Puede crear y cambiar datos del cliente activo? El servidor lo comprueba siempre: esto solo evita ofrecer lo que no puede. */
export const canWrite = () => (state.clientId in state.clientAccess ? state.clientAccess[state.clientId] === 'write' : !state.user?.view_only);
/** ¿Su rol tiene este permiso? Claves en app/core/permissions.py. */
export const can = (permission) => state.user?.role === 'owner' || Boolean(state.user?.permissions?.includes(permission));

export function setClients(items) {
  state.clientNames = Object.fromEntries(items.map((c) => [c.id, c.legal_name]));
  state.clientAccess = Object.fromEntries(items.map((c) => [c.id, c.access]));
}

export const periodParams = () => ({ date_from: state.period.from, date_to: state.period.to });
