import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { openForm } from '../components/form.js';
import { can } from '../core/state.js';
import { toast } from '../components/toast.js';

const failure = (box, err) => box.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));

// "facturas: factura, invoice | pdf, png"  ⇄  {category, keywords[], extensions[]}
const toLine = (r) => `${r.category}: ${r.keywords.join(', ')}${r.extensions.length ? ` | ${r.extensions.join(', ')}` : ''}`;
function parseRules(text) {
  return text.split('\n').map((l) => l.trim()).filter(Boolean).map((line) => {
    const [category, rest = ''] = [line.slice(0, line.indexOf(':')), line.slice(line.indexOf(':') + 1)];
    const [kw = '', ext = ''] = rest.split('|');
    const list = (s) => s.split(',').map((x) => x.trim()).filter(Boolean);
    return { category: line.includes(':') ? category.trim() : line, keywords: list(kw), extensions: list(ext) };
  });
}

/** Devuelve [tarjeta de categorías, tarjeta de reglas]. */
export function documentSettingsCards(signal) {
  const catBox = h('section', { class: 'card', 'aria-labelledby': 'cat-title' });
  const ruleBox = h('section', { class: 'card', 'aria-labelledby': 'rule-title' });
  let categories = [];

  async function loadCategories() {
    catBox.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      categories = (await api('/document-categories', { signal })).items;
      const rows = categories.map((c) => h('tr', {},
        h('th', { scope: 'row' }, c.name),
        h('td', {}, c.slug),
        h('td', {}, h('span', { class: `badge ${c.is_active ? 'badge--success' : ''}` }, c.is_active ? 'Activa' : 'Desactivada')),
        h('td', { class: 'table__actions' }, !can('office') ? null : h('div', { class: 'row-actions' },
          h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => editCategory(c) }, 'Editar'),
          h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => toggle(c) }, c.is_active ? 'Desactivar' : 'Activar')))));
      const head = h('tr', {}, ...['Nombre', 'Identificador', 'Estado'].map((t) => h('th', { scope: 'col' }, t)), h('th', { scope: 'col' }, h('span', { class: 'sr-only' }, 'Acciones')));
      catBox.replaceChildren(
        h('div', { class: 'card__header' },
          h('div', {}, h('h2', { id: 'cat-title' }, 'Categorías documentales'), h('p', {}, 'Se usan para clasificar los documentos de todos los clientes.')),
          can('office') ? h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => editCategory(null) }, 'Nueva categoría') : null),
        h('div', { class: 'table-wrap', role: 'region', tabindex: '0', 'aria-label': 'Categorías documentales' },
          h('table', { class: 'table' }, h('thead', {}, head), h('tbody', {}, ...rows))));
    } catch (err) { if (err.name !== 'AbortError') failure(catBox, err); }
  }
  async function toggle(c) {
    try { await api(`/document-categories/${c.id}`, { method: 'PATCH', body: { is_active: !c.is_active } }); toast.success(c.is_active ? 'Categoría desactivada.' : 'Categoría activada.'); loadCategories(); loadRules(); }
    catch (err) { toast.error(err.message); }
  }
  async function editCategory(c) {
    const saved = await openForm({
      title: c ? `Editar ${c.name}` : 'Nueva categoría',
      description: c ? 'El identificador no cambia al renombrar, así que las reglas siguen funcionando.' : null,
      fields: [{ name: 'name', label: 'Nombre', type: 'text', required: true, wide: true }, { name: 'description', label: 'Descripción', type: 'text', nullable: true, wide: true }],
      values: c ? { name: c.name, description: c.description ?? '' } : {},
      onSubmit: async (v) => { await api(c ? `/document-categories/${c.id}` : '/document-categories', { method: c ? 'PATCH' : 'POST', body: { name: v.name, description: v.description || null } }); toast.success(c ? 'Categoría actualizada.' : 'Categoría creada.'); },
    });
    if (saved) loadCategories();
  }

  async function loadRules() {
    ruleBox.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const { rules } = await api('/settings/document-rules', { signal });
      ruleBox.replaceChildren(
        h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'rule-title' }, 'Reglas de clasificación'),
          h('p', {}, 'Sugieren una categoría según el nombre o el tipo del archivo. Nunca clasifican solas: tú confirmas.')),
          can('office') ? h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => editRules(rules) }, 'Editar reglas') : null),
        h('ul', { class: 'plain-list card__body' }, rules.map((r) => h('li', {}, h('strong', {}, r.category),
          h('span', { class: 'plain-list__meta' }, [r.keywords.length ? `Palabras: ${r.keywords.join(', ')}` : null, r.extensions.length ? `Extensiones: ${r.extensions.join(', ')}` : null].filter(Boolean).join(' · '))))));
    } catch (err) { if (err.name !== 'AbortError') failure(ruleBox, err); }
  }
  async function editRules(rules) {
    const saved = await openForm({
      title: 'Reglas de clasificación', wide: true,
      description: 'Una regla por línea: identificador-de-categoría: palabra1, palabra2 | ext1, ext2 (las extensiones son opcionales).',
      fields: [{ name: 'rules', label: 'Reglas', type: 'textarea', wide: true, help: `Categorías disponibles: ${categories.map((c) => c.slug).join(', ')}.` }],
      values: { rules: rules.map(toLine).join('\n') },
      onSubmit: async (v) => { await api('/settings/document-rules', { method: 'PUT', body: { rules: parseRules(v.rules) } }); toast.success('Reglas guardadas.'); },
    });
    if (saved) loadRules();
  }

  loadCategories();
  loadRules();
  return [catBox, ruleBox];
}
