// Decoración de las fechas especiales: guirnalda, detalle en el logo y lo que cae (core/fall.js).
// Se quita sola (al trabajar, al bajar por la página) o con un botón, y se recuerda en este navegador hasta el próximo año.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { currentSeason } from '../core/season.js';
import { startFall } from '../core/fall.js';

const KEY = 'phr.ambience';
const NS = 'http://www.w3.org/2000/svg';
export const season = currentSeason();
const still = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } };
const write = (value) => { try { localStorage.setItem(KEY, JSON.stringify({ ...read(), ...value })); } catch { /* sin almacenamiento */ } };

let visible = Boolean(season) && (season.preview || read().off !== season.key);
export const ambienceOn = () => visible;
const watchers = new Set();
export function setAmbience(value) {
  visible = value;
  if (!season.preview) write({ off: value ? null : season.key });      // probar una fecha no cambia la preferencia
  watchers.forEach((fn) => fn(value));
}

const svg = (tag, attrs, ...children) => { const el = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); el.append(...children); return el; };

/** Una cuerda que cuelga con luces, banderines, corazones o estrellas. Se redibuja al cambiar el ancho. */
function garland() {
  const box = h('div', { class: 'garland no-print', 'aria-hidden': 'true' });
  const ornament = (color, i) => {
    if (season.garland === 'lights') return svg('g', {}, svg('rect', { x: -1.8, y: -1, width: 3.6, height: 3.6, rx: 1, class: 'garland__cap' }), svg('path', { d: 'M0 2.4c3.4 2.4 3.6 6.6 0 10.2c-3.6-3.6-3.4-7.8 0-10.2z', fill: color, class: `garland__bulb garland__bulb--${i % 3}` }));
    if (season.garland === 'flags') return svg('path', { d: 'M-7 0H7L0 12.5z', fill: color, class: 'garland__flag' });
    if (season.garland === 'stars') return svg('path', { d: 'M0 1l1.9 4.1 4.5.5-3.3 3 .9 4.4L0 10.8-4 13l.9-4.4-3.3-3 4.5-.5z', fill: color });
    return svg('path', { d: 'M0 12.5C-9 6-5.5 0 0 4.2C5.5 0 9 6 0 12.5z', fill: color });
  };
  const draw = () => {
    const width = Math.ceil(box.clientWidth); if (!width) return;
    const n = Math.max(2, Math.round(width / 150)); const span = width / n; const sag = 11; const per = 5;
    const root = svg('svg', { width, height: 30, viewBox: `0 0 ${width} 30` });
    let rope = 'M0 0'; let i = 0;
    for (let s = 0; s < n; s += 1) {
      rope += ` q${span / 2} ${sag * 2} ${span} 0`;
      for (let k = 0; k < per; k += 1) {
        const t = (k + 0.5) / per; const slope = (4 * sag * (1 - 2 * t)) / span;
        const el = ornament(season.colors[i % season.colors.length], i); el.setAttribute('transform', `translate(${(s + t) * span} ${4 * sag * t * (1 - t)}) rotate(${(Math.atan(slope) * 57.3).toFixed(1)})`);
        root.append(el); i += 1;
      }
    }
    root.prepend(svg('path', { d: rope, class: 'garland__rope' }));
    box.replaceChildren(root);
  };
  new ResizeObserver(draw).observe(box);
  return box;
}

const hat = () => {
  const el = svg('svg', { viewBox: '0 0 30 24', class: 'santa-hat', 'aria-hidden': 'true' },
    svg('path', { d: 'M4 18C6 8 13 2 20 3c4 .6 6.5 4 7 9-2.300-2-4-2.500-5.500-2.200C23 13 24 16 24 18z', fill: '#C92A2A' }),
    svg('rect', { x: 1.5, y: 16, width: 25, height: 6.5, rx: 3.2, fill: '#FFFFFF', stroke: '#C9D5E6', 'stroke-width': 0.8 }),
    svg('circle', { cx: 27, cy: 13, r: 2.8, fill: '#FFFFFF', stroke: '#C9D5E6', 'stroke-width': 0.8 }));
  return el;
};

