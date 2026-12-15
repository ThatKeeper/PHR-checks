import { h } from './dom.js';
import { ApiError, getCsrfToken } from './api.js';

const BASE = '/api/v1';

function filenameFrom(disposition) {
  const match = /filename="?([^";]+)"?/i.exec(disposition ?? '');
  return match ? match[1] : null;
}

/** Descarga un archivo generado por el servidor (GET autenticado por cookie).
 *  Se pide con fetch en vez de un enlace directo para poder mostrar el error del servidor (p. ej. 429 o 404)
 *  en lugar de guardar un JSON de error con extensión .pdf. Lanza ApiError si falla. */
export async function downloadFile(path, fallbackName = 'archivo') {
  let response;
  try {
    response = await fetch(BASE + path, { credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'network_error', 'No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.');
  }
  if (!response.ok) {
    let error = null;
    try { error = (await response.json()).error; } catch { /* sin cuerpo JSON */ }
    if (response.status === 401) window.location.assign('/login');
    throw new ApiError(response.status, error?.code ?? 'error', error?.message ?? 'No se pudo generar el archivo.');
  }
  const url = URL.createObjectURL(await response.blob());
  const link = h('a', { href: url, download: filenameFrom(response.headers.get('content-disposition')) ?? fallbackName });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 15000);
}

/** Igual que downloadFile, pero el archivo se genera con POST (lleva datos en el cuerpo, p. ej. lo leído por el OCR). */
export async function downloadPost(path, body, fallbackName = 'archivo') {
  let response;
  try {
    response = await fetch(BASE + path, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': getCsrfToken() ?? '' },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'network_error', 'No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.');
  }
  if (!response.ok) {
    let error = null;
    try { error = (await response.json()).error; } catch { /* sin cuerpo JSON */ }
    if (response.status === 401) window.location.assign('/login');
    throw new ApiError(response.status, error?.code ?? 'error', error?.message ?? 'No se pudo generar el archivo.', error?.details ?? null);
  }
  const url = URL.createObjectURL(await response.blob());
  const link = h('a', { href: url, download: filenameFrom(response.headers.get('content-disposition')) ?? fallbackName });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 15000);
}
