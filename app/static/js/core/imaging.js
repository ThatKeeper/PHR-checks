// Procesado de imágenes en el navegador (WYSIWYG): reducir, girar y recortar. El servidor vuelve a
// normalizar y valida; esto solo evita subir fotos enormes y deja ver exactamente lo que se guardará.
//
// De cada foto se guardan DOS versiones: la que irá al PDF (ligera) y la de lectura (`source`), con más resolución.
// El OCR usa siempre la segunda: en un ticket largo, reducir el lado mayor a 2339 px dejaba letras de 8 px ilegibles.
export const MAX_SIDE = 2339; // A4 a 200 ppp
const SOURCE_PIXELS = 16_000_000;
const QUALITY = 0.85;

function toBlob(canvas, quality = QUALITY) {
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('No se pudo procesar la imagen.'))), 'image/jpeg', quality));
}

function canvasFor(width, height, read = false) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width));
  canvas.height = Math.max(1, Math.round(height));
  const ctx = canvas.getContext('2d', read ? { willReadFrequently: true } : undefined);
  ctx.fillStyle = '#fff'; // las transparencias se aplanan sobre blanco
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingQuality = 'high';
  return { canvas, ctx };
}

async function decode(blob) {
  try { return await createImageBitmap(blob); } // respeta la orientación EXIF
  catch { throw new Error('No se pudo leer la imagen. Prueba con un archivo JPG o PNG.'); }
}

function draw(image, w, h, scale, quality) {
  const { canvas, ctx } = canvasFor(w * scale, h * scale);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  return toBlob(canvas, quality);
}

/** {blob, source}: la versión para el PDF y la de lectura. */
async function bothVersions(image, w, h) {
  const blob = await draw(image, w, h, Math.min(1, MAX_SIDE / Math.max(w, h)), QUALITY);
  const source = await draw(image, w, h, Math.min(1, Math.sqrt(SOURCE_PIXELS / (w * h))), 0.93);
  return { blob, source };
}

export async function filePage(file) {
  const bmp = await decode(file);
  try { return await bothVersions(bmp, bmp.width, bmp.height); } finally { bmp.close?.(); }
}

export const framePage = (video) => bothVersions(video, video.videoWidth, video.videoHeight);

/** Foto de perfil: el cuadrado central, reducido. */
export async function squarePhoto(file, side = 512) {
  const bmp = await decode(file);
  const cut = Math.min(bmp.width, bmp.height); const size = Math.min(side, cut);
  const { canvas, ctx } = canvasFor(size, size);
  ctx.drawImage(bmp, (bmp.width - cut) / 2, (bmp.height - cut) / 2, cut, cut, 0, 0, size, size);
  bmp.close?.();
  return toBlob(canvas, 0.9);
}

/** degrees: 90 (horario), 180 o -90 (antihorario). */
export async function rotate(blob, degrees) {
  const bmp = await decode(blob);
  const flat = degrees % 180 === 0;
  const { canvas, ctx } = canvasFor(flat ? bmp.width : bmp.height, flat ? bmp.height : bmp.width);
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate((degrees * Math.PI) / 180);
  ctx.drawImage(bmp, -bmp.width / 2, -bmp.height / 2);
  bmp.close?.();
  return toBlob(canvas, 0.92);
}

