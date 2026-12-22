// Borradores: lo que se está escribiendo se guarda solo en ESTE equipo, por persona y por cliente, para que salir por
// accidente (cerrar la pestaña, recargar, quedarse sin sesión) no pierda nada. Se borran al guardar, al descartarlos o a
// los 30 días. Los formularios van en localStorage; las páginas del escáner, que son imágenes, en IndexedDB.
// Nunca se guardan contraseñas ni archivos adjuntos.
import { state } from './state.js';

const PREFIX = 'phr.draft.';
const MAX_AGE = 30 * 86400000;

const owner = () => state.user?.id ?? 'anon';
/** `everywhere`: el borrador no depende del cliente activo (p. ej. la ficha de un cliente nuevo o un rol). */
export const draftKey = (name, { everywhere = false } = {}) => `${owner()}|${everywhere ? '-' : state.clientId ?? '-'}|${name}`;

export function readDraft(key) {
  try {
    const d = JSON.parse(localStorage.getItem(PREFIX + key));
    return d && Date.now() - d.at < MAX_AGE ? d : null;
  } catch { return null; }
}
export function saveDraft(key, content) {
  try { localStorage.setItem(PREFIX + key, JSON.stringify({ ...content, at: Date.now() })); return true; } catch { return false; }
}
export function dropDraft(key) {
  try { localStorage.removeItem(PREFIX + key); } catch { /* sin almacenamiento */ }
}

export function ago(at) {
  const min = Math.round((Date.now() - at) / 60000);
  if (min < 1) return 'hace un momento';
  if (min < 60) return `hace ${min} min`;
  if (min < 1440) return `hace ${Math.round(min / 60)} h`;
  const days = Math.round(min / 1440);
  return `hace ${days} ${days === 1 ? 'día' : 'días'}`;
}

/** Guarda con una pequeña pausa mientras se escribe, y en el acto si la pestaña se oculta o se cierra. */
export function autosave(save, delay = 350) {
  let timer = null;
  const flush = () => { if (timer !== null) { clearTimeout(timer); timer = null; save(); } };
  const onHide = () => { if (document.visibilityState === 'hidden') flush(); };
  document.addEventListener('visibilitychange', onHide);
  window.addEventListener('pagehide', flush);
  return {
    touch() { clearTimeout(timer); timer = setTimeout(flush, delay); },
    flush,
    cancel() { clearTimeout(timer); timer = null; },
    stop() { clearTimeout(timer); timer = null; document.removeEventListener('visibilitychange', onHide); window.removeEventListener('pagehide', flush); },
  };
}

// ---------------------------------------------------------------- escáner (IndexedDB)
let opening = null;
function open() {
  opening ??= new Promise((resolve, reject) => {
    const req = indexedDB.open('phr-drafts', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('scans');
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  }).catch((err) => { opening = null; throw err; });
  return opening;
}
async function run(mode, work) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('scans', mode);
    const req = work(tx.objectStore('scans'));
    tx.oncomplete = () => resolve(req?.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}
export const scanDrafts = {
  get: (key) => run('readonly', (s) => s.get(key)).then((d) => (d && Date.now() - d.at < MAX_AGE ? d : null)),
  put: (key, content) => run('readwrite', (s) => s.put({ ...content, at: Date.now() }, key)),
  drop: (...keys) => run('readwrite', (s) => { keys.forEach((k) => s.delete(k)); return null; }),
};

/** Limpieza al abrir la aplicación: borradores caducados. */
export function purgeDrafts() {
  try {
    for (const k of Object.keys(localStorage).filter((x) => x.startsWith(PREFIX))) if (!readDraft(k.slice(PREFIX.length))) localStorage.removeItem(k);
  } catch { /* sin almacenamiento */ }
  if (!window.indexedDB) return;
  run('readwrite', (s) => {
    s.openCursor().onsuccess = (e) => {
      const cursor = e.target.result;
      if (!cursor) return;
      if (Date.now() - cursor.value.at >= MAX_AGE) cursor.delete();
      cursor.continue();
    };
    return null;
  }).catch(() => {});
}