/** Pone y quita la decoración fija (guirnalda y logo) según `visible`. Devuelve la función que la sincroniza. */
function fixtures(host, root = document) {
  let nodes = [];
  return () => {
    nodes.forEach((n) => n.remove()); nodes = [];
    if (!visible) return;
    const line = garland(); host.append(line); nodes.push(line);
    if (season.hat) root.querySelectorAll('.brand-mark').forEach((mark) => { const el = hat(); mark.append(el); nodes.push(el); });
  };
}

/** Inicio de sesión y registro: cae y se amontona mientras la pantalla está abierta. */
export function decorateLogin() {
  if (!season) return;
  const page = document.querySelector('.login');
  const lead = page.querySelector('.login__lead'); const original = lead?.textContent;
  const ledges = [...page.querySelectorAll('.input--lg, .btn--lg')];
  const label = h('span', {});
  const button = h('button', { class: 'ambience-btn', type: 'button', onclick: () => setAmbience(!visible) });
  document.body.append(button);
  const fix = fixtures(page);
  let fall = null;
  const sync = () => {
    fix();
    document.documentElement.classList.toggle('has-ambience', visible);
    if (lead) lead.textContent = visible ? `${season.wish} ${original}` : original;
    button.setAttribute('aria-label', visible ? 'Quitar decoración' : `Poner decoración de ${season.label}`);
    label.textContent = visible ? 'Quitar decoración' : `Decoración de ${season.label}`;
    button.replaceChildren(icon(visible ? 'x' : 'sparkles', { size: 14 }), label);
    if (visible && !still()) fall = startFall({ season, pile: true, ledges, photo: page.querySelector('.showcase') });
    else { fall?.fade(); fall = null; }
  };
  watchers.add(sync);
  sync();
  page.querySelector('form')?.addEventListener('input', () => fall?.calm());
}

/** Dentro de la aplicación: cae unos segundos al entrar y se va en cuanto se empieza a trabajar. La guirnalda queda. */
export function decorateApp(shell, { notify }) {
  if (!season) return;
  const header = shell.querySelector('.header');
  const fix = fixtures(header, shell);
  let fall = null; let timer = null;
  const settle = () => { clearTimeout(timer); fall?.fade(); fall = null; for (const type of ['pointerdown', 'keydown', 'wheel', 'touchmove']) window.removeEventListener(type, settle); };
  const shower = () => {
    if (still()) return;
    settle();
    fall = startFall({ season, density: 0.6 });
    timer = setTimeout(settle, 12000);
    // Un instante de margen: el clic o la tecla con que se entró no cuenta como trabajo
    setTimeout(() => { if (fall) for (const type of ['pointerdown', 'keydown', 'wheel', 'touchmove']) window.addEventListener(type, settle, { passive: true }); }, 600);
  };
  watchers.add((on) => { fix(); if (on) shower(); else settle(); });
  // Al bajar por la página la guirnalda se recoge: nunca queda encima de los datos
  const tuck = () => header.classList.toggle('is-scrolled', window.scrollY > 6);
  window.addEventListener('scroll', tuck, { passive: true });
  tuck(); fix();
  if (!visible) return;
  let today = null; const day = new Date().toDateString();
  try { today = sessionStorage.getItem(`${KEY}.day`); sessionStorage.setItem(`${KEY}.day`, day); } catch { /* sin almacenamiento */ }
  if (today !== day || season.preview) shower();      // una vez por visita, no en cada recarga
  if (season.preview || read().greeted !== season.key) { if (!season.preview) write({ greeted: season.key }); notify(season.wish, { timeout: 9000, action: { label: 'Quitar decoración', onClick: () => setAmbience(false) } }); }
}

/** Opción del menú de la persona (con su título); null fuera de temporada. */
export function ambienceItem() {
  if (!season) return null;
  const el = h('button', { class: 'dropdown__item', type: 'button', role: 'menuitemcheckbox', onclick: () => setAmbience(!visible) }, icon('sparkles', { size: 18 }), `Decoración: ${season.label}`);
  const sync = () => el.setAttribute('aria-checked', String(visible));
  watchers.add(sync); sync();
  return [h('div', { class: 'dropdown__hint dropdown__hint--pad' }, 'Ambiente'), el];
}