/** Recorte por márgenes en fracciones (0–1): {left, top, right, bottom}. */
export async function crop(blob, { left, top, right, bottom }) {
  const bmp = await decode(blob);
  const sx = bmp.width * left; const sy = bmp.height * top;
  const sw = bmp.width * (1 - left - right); const sh = bmp.height * (1 - top - bottom);
  if (sw < 20 || sh < 20) throw new Error('El recorte es demasiado pequeño.');
  const { canvas, ctx } = canvasFor(sw, sh);
  ctx.drawImage(bmp, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
  bmp.close?.();
  return toBlob(canvas, 0.92);
}

// ---------------------------------------------------------------- preparación para el OCR
/** Imagen en gris al tamaño que mejor lee Tesseract (letras de unos 30 px). `short`: lado corto deseado. */
export async function grayImage(blob, { short = 1800, maxPixels = 13_000_000, degrees = 0 } = {}) {
  const bmp = await decode(blob);
  const side = Math.min(bmp.width, bmp.height);
  let scale = side < short ? Math.min(short / side, 2.5) : Math.max(short / side, Math.min(1, (short * 1.2) / side));
  scale = Math.min(scale, Math.sqrt(maxPixels / (bmp.width * bmp.height)));
  const w = bmp.width * scale; const h = bmp.height * scale;
  const turned = Math.abs(degrees) % 180 === 90;
  const { canvas, ctx } = canvasFor(turned ? h : w, turned ? w : h, true);
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate((degrees * Math.PI) / 180);
  ctx.drawImage(bmp, -w / 2, -h / 2, w, h);
  bmp.close?.();
  const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const gray = new Uint8ClampedArray(canvas.width * canvas.height);
  for (let i = 0, p = 0; p < gray.length; i += 4, p += 1) gray[p] = (data[i] * 77 + data[i + 1] * 150 + data[i + 2] * 29) >> 8;
  return { gray, width: canvas.width, height: canvas.height };
}

/** Quita sombras y luz desigual: divide cada punto entre el tono del papel a su alrededor y estira el contraste. */
export function flatten({ gray, width, height }) {
  const size = Math.max(16, Math.round(Math.min(width, height) / 45));
  const cols = Math.ceil(width / size); const rows = Math.ceil(height / size);
  let paper = new Float32Array(cols * rows);
  const hist = new Uint32Array(64);
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      hist.fill(0);
      let n = 0;
      const y1 = Math.min(height, (r + 1) * size); const x1 = Math.min(width, (c + 1) * size);
      for (let y = r * size; y < y1; y += 2) for (let x = c * size; x < x1; x += 2) { hist[gray[y * width + x] >> 2] += 1; n += 1; }
      let left = n * 0.2; let bin = 63;      // percentil 80: el papel, no la tinta
      while (bin > 0 && left > hist[bin]) { left -= hist[bin]; bin -= 1; }
      paper[r * cols + c] = bin * 4 + 2;
    }
  }
  // El máximo de los vecinos ignora los bloques llenos de tinta; el promedio posterior evita escalones
  const around = (src, fn) => {
    const out = new Float32Array(src.length);
    for (let r = 0; r < rows; r += 1) for (let c = 0; c < cols; c += 1) {
      const vals = [];
      for (let y = Math.max(0, r - 1); y <= Math.min(rows - 1, r + 1); y += 1) for (let x = Math.max(0, c - 1); x <= Math.min(cols - 1, c + 1); x += 1) vals.push(src[y * cols + x]);
      out[r * cols + c] = fn(vals);
    }
    return out;
  };
  paper = around(around(paper, (v) => Math.max(...v)), (v) => v.reduce((a, b) => a + b, 0) / v.length);
  const out = new Uint8ClampedArray(gray.length);
  for (let y = 0; y < height; y += 1) {
    const fy = Math.min(rows - 1, Math.max(0, y / size - 0.5)); const r0 = Math.floor(fy); const r1 = Math.min(rows - 1, r0 + 1); const wy = fy - r0;
    for (let x = 0; x < width; x += 1) {
      const fx = Math.min(cols - 1, Math.max(0, x / size - 0.5)); const c0 = Math.floor(fx); const c1 = Math.min(cols - 1, c0 + 1); const wx = fx - c0;
      const top = paper[r0 * cols + c0] * (1 - wx) + paper[r0 * cols + c1] * wx;
      const bottom = paper[r1 * cols + c0] * (1 - wx) + paper[r1 * cols + c1] * wx;
      const ratio = gray[y * width + x] / Math.max(50, top * (1 - wy) + bottom * wy);
      out[y * width + x] = (ratio - 0.25) * 340;      // tinta tenue (térmica) más oscura, papel en blanco puro
    }
  }
  return { gray: out, width, height };
}

export function toCanvas({ gray, width, height }) {
  const { canvas, ctx } = canvasFor(width, height);
  const img = ctx.createImageData(width, height);
  for (let p = 0, i = 0; p < gray.length; p += 1, i += 4) { img.data[i] = gray[p]; img.data[i + 1] = gray[p]; img.data[i + 2] = gray[p]; img.data[i + 3] = 255; }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

/** Trozo de una imagen en RGBA, como lo pide el lector de códigos QR. */
export async function rgbaTiles(blob, maxSide, tiles) {
  const bmp = await decode(blob);
  const out = tiles.map(([x, y, w, h]) => {
    const sw = bmp.width * w; const sh = bmp.height * h;
    const scale = Math.min(2, maxSide / Math.max(sw, sh));
    const { canvas, ctx } = canvasFor(sw * scale, sh * scale, true);
    ctx.drawImage(bmp, bmp.width * x, bmp.height * y, sw, sh, 0, 0, canvas.width, canvas.height);
    return ctx.getImageData(0, 0, canvas.width, canvas.height);
  });
  bmp.close?.();
  return out;
}
