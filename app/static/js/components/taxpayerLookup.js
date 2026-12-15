import { h } from '../core/dom.js';
import { api } from '../core/api.js';

let listUid = 0;

/** Autocompletado del tercero con el directorio de contribuyentes (la antigua hoja «BD»):
 *  - Al escribir un RNC/cédula conocido, se completa el nombre (si estaba vacío o lo había puesto el directorio).
 *  - Al escribir el nombre, se sugieren contribuyentes; al elegir uno se completa su RNC. */
export function attachTaxpayerLookup(controls, { rncField = 'third_party_rnc', nameField = 'third_party_name' } = {}) {
  const rnc = controls.find((c) => c.field.name === rncField);
  const name = controls.find((c) => c.field.name === nameField);
  if (!rnc || !name) return;
  const hint = h('p', { class: 'lookup-hint', 'aria-live': 'polite' });
  rnc.wrap.append(hint);
  let autoName = null;

  rnc.control.input.addEventListener('change', async () => {
    const digits = rnc.value().replace(/\D/g, '');
    hint.textContent = '';
    if (digits.length !== 9 && digits.length !== 11) return;
    try {
      const found = await api(`/taxpayers/${digits}`);
      const current = name.value().trim();
      if (!current || current === autoName) {
        name.control.set(found.name);
        autoName = found.name;
        name.control.input.dispatchEvent(new Event('input', { bubbles: true }));
      }
      hint.textContent = `En el directorio: ${found.name}`;
    } catch { /* no está en el directorio: se escribe a mano y se aprenderá al guardar */ }
  });

  const listId = `taxpayers-${++listUid}`;
  const datalist = h('datalist', { id: listId });
  name.control.input.setAttribute('list', listId);
  name.wrap.append(datalist);
  const byLabel = new Map();
  let timer = null;
  name.control.input.addEventListener('input', () => {
    clearTimeout(timer);
    const text = name.value().trim();
    const chosen = byLabel.get(text);
    if (chosen) {           // se eligió una sugerencia: «Nombre» y su RNC
      name.control.set(chosen.name);
      autoName = chosen.name;
      if (!rnc.value().trim()) { rnc.control.set(chosen.rnc); hint.textContent = `RNC ${chosen.rnc} tomado del directorio`; }
      return;
    }
    if (text.length < 3) return;
    timer = setTimeout(async () => {
      try {
        const res = await api(`/taxpayers?q=${encodeURIComponent(text)}&limit=8`);
        byLabel.clear();
        datalist.replaceChildren(...res.items.map((t) => {
          const value = `${t.name} — ${t.rnc}`;
          byLabel.set(value, t);
          return h('option', { value });
        }));
      } catch { /* sin sugerencias */ }
    }, 220);
  });
}
