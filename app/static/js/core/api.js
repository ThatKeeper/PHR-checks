// Cliente HTTP central: CSRF, errores uniformes y manejo de sesión expirada.
const BASE = '/api/v1';
let csrfToken = null;

export const setCsrfToken = (token) => { csrfToken = token; };
export const getCsrfToken = () => csrfToken;

export class ApiError extends Error {
  constructor(status, code, message, details = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status; // 0 = sin conexión
    this.code = code;
    this.details = details;
  }
}

export const hooks = {
  onUnauthorized: () => window.location.assign('/login'),
};

export async function api(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken;

  let response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
      signal,
    });
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new ApiError(0, 'network_error', 'No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.');
  }

  if (response.status === 204) return null;

  let data = null;
  try { data = await response.json(); } catch { /* respuesta sin cuerpo JSON */ }

  if (!response.ok) {
    const error = data?.error;
    // En /auth/login un 401 significa credenciales incorrectas, no sesión vencida.
    if (response.status === 401 && path !== '/auth/login') hooks.onUnauthorized();
    throw new ApiError(
      response.status,
      error?.code ?? 'error',
      error?.message ?? 'Ocurrió un error inesperado. Inténtalo de nuevo.',
      error?.details ?? null,
    );
  }
  return data;
}

export function qs(params = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '' || value === false) continue;
    query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : '';
}

/** Descarga binaria (vista previa). Devuelve {blob, headers}. Mismos errores que api(). */
export async function fetchBlob(path, { signal } = {}) {
  let response;
  try {
    response = await fetch(BASE + path, { credentials: 'same-origin', signal });
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new ApiError(0, 'network_error', 'No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.');
  }
  if (!response.ok) {
    let error = null;
    try { error = (await response.json()).error; } catch { /* sin cuerpo JSON */ }
    if (response.status === 401) hooks.onUnauthorized();
    throw new ApiError(response.status, error?.code ?? 'error', error?.message ?? 'No se pudo cargar el archivo.');
  }
  return { blob: await response.blob(), headers: response.headers };
}

/** Subida multipart con progreso (fetch no informa del avance de subida). onProgress(0..100). */
export function upload(path, formData, { onProgress, signal, method = 'POST' } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(method, BASE + path);
    xhr.withCredentials = true;
    xhr.setRequestHeader('Accept', 'application/json');
    if (csrfToken) xhr.setRequestHeader('X-CSRF-Token', csrfToken);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onerror = () => reject(new ApiError(0, 'network_error', 'No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.'));
    xhr.onabort = () => reject(new DOMException('Cancelado', 'AbortError'));
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* sin cuerpo JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) { resolve(data); return; }
      if (xhr.status === 401) hooks.onUnauthorized();
      const error = data?.error;
      reject(new ApiError(xhr.status, error?.code ?? 'error', error?.message ?? 'No se pudo subir el archivo.', error?.details ?? null));
    };
    signal?.addEventListener('abort', () => xhr.abort());
    xhr.send(formData);
  });
}
