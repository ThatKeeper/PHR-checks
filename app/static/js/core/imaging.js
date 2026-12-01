// Procesado de imágenes en el navegador (WYSIWYG): reducir, girar y recortar. El servidor vuelve a
// normalizar y valida; esto solo evita subir fotos enormes y deja ver exactamente lo que se guardará.
export const MAX_SIDE = 2339; // A4 a 200 ppp
const QUALITY = 0.85;

function toBlob(canvas) {
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('No se pudo procesar la imagen.'))), 'image/jpeg', QUALITY));
}

function canvasFor(width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width));
  canvas.height = Math.max(1, Math.round(height));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff'; // las transparencias se aplanan sobre blanco
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  return { canvas, ctx };
}

async function decode(blob) {
  try { return await createImageBitmap(blob); } // respeta la orientación EXIF
  catch { throw new Error('No se pudo leer la imagen. Prueba con un archivo JPG o PNG.'); }
}

export async function fileToJpeg(file) {
  const bmp = await decode(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const { canvas, ctx } = canvasFor(bmp.width * scale, bmp.height * scale);
  ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  bmp.close?.();
  return toBlob(canvas);
}

export async function frameToJpeg(video) {
  const w = video.videoWidth; const h = video.videoHeight;
  const scale = Math.min(1, MAX_SIDE / Math.max(w, h));
  const { canvas, ctx } = canvasFor(w * scale, h * scale);
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  return toBlob(canvas);
}

/** degrees: 90 (horario) o -90 (antihorario). */
export async function rotate(blob, degrees) {
  const bmp = await decode(blob);
  const { canvas, ctx } = canvasFor(bmp.height, bmp.width);
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate((degrees * Math.PI) / 180);
  ctx.drawImage(bmp, -bmp.width / 2, -bmp.height / 2);
  bmp.close?.();
  return toBlob(canvas);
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
  return toBlob(canvas);
}
