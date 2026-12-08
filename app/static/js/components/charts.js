// Gráficos SVG sin dependencias (barras, líneas/áreas, donut). Se dibujan con createElementNS:
// nunca se inserta HTML. Cada gráfico se acompaña de leyenda, tooltip y una tabla de datos accesible.
import { h } from '../core/dom.js';

const NS = 'http://www.w3.org/2000/svg';
const compact = new Intl.NumberFormat('es-DO', { notation: 'compact', maximumFractionDigits: 1 });
const MONTHS = new Intl.DateTimeFormat('es', { month: 'short' });
const HEIGHT = 260;

function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) el.setAttribute(k, String(v));
  for (const c of children.flat()) if (c !== null && c !== undefined) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}

/** 'AAAA-MM' → {main: 'ene', sub: '2026'|''}; 'AAAA' → {main: '2026'}. */
export function categoryLabel(key, index) {
  if (!key.includes('-')) return { main: key, sub: '' };
  const [y, m] = key.split('-').map(Number);
  const month = MONTHS.format(new Date(y, m - 1, 1)).replace('.', '');
  return { main: month, sub: index === 0 || m === 1 ? String(y) : '' };
}

function niceScale(min, max, target = 4) {
  min = Math.min(min, 0); max = Math.max(max, 0);
  if (min === max) max = 1;
  const rough = (max - min) / target;
  const pow = 10 ** Math.floor(Math.log10(rough));
  const f = rough / pow;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow;
  return { min: Math.floor(min / step) * step, max: Math.ceil(max / step) * step, step };
}

function axes(width, labels, series) {
  const m = { l: 56, r: 10, t: 12, b: 40 };
  const pw = Math.max(40, width - m.l - m.r);
  const ph = HEIGHT - m.t - m.b;
  const values = series.flatMap((x) => x.values.filter((v) => v !== null));
  const sc = niceScale(Math.min(0, ...values), Math.max(0, ...values));
  const y = (v) => m.t + ph - ((v - sc.min) / (sc.max - sc.min)) * ph;
  const band = pw / labels.length;
  const x = (i) => m.l + band * (i + 0.5);
  const parts = [];
  for (let v = sc.min; v <= sc.max + sc.step / 2; v += sc.step) {
    const val = Math.round(v / sc.step) * sc.step;
    parts.push(s('line', { class: val === 0 ? 'chart__zero' : 'chart__grid', x1: m.l, x2: width - m.r, y1: y(val), y2: y(val) }));
    parts.push(s('text', { class: 'chart__ytick', x: m.l - 8, y: y(val) + 4, 'text-anchor': 'end' }, compact.format(val)));
  }
  const every = Math.max(1, Math.ceil(labels.length / Math.max(1, Math.floor(pw / 44))));
  labels.forEach((l, i) => {
    if (i % every) return;
    parts.push(s('text', { class: 'chart__xtick', x: x(i), y: HEIGHT - m.b + 16, 'text-anchor': 'middle' }, l.main));
    if (l.sub) parts.push(s('text', { class: 'chart__xtick chart__xtick--sub', x: x(i), y: HEIGHT - m.b + 30, 'text-anchor': 'middle' }, l.sub));
  });
  return { m, pw, ph, y, x, band, parts };
}

