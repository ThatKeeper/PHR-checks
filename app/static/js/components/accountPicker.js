import { api } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { state } from '../core/state.js';
import { attachSuggest } from './suggest.js';

const SEP = ' · ';
const norm = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
let cache = { client: null, promise: null };

/** Catálogo de cuentas del cliente activo (se pide una vez por cliente). */
export function loadAccounts({ fresh = false } = {}) {
  if (fresh || cache.client !== state.clientId || !cache.promise) {
    const client = state.clientId;
    const promise = (async () => {
      const all = [];
      for (;;) {
        const res = await api(scoped('/accounts', { limit: 200, offset: all.length }));
        all.push(...res.items);
        if (!res.items.length || all.length >= res.total) return all;
      }
    })();
    promise.catch(() => { if (cache.promise === promise) cache = { client: null, promise: null }; });
    cache = { client, promise };
  }
  return cache.promise;
}

/** Convierte un campo de texto en un buscador de cuentas por código, nombre o uso. `groups`: grupos permitidos. */
export function accountControl(input, { groups = null } = {}) {
  let wanted = '';
  const usable = (list) => list.filter((a) => a.is_active && (!groups || groups.includes(a.group_key)) && !list.some((b) => a.level < 3 && b.code.startsWith(`${a.code}.`)));
  const { wrap } = attachSuggest(input, {
    minLength: 0, delay: 60, openOnFocus: true, autoSelect: false,
    fetch: async (text) => {
      const words = norm(text.split(SEP)[0]).split(/\s+/).filter(Boolean);
      return usable(await loadAccounts()).filter((a) => words.every((w) => a.code.startsWith(w) || norm(`${a.name} ${a.usage ?? ''}`).includes(w))).slice(0, 12);
    },
    view: (a) => ({ title: `${a.code}${SEP}${a.name}`, meta: a.usage }),
    onPick: (a) => { input.value = `${a.code}${SEP}${a.name}`; input.dispatchEvent(new Event('input', { bubbles: true })); },
  });
  return {
    input, node: wrap,
    get: () => input.value.split(SEP)[0].trim(),
    set: (code) => {
      wanted = code || '';
      input.value = wanted;
      if (wanted) loadAccounts().then((list) => { const a = list.find((x) => x.code === wanted); if (a && input.value === wanted) input.value = `${a.code}${SEP}${a.name}`; }).catch(() => {});
    },
  };
}
