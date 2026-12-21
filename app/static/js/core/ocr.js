// OCR y códigos QR en el navegador (Tesseract y jsQR, servidos desde /static/vendor). Las imágenes de los documentos se
// procesan en este equipo y nunca se envían a un servicio externo; al servidor solo llega el texto reconocido.
import { flatten, grayImage, rgbaTiles, toCanvas } from './imaging.js';

const BASE = '/static/vendor/tesseract';
const scripts = new Map();
let workerPromise = null;
let onLog = null;

function loadScript(src, message) {
  if (!scripts.has(src)) {
    scripts.set(src, new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = src;
      el.async = true;
      el.onload = () => resolve();
      el.onerror = () => { scripts.delete(src); el.remove(); reject(new Error(message)); };
      document.head.append(el);
    }));
  }
  return scripts.get(src);
}

async function worker() {
  if (!workerPromise) {
    workerPromise = (async () => {
      await loadScript(`${BASE}/tesseract.min.js`, 'No se pudo cargar el lector de texto (OCR).');
      return window.Tesseract.createWorker('spa', 1, {
        workerPath: `${BASE}/worker.min.js`,
        corePath: `${BASE}/core`,
        langPath: `${BASE}/lang`,
        workerBlobURL: false,          // el worker se carga desde nuestro dominio (CSP worker-src 'self')
        gzip: true,
        logger: (m) => onLog?.(m),
      });
    })().catch((err) => { workerPromise = null; throw err; });
  }
  return workerPromise;
}

const median = (list) => { const s = [...list].sort((a, b) => a - b); return s.length ? s[s.length >> 1] : 0; };

/** Rehace las filas a partir de la posición de las palabras. Tesseract separa la hoja en bloques y deja «TOTAL» en uno y
 *  su importe en otro; aquí vuelven a la misma línea (con la inclinación de la foto corregida). */
export function rowsFromBlocks(blocks) {
  const pieces = [];
  for (const b of blocks ?? []) for (const p of b.paragraphs ?? []) for (const l of p.lines ?? []) {
    const words = (l.words ?? []).filter((w) => w.text.trim() && w.confidence >= 20);
    if (words.length) pieces.push({ words, base: l.baseline });
  }
  const slope = median(pieces.filter((p) => p.base && p.base.x1 - p.base.x0 > 150).map((p) => (p.base.y1 - p.base.y0) / (p.base.x1 - p.base.x0)));
  for (const p of pieces) {
    p.height = median(p.words.map((w) => w.bbox.y1 - w.bbox.y0));
    p.middle = median(p.words.map((w) => (w.bbox.y0 + w.bbox.y1) / 2 - slope * ((w.bbox.x0 + w.bbox.x1) / 2)));
    p.x0 = Math.min(...p.words.map((w) => w.bbox.x0)); p.x1 = Math.max(...p.words.map((w) => w.bbox.x1));
  }
  pieces.sort((a, b) => a.middle - b.middle);
  const rows = [];
  for (const p of pieces) {
    const row = rows.slice(-4).find((r) => Math.abs(r.middle - p.middle) <= 0.55 * Math.min(r.height, p.height)
      && r.pieces.every((q) => p.x0 >= q.x1 - p.height || p.x1 <= q.x0 + p.height));
    if (row) row.pieces.push(p); else rows.push({ middle: p.middle, height: p.height, pieces: [p] });
  }
  return rows.map((r) => {
    const words = r.pieces.flatMap((p) => p.words).sort((a, b) => a.bbox.x0 - b.bbox.x0);
    return words.reduce((line, w, i) => {
      if (!i) return w.text;
      return line + (w.bbox.x0 - words[i - 1].bbox.x1 > 1.6 * r.height ? '   ' : ' ') + w.text;
    }, '');
  }).join('\n');
}

async function pass(canvas, psm) {
  const w = await worker();
  await w.setParameters({ tessedit_pageseg_mode: String(psm), preserve_interword_spaces: '1', user_defined_dpi: '300' });
  const { data } = await w.recognize(canvas, { rotateAuto: true }, { text: true, blocks: true });
  const words = (data.blocks ?? []).flatMap((b) => b.paragraphs.flatMap((p) => p.lines.flatMap((l) => l.words)));
  const good = words.filter((x) => x.confidence >= 60 && /[\p{L}\d]{2}/u.test(x.text)).length;
  return { text: rowsFromBlocks(data.blocks) || data.text || '', confidence: data.confidence ?? 0, good };
}

