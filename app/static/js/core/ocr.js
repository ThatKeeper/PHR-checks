// OCR en el navegador con tesseract.js (servido desde /static/vendor/tesseract). Las imágenes de los documentos se
// procesan en este equipo y nunca se envían a un servicio externo; al servidor solo llega el texto reconocido.
const BASE = '/static/vendor/tesseract';
let workerPromise = null;
let onLog = null;

function loadScript(src) {
  return new Promise((resolve, reject) => {
    if (window.Tesseract) { resolve(); return; }
    const el = document.createElement('script');
    el.src = src;
    el.async = true;
    el.onload = () => resolve();
    el.onerror = () => reject(new Error('No se pudo cargar el lector de texto (OCR).'));
    document.head.append(el);
  });
}

async function worker() {
  if (!workerPromise) {
    workerPromise = (async () => {
      await loadScript(`${BASE}/tesseract.min.js`);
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

/** Reconoce el texto de una imagen (Blob). onProgress(0..1, etapa). */
export async function recognize(blob, onProgress) {
  onLog = (m) => {
    if (!onProgress) return;
    const stage = m.status === 'recognizing text' ? 'Leyendo' : 'Preparando el lector';
    onProgress(typeof m.progress === 'number' ? m.progress : 0, stage);
  };
  try {
    const w = await worker();
    const { data } = await w.recognize(blob);
    return data.text ?? '';
  } finally {
    onLog = null;
  }
}

export function base64ToBlob(b64, type = 'image/jpeg') {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type });
}