/** Contenedor responsive: vuelve a dibujar al cambiar el ancho. `draw(width, tip)` devuelve un <svg>. */
function frame(draw) {
  const plot = h('div', { class: 'chart__plot' });
  const tip = h('div', { class: 'chart__tip', hidden: true });
  const area = h('div', { class: 'chart__area' }, plot, tip);
  const api = {
    show(title, rows, px, py) {
      tip.replaceChildren(h('strong', {}, title), ...rows.map((r) => h('div', { class: 'chart__tip-row' },
        r.cls ? h('span', { class: `chart__swatch ${r.cls}`, 'aria-hidden': 'true' }) : null, h('span', {}, r.text))));
      tip.hidden = false;
      const maxLeft = Math.max(0, area.clientWidth - tip.offsetWidth - 4);
      tip.style.left = `${Math.min(Math.max(0, px + 12), maxLeft)}px`;
      tip.style.top = `${Math.max(0, py - 8)}px`;
    },
    hide() { tip.hidden = true; },
  };
  let last = 0;
  const paint = () => {
    const width = Math.floor(plot.clientWidth);
    if (!width || width === last) return;
    const first = last === 0;
    last = width;
    const svg = draw(width, api);
    if (first) svg.classList.add('chart--anim'); // la animación de entrada solo se ve al aparecer, no al redimensionar
    plot.replaceChildren(svg);
  };
  new ResizeObserver(paint).observe(plot);
  requestAnimationFrame(paint);
  return area;
}

function hoverBands(svg, ax, count, onIndex, tip) {
  for (let i = 0; i < count; i += 1) {
    const rect = s('rect', { class: 'chart__hit', x: ax.m.l + ax.band * i, y: ax.m.t, width: ax.band, height: ax.ph });
    rect.addEventListener('pointermove', (e) => {
      const box = svg.getBoundingClientRect();
      onIndex(i, e.clientX - box.left, e.clientY - box.top);
    });
    rect.addEventListener('pointerleave', () => tip.hide());
    svg.append(rect);
  }
}

/** series: [{name, cls, values: number|null[]}]. tooltip(i) → {title, rows:[{cls,text}]} */
export function barChart({ labels, series, tooltip, description }) {
  return frame((width, tip) => {
    const ax = axes(width, labels, series);
    const svg = s('svg', { viewBox: `0 0 ${width} ${HEIGHT}`, width, height: HEIGHT, role: 'img', 'aria-label': description }, ax.parts);
    const group = ax.band * 0.72;
    const bw = Math.max(3, Math.min(34, group / series.length - 2));
    series.forEach((ser, si) => ser.values.forEach((v, i) => {
      if (v === null || v === 0) return;
      const x0 = ax.x(i) - (series.length * (bw + 2) - 2) / 2 + si * (bw + 2);
      const top = Math.min(ax.y(v), ax.y(0));
      const bar = s('rect', { class: `bar ${ser.cls}${v < 0 ? ' bar--neg' : ''}`, x: x0, y: top, width: bw, height: Math.max(1, Math.abs(ax.y(v) - ax.y(0))), rx: Math.min(4, bw / 3) });
      bar.style.setProperty('--i', String(i));
      svg.append(bar);
    }));
    hoverBands(svg, ax, labels.length, (i, px, py) => { const t = tooltip(i); tip.show(t.title, t.rows, px, py); }, tip);
    return svg;
  });
}

/** Líneas con área opcional (`area: true`). Los null interrumpen la línea. */
export function lineChart({ labels, series, tooltip, description }) {
  return frame((width, tip) => {
    const ax = axes(width, labels, series);
    const svg = s('svg', { viewBox: `0 0 ${width} ${HEIGHT}`, width, height: HEIGHT, role: 'img', 'aria-label': description }, ax.parts);
    for (const ser of series) {
      let path = '';
      let run = [];
      const flush = () => {
        if (run.length && ser.area) {
          const d = `M${run[0][0]} ${ax.y(0)} ` + run.map(([px, py]) => `L${px} ${py}`).join(' ') + ` L${run[run.length - 1][0]} ${ax.y(0)} Z`;
          svg.append(s('path', { class: `area ${ser.cls}`, d }));
        }
        run = [];
      };
      ser.values.forEach((v, i) => {
        if (v === null) { flush(); return; }
        const p = [ax.x(i), ax.y(v)];
        path += `${path && run.length ? 'L' : 'M'}${p[0]} ${p[1]} `;
        run.push(p);
      });
      flush();
      svg.append(s('path', { class: `line ${ser.cls}`, d: path.trim(), fill: 'none', pathLength: 1 }));
      ser.values.forEach((v, i) => {
        if (v === null) return;
        const dot = s('circle', { class: `dot ${ser.cls}`, cx: ax.x(i), cy: ax.y(v), r: 3.5 });
        dot.style.setProperty('--i', String(i));
        svg.append(dot);
      });
    }
    hoverBands(svg, ax, labels.length, (i, px, py) => { const t = tooltip(i); tip.show(t.title, t.rows, px, py); }, tip);
    return svg;
  });
}

