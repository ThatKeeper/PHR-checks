import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, ApiError } from '../core/api.js';
import { scoped, withPeriod } from '../core/scope.js';
import { pageHeader } from './page.js';
import { emptyState } from './empty.js';
import { dataTable, pagination } from './table.js';
import { periodControl, searchBox } from './toolbar.js';
import { openForm } from './form.js';
import { confirmDialog } from './dialog.js';
import { toast } from './toast.js';
import { withClient } from './guard.js';
import { can, canWrite } from '../core/state.js';
import { ago, draftKey, dropDraft, readDraft } from '../core/drafts.js';

const PAGE_SIZE = 25;

/** Fábrica de páginas de listado + alta/edición/archivado/borrado.
 *  Toda la lógica de negocio vive en el servidor; aquí solo se presentan y envían datos. */
export function crudPage(cfg) {
  const render = (view, { signal }) => {
    const ui = { q: '', offset: 0, archived: false, filters: {}, data: null };
    const g = cfg.masculine ? 'o' : 'a'; // concordancia de género en los mensajes
    const list = h('div', { 'aria-live': 'polite' });
    const header = h('div', { class: 'module-header' });
    const totalsBox = h('div', {});
    const extra = h('div', {});

    // Qué puede hacer esta persona aquí. Las secciones de la oficina (clientes, contribuyentes) dan sus propias reglas.
    const allow = { create: canWrite, edit: canWrite, archive: canWrite, remove: () => canWrite() && can('records.delete'), ...(cfg.allow ?? {}) };
    const newDraft = draftKey(`${cfg.draftName ?? cfg.endpoint}|nuevo`, { everywhere: cfg.scoped === false });

    const path = (suffix = '') => (cfg.scoped === false ? cfg.endpoint + suffix : scoped(cfg.endpoint + suffix));

    // ---------------- barra superior
    const addBtn = h('button', { class: 'btn btn--primary', type: 'button', onclick: () => openEditor(null) }, icon('plus', { size: 18 }), cfg.addLabel);
    // Un registro que se quedó a medias se anuncia aquí: no hay que acordarse de volver a abrir el formulario
    const draftBox = h('span', { class: 'draft-chip', hidden: true });
    function showDraft() {
      const d = allow.create() && !cfg.editor ? readDraft(newDraft) : null;
      draftBox.hidden = !d;
      draftBox.replaceChildren(...(d ? [h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => openEditor(null) }, icon('rotate-ccw', { size: 16 }), `Continuar borrador · ${ago(d.at)}`),
        h('button', { class: 'btn btn--ghost btn--sm btn--icon', type: 'button', 'aria-label': 'Descartar borrador', title: 'Descartar borrador', onclick: () => { dropDraft(newDraft); showDraft(); } }, icon('x', { size: 16 }))] : []));
    }
    const toolbarFilters = h('div', { class: 'toolbar__filters' });
    const toolbar = h('div', { class: 'toolbar' },
      searchBox({ placeholder: cfg.searchPlaceholder ?? 'Buscar…', onSearch: (q) => { ui.q = q; ui.offset = 0; load(); } }),
      toolbarFilters,
      cfg.archivable ? h('label', { class: 'check' }, h('input', { type: 'checkbox', onchange: (e) => { ui.archived = e.target.checked; ui.offset = 0; load(); } }), 'Ver archivados') : null,
      h('div', { class: 'toolbar__spacer' }), draftBox, allow.create() ? cfg.toolbarExtra?.({ reload: load }) : null, allow.create() ? addBtn : null);

    if (cfg.top && allow.create()) extra.append(cfg.top({ open: (preset) => openEditor(null, preset, { keep: true }), reload: load, signal }));
    view.append(...[pageHeader(cfg.title, cfg.subtitle), cfg.usesPeriod ? periodControl() : null, extra, header, toolbar, totalsBox, list].filter(Boolean));

    function renderFilters(data) {
      toolbarFilters.replaceChildren(...(cfg.filters ?? []).map((f) => {
        const options = typeof f.options === 'function' ? f.options(data) : f.options;
        const select = h('select', { class: 'select', 'aria-label': f.label }, h('option', { value: '' }, f.label), options.map((o) => h('option', { value: o.value ?? o }, o.label ?? o)));
        select.value = ui.filters[f.name] ?? '';
        select.addEventListener('change', () => { ui.filters[f.name] = select.value; ui.offset = 0; load(); });
        return select;
      }), ...(cfg.dateFilters ? ['date_from', 'date_to'].map((name) => {
        const input = h('input', { class: 'input input--date', type: 'date', 'aria-label': name === 'date_from' ? 'Subidos desde' : 'Subidos hasta', value: ui.filters[name] ?? '' });
        input.addEventListener('change', () => { ui.filters[name] = input.value; ui.offset = 0; load(); });
        return input;
      }) : []));
    }

    // ---------------- carga
    async function load() {
      list.replaceChildren(...[0, 1, 2].map(() => h('div', { class: 'skeleton skeleton--row' })));
      list.setAttribute('aria-busy', 'true');
      const params = {
        q: ui.q, limit: PAGE_SIZE, offset: ui.offset, archived: ui.archived, ...(cfg.listParams?.() ?? {}),
        ...(cfg.usesPeriod ? withPeriod() : {}), ...ui.filters,
      };
      try {
        const base = path('');
        const data = await api(base + qsJoin(base, params), { signal });
        ui.data = data;
        list.removeAttribute('aria-busy');
        if (!toolbarFilters.childElementCount || cfg.filtersFromData) renderFilters(data);
        header.replaceChildren(cfg.header?.(data) ?? '');
        totalsBox.replaceChildren(cfg.totals ? totalsView(cfg.totals(data)) : '');
        if (!data.items.length) {
          const searching = ui.q || Object.values(ui.filters).some(Boolean);
          list.replaceChildren(emptyState({
            icon: 'info',
            title: searching ? 'Sin resultados' : (ui.archived ? 'No hay registros archivados' : cfg.emptyTitle),
            text: searching ? 'Prueba con otra búsqueda o cambia los filtros.' : (ui.archived ? '' : cfg.emptyText),
            action: !searching && !ui.archived && allow.create() ? h('button', { class: 'btn btn--primary', type: 'button', onclick: () => openEditor(null) }, cfg.addLabel) : null,
          }));
          return;
        }
        list.replaceChildren(
          dataTable({ columns: cfg.columns, rows: data.items, actions: rowActions, caption: cfg.title }),
          pagination({ total: data.total, limit: PAGE_SIZE, offset: ui.offset, onPage: (o) => { ui.offset = o; load(); } }),
        );
      } catch (err) {
        if (err.name === 'AbortError') return;
        list.removeAttribute('aria-busy');
        list.replaceChildren(h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }),
          h('span', {}, err.message), h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar')));
      }
    }

    // ---------------- acciones
    function rowActions(row) {
      const actions = [];
      for (const a of cfg.extraActions?.(row, { reload: load }) ?? []) if ((a.readOnly || allow.edit(row)) && (!a.exports || can('export'))) actions.push(a);
      if (ui.archived) {
        if (allow.archive(row)) actions.push({ label: 'Restaurar', onClick: () => restore(row) });
      } else {
        if (allow.edit(row)) actions.push({ label: 'Editar', onClick: () => openEditor(row) });
        if (cfg.archivable && allow.archive(row)) actions.push({ label: 'Archivar', onClick: () => archive(row) });
      }
      if (cfg.editable === false) actions.splice(0, actions.length, ...actions.filter((a) => a.label !== 'Editar'));
      if (allow.remove(row)) actions.push({ label: 'Eliminar', danger: true, onClick: () => remove(row) });
      return actions;
    }
    const itemPath = (row, suffix = '') => path(`/${row.id}${suffix}`);

    async function openEditor(row, preset = null, { keep = false } = {}) {
      if (cfg.editor) return cfg.editor(row, { reload: load, signal });
      const name = cfg.draftName ?? cfg.endpoint;
      const editing = row !== null;
      let last = null;
      const saved = await openForm({
        title: editing ? cfg.editTitle(row) : cfg.addLabel,
        description: cfg.formHelp,
        fields: cfg.fields,
        values: editing ? cfg.fromRow(row) : { ...(cfg.defaults?.() ?? {}), ...(preset ?? {}) },
        submitLabel: editing ? 'Guardar cambios' : cfg.addLabel,
        draft: row ? draftKey(`${name}|${row.id}`, { everywhere: cfg.scoped === false }) : newDraft, draftNow: keep,
        wide: cfg.wide, summary: cfg.summary ?? null, againLabel: editing ? null : (cfg.againLabel ?? null),
        prepare: cfg.prepare ? (controls) => cfg.prepare(controls, { editing, row, preset }) : null,
        onSubmit: async (values) => {
          last = values;
          const body = buildBody(values, editing);
          const res = editing
            ? await api(itemPath(row), { method: 'PATCH', body })
            : await api(path(''), { method: 'POST', body });
          for (const w of res.warnings ?? []) toast.warning(w.message);
          const handled = cfg.afterSave?.(res, { editing });
          if (!handled) toast.success(editing ? `${cfg.itemName} actualizad${g}.` : `${cfg.itemName} guardad${g}.`);
        },
      });
      showDraft();
      if (saved) { cfg.onChanged?.(); load(); }
      if (saved === 'again') openEditor(null, cfg.keepForNext?.(last) ?? null);
    }

    function buildBody(values, editing) {
      const body = {};
      for (const f of cfg.fields) {
        if (f.type === 'section' || !(f.name in values)) continue;
        const v = values[f.name];
        if (v === '' || v === null) { if (f.nullable) body[f.name] = null; continue; }
        body[f.name] = v;
      }
      return cfg.toBody ? cfg.toBody(body, editing) : (editing ? body : { ...(cfg.fixedBody ?? {}), ...body });
    }

    async function archive(row) {
      if (!(await confirmDialog({ title: `Archivar ${cfg.itemName}`, message: cfg.archiveText?.(row) ?? 'Se ocultará de los listados activos, pero sus datos se conservan y podrás restaurarlo desde «Ver archivados».', confirmLabel: 'Archivar' }))) return;
      await act(() => api(itemPath(row, '/archive'), { method: 'POST' }), `${cfg.itemName} archivad${g}.`);
    }
    async function restore(row) {
      await act(() => api(itemPath(row, '/restore'), { method: 'POST' }), `${cfg.itemName} restaurad${g}.`);
    }
    async function remove(row) {
      if (cfg.remove) return cfg.remove(row, { reload: load, act });
      if (!(await confirmDialog({ title: `Eliminar ${cfg.itemName}`, message: cfg.deleteText?.(row) ?? 'Se eliminará de forma definitiva y quedará registrado en la auditoría. Esta acción no se puede deshacer.', confirmLabel: 'Eliminar definitivamente', danger: true }))) return;
      await act(() => api(itemPath(row), { method: 'DELETE' }), `${cfg.itemName} eliminad${g}.`);
    }
    async function act(call, message) {
      try { await call(); toast.success(message); cfg.onChanged?.(); } catch (err) { if (err instanceof ApiError) toast.error(err.message); else throw err; }
      load();
    }

    showDraft();
    load();
  };
  return cfg.scoped === false ? render : withClient(render);
}

// '?' o '&' según el endpoint ya tenga parámetros (los endpoints scoped traen client_id).
function qsJoin(base, params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, String(v));
  const text = p.toString();
  if (!text) return '';
  return base.includes('?') ? `&${text}` : `?${text}`;
}

export function totalsView(items) {
  return h('dl', { class: 'totals' }, items.map((t) => h('div', { class: 'totals__item' }, h('dt', {}, t.label), h('dd', { class: `tabular${typeof t.value === 'string' && t.value.startsWith('−') ? ' is-neg' : ''}` }, t.value))));
}
