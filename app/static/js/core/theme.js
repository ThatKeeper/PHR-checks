// Tema de la interfaz: 'system' (sigue al sistema operativo), 'dark' o 'light'.
// El tema inicial lo aplica /static/js/theme-init.js antes de pintar; aquí solo se cambia y se recuerda.
const KEY = 'phr.theme';
const media = window.matchMedia('(prefers-color-scheme: light)');
export const THEME_LABELS = { system: 'Automático (sistema)', dark: 'Oscuro', light: 'Claro' };

export function getThemePref() {
  try { return JSON.parse(localStorage.getItem(KEY)) || 'system'; } catch { return 'system'; }
}

function apply(pref) {
  const light = pref === 'light' || (pref === 'system' && media.matches);
  const root = document.documentElement;
  root.classList.add('theme-switching');
  root.dataset.theme = light ? 'light' : 'dark';
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', light ? '#F3F6FB' : '#070C17');
  setTimeout(() => root.classList.remove('theme-switching'), 450);
  window.dispatchEvent(new CustomEvent('phr:theme', { detail: { pref, light } }));
}

export function setThemePref(pref) {
  try { localStorage.setItem(KEY, JSON.stringify(pref)); } catch { /* sin almacenamiento */ }
  apply(pref);
}

/** Alterna claro/oscuro (a partir del tema que se ve ahora). */
export function toggleTheme() {
  setThemePref(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
}

media.addEventListener('change', () => { if (getThemePref() === 'system') apply('system'); });