/** items: [{name, value, cls}] con value >= 0. Usa círculos con stroke-dasharray (funciona también con una sola porción). */
export function donutChart({ items, total, centerLabel, tooltip, description }) {
  return frame((width, tip) => {
    const size = Math.min(width, HEIGHT);
    const r = size * 0.34;
    const C = 2 * Math.PI * r;
    const sum = items.reduce((a, b) => a + b.value, 0) || 1;
    const svg = s('svg', { viewBox: `0 0 ${size} ${size}`, width: size, height: size, role: 'img', 'aria-label': description, class: 'chart__donut' });
    let acc = 0;
    items.forEach((it, i) => {
      const len = (it.value / sum) * C;
      const slice = s('circle', {
        class: `slice ${it.cls}`, cx: size / 2, cy: size / 2, r, fill: 'none', 'stroke-width': size * 0.14,
        'stroke-dasharray': `${Math.max(0, len - 1)} ${C}`, 'stroke-dashoffset': -acc, transform: `rotate(-90 ${size / 2} ${size / 2})`,
      });
      slice.addEventListener('pointermove', (e) => {
        const box = svg.getBoundingClientRect();
        const t = tooltip(i);
        tip.show(t.title, t.rows, e.clientX - box.left + (width - size) / 2, e.clientY - box.top);
      });
      slice.addEventListener('pointerleave', () => tip.hide());
      slice.style.setProperty('--i', String(i));
      svg.append(slice);
      acc += len;
    });
    svg.append(s('text', { class: 'chart__center', x: size / 2, y: size / 2 - 2, 'text-anchor': 'middle' }, total),
      s('text', { class: 'chart__center chart__center--sub', x: size / 2, y: size / 2 + 16, 'text-anchor': 'middle' }, centerLabel));
    return svg;
  });
}

/** Tarjeta de gráfico: título, período, leyenda, gráfico y tabla de datos como alternativa textual. */
export function chartCard({ title, subtitle, legend = [], body, table, empty = false, emptyText = 'No hay datos en este período.', actions = null, wide = false }) {
  const tableNode = table ? h('details', { class: 'chart__data' },
    h('summary', {}, 'Ver datos en tabla'),
    h('div', { class: 'table-wrap', role: 'region', tabindex: '0', 'aria-label': `Datos: ${title}` },
      h('table', { class: 'table table--compact' },
        h('caption', { class: 'sr-only' }, title),
        h('thead', {}, h('tr', {}, table.columns.map((c, i) => h('th', { scope: 'col', class: i ? 'is-num' : '' }, c)))),
        h('tbody', {}, table.rows.map((r) => h('tr', {}, r.map((cell, i) => (i ? h('td', { class: 'is-num' }, cell) : h('th', { scope: 'row' }, cell))))))))) : null;
  return h('section', { class: `card chart ${wide ? 'chart--wide' : ''}`, 'aria-label': title },
    h('div', { class: 'card__header chart__header' },
      h('div', {}, h('h2', {}, title), subtitle ? h('p', {}, subtitle) : null), actions),
    h('div', { class: 'card__body chart__body' },
      empty ? h('p', { class: 'chart__empty' }, emptyText) : [
        legend.length ? h('ul', { class: 'chart__legend' }, legend.map((l) => h('li', {}, h('span', { class: `chart__swatch ${l.cls}`, 'aria-hidden': 'true' }), l.name))) : null,
        body, tableNode]));
}
