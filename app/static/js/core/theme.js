// Preferencias de presentación: tema ('system' | 'dark' | 'light') y densidad de tablas ('comfortable' | 'compact').
// El valor inicial lo aplica /static/js/theme-init.js antes de pintar; aquí solo se cambian y se recuerdan.
const KEY = 'phr.theme';
const DENSITY_KEY = 'phr.density';
const media = window.matchMedia('(prefers-color-scheme: dark)');
export const THEME_LABELS = { system: 'Igual que el sistema', light: 'Claro (papel)', dark: 'Oscuro (noche)' };
export const DENSITY_LABELS = { comfortable: 'Cómoda', compact: 'Compacta' };

const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch { return fallback; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* sin almacenamiento */ } };

export const getThemePref = () => read(KEY, 'system');
export const getDensity = () => read(DENSITY_KEY, 'comfortable');

function apply(pref) {
  const dark = pref === 'dark' || (pref === 'system' && media.matches);
  const root = document.documentElement;
  root.classList.add('theme-switching');
  root.dataset.theme = dark ? 'dark' : 'light';
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0F1513' : '#EEF2EC');
  setTimeout(() => root.classList.remove('theme-switching'), 350);
  window.dispatchEvent(new CustomEvent('phr:theme', { detail: { pref, dark } }));
}

export function setThemePref(pref) { write(KEY, pref); apply(pref); }

/** Alterna claro/oscuro a partir del tema que se ve ahora. */
export function toggleTheme() { setThemePref(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); }

export function setDensity(value) {
  write(DENSITY_KEY, value);
  document.documentElement.dataset.density = value;
  window.dispatchEvent(new CustomEvent('phr:density', { detail: value }));
}

media.addEventListener('change', () => { if (getThemePref() === 'system') apply('system'); });