/** Lector de una página. `first()` hace la lectura principal; `more(n)` añade otras con otro tratamiento de la imagen,
 *  para contrastarlas cuando algún dato quedó dudoso. */
export function pageReader(blob, onProgress) {
  let degrees = 0;
  const track = (from, to) => {
    onLog = (m) => {
      const reading = m.status === 'recognizing text';
      const p = typeof m.progress === 'number' ? m.progress : 0;
      onProgress?.(reading ? from + (to - from) * p : from, reading ? 'Leyendo' : 'Preparando el lector');
    };
  };
  const image = async (short) => flatten(await grayImage(blob, { short, degrees }));
  return {
    async first() {
      try {
        track(0, 1);
        // 11 = texto disperso: en fotos encuentra la columna de importes que el modo automático (3) se salta
        let best = await pass(toCanvas(await image(1800)), 11);
        if (best.good < 12 || best.confidence < 45) {      // ¿la foto está de lado o al revés?
          let turn = { good: best.good, degrees: 0 };
          for (const d of [90, -90, 180]) {
            const probe = await pass(toCanvas(flatten(await grayImage(blob, { short: 1100, degrees: d, maxPixels: 3_000_000 }))), 11);
            if (probe.good > turn.good * 1.4 + 3) turn = { good: probe.good, degrees: d };
          }
          if (turn.degrees) { degrees = turn.degrees; best = await pass(toCanvas(await image(1800)), 11); }
        }
        return { ...best, degrees };
      } finally { onLog = null; }
    },
    async more(n) {
      try {
        track(0, 1);
        // Otra resolución y otra forma de dividir la hoja: los errores de cada lectura son distintos y se compensan
        return await pass(toCanvas(await image(1500)), n === 0 ? 3 : 6);
      } finally { onLog = null; }
    },
  };
}

// Zonas donde buscar el QR: la hoja entera y, si hace falta, mitades solapadas (un QR pequeño necesita más aumento)
const WHOLE = [0, 0, 1, 1];
const PARTS = [[0, 0.5, 0.6, 0.5], [0.4, 0.5, 0.6, 0.5], [0, 0, 0.6, 0.55], [0.4, 0, 0.6, 0.55], [0, 0.25, 0.6, 0.5], [0.4, 0.25, 0.6, 0.5]];
const ECF_HINT = /e-?\s?ncf|\bE\s?[34]\d[\dO]{8}|c[oó]digo de seguridad|firma digital|electr[oó]nic/i;
/** ¿El texto parece de un comprobante electrónico? Entonces vale la pena buscar su QR a fondo. */
export const looksElectronic = (text) => ECF_HINT.test(text);

/** Texto de los códigos QR de una página ([] si no hay). Un e-CF trae ahí RNC, e-NCF, fecha y total exactos.
 *  `deep` recorre la hoja por partes: tarda más, así que solo se usa cuando el texto indica que es un e-CF. */
export async function readQr(blob, { deep = false } = {}) {
  const found = new Set();
  if (!deep && 'BarcodeDetector' in window) {
    try {
      const bmp = await createImageBitmap(blob);
      for (const c of await new window.BarcodeDetector({ formats: ['qr_code'] }).detect(bmp)) found.add(c.rawValue);
      bmp.close?.();
    } catch { /* sin detector nativo en este equipo: sigue jsQR */ }
  }
  if (found.size) return [...found];
  try {
    await loadScript('/static/vendor/jsqr/jsQR.js', 'No se pudo cargar el lector de códigos QR.');
    for (const [side, tile] of deep ? [[2000, WHOLE], ...PARTS.map((t) => [1300, t])] : [[1000, WHOLE]]) {
      const [img] = await rgbaTiles(blob, side, [tile]);
      const code = window.jsQR(img.data, img.width, img.height, { inversionAttempts: 'dontInvert' });
      if (code?.data) return [code.data];
      await new Promise((r) => { setTimeout(r, 0); });      // deja respirar a la interfaz
    }
  } catch { /* el QR es una ayuda: si falla, queda el OCR */ }
  return [];
}

export function base64ToBlob(b64, type = 'image/jpeg') {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type });
}
