// Límites que fija el servidor (atributos data-* del <body>). En el servidor local son 30 MB por archivo;
// en Vercel, 4 MB (su tope por petición). Así el navegador avisa antes de intentar subir algo que será rechazado.
const d = document.body?.dataset ?? {};
const num = (v, fallback) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : fallback);
export const LIMITS = {
  upload: num(d.maxUpload, 30 * 1024 * 1024),
  request: num(d.maxRequest, 35 * 1024 * 1024),
  scanPages: num(d.maxScanPages, 20),
};
export const mb = (bytes) => `${Math.round((bytes / 1048576) * 10) / 10} MB`;
