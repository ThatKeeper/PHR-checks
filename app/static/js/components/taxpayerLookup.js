import { h } from '../core/dom.js';
import { api, qs } from '../core/api.js';
import { attachSuggest } from './suggest.js';

const digitsOf = (text) => String(text ?? '').replace(/[\s-]/g, '');

/** Dígito verificador del RNC (9) y la cédula (11), igual que en el servidor. */
export function validId(d) {
  if (/^\d{9}$/.test(d)) {
    const rest = [7, 9, 8, 6, 5, 4, 3, 2].reduce((sum, w, i) => sum + w * Number(d[i]), 0) % 11;
    return Number(d[8]) === (rest === 0 ? 2 : rest === 1 ? 1 : 11 - rest);
  }
  if (/^\d{11}$/.test(d)) {
    const sum = [...d.slice(0, 10)].reduce((acc, c, i) => { const n = Number(c) * (i % 2 ? 2 : 1); return acc + Math.floor(n / 10) + (n % 10); }, 0);
    return (10 - (sum % 10)) % 10 === Number(d[10]);
  }
  return false;
}

/** Autocompletado con el directorio de contribuyentes, MIENTRAS se escribe:
 *  - En el RNC o la cédula, desde el tercer dígito aparecen las coincidencias. Cuando solo queda una (o el número está
 *    completo), el nombre se rellena solo, sin salir del campo; si se sigue escribiendo otro número, se retira.
 *  - En el nombre, se sugieren contribuyentes y al elegir uno se completa su RNC.
 *  Nunca pisa un nombre escrito a mano. `onParty(rnc)` avisa cuando el tercero queda identificado. */
export function attachLookup({ rncInput, nameInput, hintHost, onParty = null }) {
  const hint = h('p', { class: 'lookup-hint', 'aria-live': 'polite' });
  hintHost.append(hint);
  let autoName = null; let lastParty = null;
  const notify = (el) => el.dispatchEvent(new Event('input', { bubbles: true }));
  const say = (text, tone = 'ok') => { hint.textContent = text; hint.dataset.tone = tone; };
  const fetchItems = async (q, signal) => (await api(`/taxpayers/suggest${qs({ q })}`, { signal })).items;
  const view = (t) => ({ title: t.name, meta: t.rnc });

  function fillName(value) {
    const current = nameInput.value.trim();
    if (current && current !== autoName) return;      // lo escribió una persona
    nameInput.value = value ?? ''; autoName = value;
    notify(nameInput);
  }
  function identified(rnc) { if (rnc !== lastParty) { lastParty = rnc; onParty?.(rnc); } }
  function choose(t) {
    rncInput.value = t.rnc; nameInput.value = t.name; autoName = t.name;
    notify(rncInput); notify(nameInput);
    say(`${t.name} · RNC/cédula ${t.rnc}`);
    identified(t.rnc);
  }

  const rncList = attachSuggest(rncInput, {
    minLength: 3, delay: 90, view, onPick: choose,
    fetch: (text, signal) => { const d = digitsOf(text); return /^\d{3,11}$/.test(d) ? fetchItems(d, signal) : []; },
    onResults(items, text) {
      const d = digitsOf(text);
      const exact = items.find((t) => t.rnc === d);
      const complete = d.length === 9 || d.length === 11;
      if (exact) {
        fillName(exact.name); say(`En el directorio: ${exact.name}`);
        if (items.length === 1) rncList.close();
        identified(exact.rnc);
      } else if (items.length === 1 && d.length >= 5) {
        fillName(items[0].name); say(`Parece ${items[0].name} (${items[0].rnc}). Pulsa Tab o ↵ para completarlo.`);
      } else {
        if (autoName !== null && nameInput.value.trim() === autoName) fillName('');
        if (complete && !items.length) say(validId(d) ? 'Número válido. No está en el directorio: escribe el nombre y se recordará.' : 'El dígito verificador no coincide: revisa el número.', validId(d) ? 'info' : 'warn');
        else say(items.length > 1 ? `${items.length === 8 ? 'Más de 8' : items.length} coincidencias: sigue escribiendo o elige una.` : '', 'info');
        if (complete) identified(d); else lastParty = null;
      }
    },
  });
  attachSuggest(nameInput, { minLength: 2, delay: 160, autoSelect: false, view, onPick: choose, fetch: fetchItems });
  nameInput.addEventListener('input', (e) => { if (e.isTrusted) autoName = null; });
}

/** Conecta el autocompletado a los campos de un formulario (`openForm`). */
export function attachTaxpayerLookup(controls, { rncField = 'third_party_rnc', nameField = 'third_party_name', onParty = null } = {}) {
  const rnc = controls.find((c) => c.field.name === rncField);
  const name = controls.find((c) => c.field.name === nameField);
  if (rnc && name) attachLookup({ rncInput: rnc.control.input, nameInput: name.control.input, hintHost: rnc.wrap, onParty });
}
