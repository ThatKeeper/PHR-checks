// Lo que cae en las fechas especiales, sobre un <canvas> que no recibe clics (nunca estorba al formulario).
// La nieve se amontona en el suelo y sobre los campos; el confeti, los corazones… quedan sueltos en el suelo.
// Pasar el ratón (o el dedo) lo aparta. Se detiene solo cuando la pestaña no se ve.
import { h } from './dom.js';

const STEP = 4;               // ancho en px de cada columna del montón de nieve
const REACH = 36;             // radio que aparta el puntero
const rand = (a, b) => a + Math.random() * (b - a);
const pick = (list) => list[(Math.random() * list.length) | 0];
const isDark = () => document.documentElement.dataset.theme === 'dark';

/** `pile`: se acumula · `ledges`: elementos sobre los que también cae · `photo`: zona oscura (copos blancos, fuegos). */
export function startFall({ season, pile = false, ledges = [], photo = null, density = 1 }) {
  const canvas = h('canvas', { class: 'fall no-print', 'aria-hidden': 'true' });
  const ctx = canvas.getContext('2d');
  const snow = season.fall === 'snow';
  let W = 0; let H = 0; let floor = new Float32Array(0); let shelves = []; let dark = null;
  let falling = []; let settled = []; let loose = []; let sparks = [];
  let spawning = true; let rate = 1; let frame = 0; let last = 0; let alive = true; let nextBurst = 0.8; let pointer = null;
  const cap = () => Math.min(66, H * 0.09);

  // ---------------------------------------------------------------- medidas
  function resize() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const before = floor; const w = W;
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * ratio; canvas.height = H * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    floor = new Float32Array(Math.ceil(W / STEP) + 1);
    // Ya había nevado algo al abrir: un manto fino y ondulado. Al cambiar el tamaño se conserva el montón.
    const a = rand(0, 9);
    for (let i = 0; i < floor.length; i += 1) floor[i] = !pile || !snow ? 0 : w ? before[Math.min(before.length - 1, Math.round((i / floor.length) * before.length))] : 9 + 4 * Math.sin(i / 23 + a) + 2.5 * Math.sin(i / 9 + a * 2);
    const n = Math.round(Math.min(170, W / 8) * density * (snow ? 1 : 0.55));
    while (falling.length < n && !w) falling.push(flake(true));
    falling.length = Math.min(falling.length, n);
    settled = settled.filter((p) => p.x < W); settled.forEach((p) => { p.y = H - p.up; });
    measure();
  }
  function measure() {
    dark = photo?.getBoundingClientRect() ?? null;
    shelves = pile ? ledges.filter((el) => el.offsetParent).map((el) => {
      const r = el.getBoundingClientRect(); const old = shelves.find((s) => s.el === el); const n = Math.ceil(r.width / STEP) + 1;
      return { el, x: r.left, y: r.top + 1, w: r.width, tops: old?.tops.length === n ? old.tops : new Float32Array(n) };
    }) : [];
  }

  // ---------------------------------------------------------------- partículas
  function flake(anywhere = false) {
    const near = Math.random();
    const base = { x: rand(-20, W + 20), y: anywhere ? rand(-H * 0.2, H * 0.92) : rand(-60, -8), phase: rand(0, 7), sway: rand(8, 26), spin: rand(-2.4, 2.4), turn: rand(0, 7) };
    if (snow) return { ...base, r: 1.1 + near * 2.5, vy: 26 + near * 52, alpha: 0.45 + near * 0.5 };
    return { ...base, r: rand(4, 7.5), vy: rand(42, 88), color: pick(season.colors), alpha: 1 };
  }
  const recycle = (p) => Object.assign(p, flake());
  const inPhoto = (x, y) => dark && x >= dark.left && x <= dark.right && y >= dark.top && y <= dark.bottom;

  function heap(tops, at, size, limit, spread) {
    const c = Math.round(at / STEP);
    for (let i = Math.max(0, c - spread); i <= Math.min(tops.length - 1, c + spread); i += 1) {
      const room = 1 - tops[i] / limit;
      if (room > 0) tops[i] += size * room * (1 - Math.abs(i - c) / (spread + 1));
    }
  }
  function slump(tops) {      // la nieve no forma paredes: lo empinado se desmorona
    for (let i = 1; i < tops.length; i += 1) {
      const d = tops[i] - tops[i - 1];
      if (Math.abs(d) > 2.6) { const move = (Math.abs(d) - 2.6) * 0.12 * Math.sign(d); tops[i] -= move; tops[i - 1] += move; }
    }
  }
  /** ¿Dónde se posa? Devuelve true si la partícula terminó su caída. */
  function land(p, from) {
    if (!pile) return p.y > H + 12;
    for (const s of shelves) {
      if (p.x < s.x + 3 || p.x > s.x + s.w - 3) continue;
      const top = s.y - s.tops[Math.round((p.x - s.x) / STEP)];
      if (from <= top && p.y >= top) {
        if (!snow) return false;      // el confeti no tapa los campos: sigue hasta el suelo
        heap(s.tops, p.x - s.x, p.r * 0.5, 7, 3); return true;
      }
    }
    if (snow) {
      const i = Math.max(0, Math.min(floor.length - 1, Math.round(p.x / STEP)));
      if (p.y < H - floor[i]) return false;
      heap(floor, p.x, p.r * 1.2, cap(), 5); return true;
    }
    p.up ??= rand(3, 8 + Math.min(26, (settled.length / W) * 60));
    if (p.y < H - p.up) return false;
    settled.push({ ...p, y: H - p.up }); if (settled.length > Math.min(420, W / 2.6)) settled.shift();
    return true;
  }

  // ---------------------------------------------------------------- apartar con el puntero
  function puff(x, y, vx, vy, n) {
    for (let k = 0; k < n && loose.length < 260; k += 1) loose.push({ x: x + rand(-8, 8), y, vx: vx * rand(0.15, 0.5) + rand(-46, 46), vy: Math.min(0, vy * 0.3) - rand(30, 150), r: rand(0.9, 2.7), alpha: 0.9, turn: 0, spin: 0 });
  }
  function carve(tops, x, y, base) {
    let gone = 0;
    for (let i = 0; i < tops.length; i += 1) {
      const dx = i * STEP - x; if (Math.abs(dx) > REACH) continue;
      const limit = Math.max(0, base - (y + Math.sqrt(REACH * REACH - dx * dx) * 0.8));
      if (tops[i] > limit) { gone += tops[i] - limit; tops[i] = limit; }
    }
    return gone;
  }
  function sweepAt(x, y, vx, vy) {
    if (snow) {
      const gone = carve(floor, x, y, H);
      if (gone > 2) puff(x, Math.min(y, H - 6), vx, vy, Math.min(7, Math.ceil(gone / 14)));
      for (const s of shelves) if (Math.abs(y - s.y) < 26 && x > s.x - 12 && x < s.x + s.w + 12) { const off = carve(s.tops, x - s.x, y - 14, s.y); if (off > 1) puff(x, s.y - 3, vx, vy, Math.min(4, Math.ceil(off / 8))); }
      return;
    }
    settled = settled.filter((p) => {
      if (Math.hypot(p.x - x, p.y - y) > REACH + 8) return true;
      loose.push({ ...p, up: undefined, vx: vx * rand(0.2, 0.6) + rand(-60, 60), vy: Math.min(0, vy * 0.3) - rand(60, 220), spin: rand(-7, 7) }); return false;
    });
  }
  function onPointer(e) {
    const now = performance.now(); const from = pointer && now - pointer.at < 120 ? pointer : { x: e.clientX, y: e.clientY, at: now - 16 };
    const dt = Math.max(8, now - from.at) / 1000; const dx = e.clientX - from.x; const dy = e.clientY - from.y;
    const clamp = (v) => Math.max(-700, Math.min(700, v));
    const steps = Math.min(40, Math.ceil(Math.hypot(dx, dy) / 16)) || 1;      // un gesto rápido no deja huecos
    if (pile) for (let k = 1; k <= steps; k += 1) sweepAt(from.x + (dx * k) / steps, from.y + (dy * k) / steps, clamp(dx / dt), clamp(dy / dt));
    for (const p of falling) { const d = Math.hypot(p.x - e.clientX, p.y - e.clientY); if (d < 70) p.x += Math.max(-9, Math.min(9, dx)) * (1 - d / 70); }
    pointer = { x: e.clientX, y: e.clientY, at: now };
  }

  // ---------------------------------------------------------------- fuegos artificiales (solo sobre la foto)
  function burst() {
    const x = rand(dark.left + dark.width * 0.12, dark.right - dark.width * 0.12); const y = rand(dark.top + dark.height * 0.1, dark.top + dark.height * 0.45);
    const color = pick(season.colors); const n = 46; const power = rand(90, 170);
    for (let k = 0; k < n; k += 1) { const a = (k / n) * Math.PI * 2; const v = power * rand(0.55, 1); sparks.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 1, fade: rand(0.55, 0.95), color: Math.random() < 0.25 ? '#FFFFFF' : color }); }
  }

  // ---------------------------------------------------------------- dibujo
  const night = () => (isDark() ? '#E6EDF8' : '#9DB4D3');      // en el tema claro, un copo blanco no se vería
  function shape(p) {
    ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.turn); ctx.fillStyle = p.color; ctx.globalAlpha = p.alpha;
    const r = p.r; ctx.beginPath();
    if (season.fall === 'hearts') { ctx.moveTo(0, r); ctx.bezierCurveTo(-r * 1.5, -r * 0.1, -r * 0.7, -r * 1.2, 0, -r * 0.4); ctx.bezierCurveTo(r * 0.7, -r * 1.2, r * 1.5, -r * 0.1, 0, r); }
    else if (season.fall === 'stars') for (let k = 0; k < 10; k += 1) { const a = (k * Math.PI) / 5 - Math.PI / 2; const d = k % 2 ? r * 0.45 : r; ctx.lineTo(Math.cos(a) * d, Math.sin(a) * d); }
    else if (season.fall === 'petals') ctx.ellipse(0, 0, r, r * 0.55, 0, 0, 7);
    else { ctx.scale(1, Math.cos(p.turn * 1.7) * 0.8 + 0.2); ctx.rect(-r * 0.75, -r * 0.45, r * 1.5, r * 0.9); }
    ctx.closePath(); ctx.fill();
    if (p.color === '#FFFFFF' && !isDark()) { ctx.strokeStyle = 'rgba(60, 80, 115, 0.35)'; ctx.lineWidth = 0.8; ctx.stroke(); }
    ctx.restore();
  }
  function dot(p) { ctx.globalAlpha = p.alpha; ctx.fillStyle = inPhoto(p.x, p.y) ? '#FFFFFF' : night(); ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 7); ctx.fill(); }
  function drift(tops, x, y, width, tall) {      // un montón: relleno suave y su borde en sombra
    ctx.beginPath(); ctx.moveTo(x, y);
    for (let i = 0; i < tops.length; i += 1) ctx.lineTo(Math.min(x + width, x + i * STEP), y - tops[i]);
    const edge = new Path2D(); let open = false;
    for (let i = 0; i < tops.length; i += 1) { if (tops[i] < 0.7) { open = false; continue; } const px = Math.min(x + width, x + i * STEP); if (open) edge.lineTo(px, y - tops[i]); else edge.moveTo(px, y - tops[i]); open = true; }
    ctx.lineTo(x + width, y); ctx.closePath();
    const g = ctx.createLinearGradient(0, y - tall, 0, y);
    g.addColorStop(0, isDark() ? '#F1F5FC' : '#FFFFFF'); g.addColorStop(1, isDark() ? '#AFC0DA' : '#D5E1F0');
    ctx.globalAlpha = 0.97; ctx.fillStyle = g; ctx.fill();
    ctx.strokeStyle = isDark() ? 'rgba(255, 255, 255, 0.55)' : 'rgba(110, 140, 182, 0.55)'; ctx.lineWidth = 1; ctx.stroke(edge);
  }

  function tick(now) {
    if (!alive) return;
    frame = requestAnimationFrame(tick);
    const dt = Math.min(0.05, (now - last) / 1000 || 0.016); last = now;
    ctx.clearRect(0, 0, W, H);

    falling = falling.filter((p) => {
      if (p.wait > 0) { p.wait -= dt; return spawning; }
      const from = p.y; p.phase += dt; p.turn += p.spin * dt;
      p.x += Math.sin(p.phase) * p.sway * dt; p.y += p.vy * dt;
      if (land(p, from) || p.y > H + 30) { if (!spawning) return false; recycle(p); p.up = undefined; p.wait = rate < 1 ? rand(0, 12) * (1 - rate) : 0; return true; }
      if (snow) dot(p); else shape(p);
      return true;
    });
    loose = loose.filter((p) => {
      const from = p.y; p.vy += 420 * dt; p.vx *= 1 - 1.4 * dt; p.x += p.vx * dt; p.y += p.vy * dt; p.turn += p.spin * dt;
      if (p.vy > 0 && land({ ...p, r: p.r * 0.5 }, from) && snow) return false;
      if (!snow && p.vy > 0 && p.y > H - 4) { settled.push({ ...p, up: 4, y: H - 4 }); return false; }
      if (p.y > H + 20 || p.x < -20 || p.x > W + 20) return false;
      if (snow) dot(p); else shape(p);
      return true;
    });
    if (snow && pile) { slump(floor); drift(floor, 0, H, W, cap()); for (const s of shelves) { slump(s.tops); drift(s.tops, s.x, s.y, s.w, 7); } }
    settled.forEach(shape);

    if (season.fireworks && dark?.height > 60 && spawning) { nextBurst -= dt; if (nextBurst <= 0) { burst(); nextBurst = rand(1.1, 2.6); } }
    sparks = sparks.filter((s) => {
      s.life -= s.fade * dt; if (s.life <= 0) return false;
      s.vy += 58 * dt; s.vx *= 1 - 0.9 * dt; s.vy *= 1 - 0.9 * dt; s.x += s.vx * dt; s.y += s.vy * dt;
      if (!inPhoto(s.x, s.y)) return true;
      ctx.globalAlpha = Math.min(1, s.life * 1.6); ctx.strokeStyle = s.color; ctx.lineWidth = 1.8; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(s.x - s.vx * 0.07, s.y - s.vy * 0.07); ctx.stroke(); return true;
    });
    ctx.globalAlpha = 1;
    if (!spawning && !falling.length && !loose.length && !pile) stop();
  }
  const onVisible = () => { cancelAnimationFrame(frame); if (alive && !document.hidden) { last = performance.now(); frame = requestAnimationFrame(tick); } };

  function stop() {
    if (!alive) return;
    alive = false; cancelAnimationFrame(frame); canvas.remove();
    window.removeEventListener('resize', resize); window.removeEventListener('scroll', measure); window.removeEventListener('pointermove', onPointer); window.removeEventListener('pointerdown', onPointer);
    document.removeEventListener('visibilitychange', onVisible); observer?.disconnect();
  }
  document.body.append(canvas);
  resize();
  window.addEventListener('resize', resize);
  window.addEventListener('scroll', measure, { passive: true });
  window.addEventListener('pointermove', onPointer, { passive: true });
  window.addEventListener('pointerdown', onPointer, { passive: true });
  document.addEventListener('visibilitychange', onVisible);
  const observer = ledges.length ? new ResizeObserver(measure) : null;      // un aviso de error mueve los campos
  if (observer) { const card = ledges[0].closest('form') ?? ledges[0]; observer.observe(card); observer.observe(document.body); }
  onVisible();

  return {
    /** Se desvanece y se retira. */
    fade() { spawning = false; canvas.classList.add('is-leaving'); setTimeout(stop, 900); },
    /** Al escribir cae menos, para no distraer. */
    calm() { rate = 0.3; },
    measure,
  };
}
