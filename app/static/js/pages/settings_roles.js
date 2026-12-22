// Configuración → Roles y permisos (solo el desarrollador): qué puede hacer cada rol y con qué clientes, y el acceso
// particular de cada persona. El servidor aplica todas las reglas; esto solo las edita.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { state, on, emit } from '../core/state.js';
import { draftKey } from '../core/drafts.js';
import { confirmDialog } from '../components/dialog.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';
import { LEVELS_ALL, clientAccessControl } from '../components/clientAccess.js';

function permissionsControl(catalog) {
  const boxes = catalog.map((p) => ({ p, input: h('input', { type: 'checkbox', value: p.key }) }));
  return {
    input: boxes[0].input,
    node: h('div', { class: 'checklist', role: 'group', 'aria-label': 'Permisos' }, boxes.map(({ p, input }) => h('label', { class: 'checklist__item' }, input, h('span', {}, p.label, h('small', {}, p.help))))),
    get: () => boxes.filter((b) => b.input.checked).map((b) => b.p.key),
    set: (keys) => boxes.forEach((b) => { b.input.checked = (keys || []).includes(b.p.key); }),
    validate: () => null,
  };
}

/** Clientes que ve o modifica UNA persona, por encima de su rol. Devuelve true si se guardó. */
export async function editUserClients(user) {
  let access; let roles;
  try { [access, roles] = await Promise.all([api(`/users/${user.id}/clients`), api('/roles')]); } catch (err) { toast.error(err.message); return false; }
  const control = clientAccessControl({ clients: roles.clients, inheritLabel: 'Según su rol', inherited: (id) => access.role_clients[id] ?? access.role_default });
  return openForm({
    title: `Clientes de ${user.full_name ?? user.email}`,
    description: `Su rol es «${access.role_name}». Lo que elijas aquí vale solo para esta persona y manda sobre el rol.`,
    draft: draftKey(`acceso|${user.id}`, { everywhere: true }), submitLabel: 'Guardar acceso',
    fields: [{ name: 'clients', label: 'Acceso a cada cliente', type: 'custom', control, wide: true }], values: { clients: access.clients },
    onSubmit: async (v) => { await api(`/users/${user.id}/clients`, { method: 'PUT', body: { clients: v.clients } }); toast.success('Acceso guardado. Vale desde ahora mismo.'); },
  });
}

export function rolesCards(signal) {
  if (state.user?.role !== 'owner') return [];
  const list = h('div', { class: 'device-list', 'aria-live': 'polite' });
  let data = null;

  const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  function describe(r) {
    const own = Object.keys(r.clients).length;
    return [`Clientes: ${LEVELS_ALL[r.client_access].toLowerCase()}${own ? ` (${count(own, 'excepción', 'excepciones')})` : ''}`,
      r.permissions.length === data.permissions.length ? 'todos los permisos' : count(r.permissions.length, 'permiso', 'permisos'),
      count(r.users, 'persona', 'personas')].join(' · ');
  }
  function row(r) {
    return h('div', { class: 'device' },
      h('div', { class: 'device__icon' }, icon('users', { size: 18 })),
      h('div', { class: 'device__info' },
        h('div', { class: 'device__name role-name' }, r.name, r.system ? null : h('span', { class: 'badge' }, 'Personalizado')),
        h('div', { class: 'device__meta' }, r.description ? `${r.description} ` : '', h('span', { class: 'cell-sub' }, describe(r)))),
      h('div', { class: 'row-actions' },
        h('button', { class: 'btn btn--secondary btn--sm', type: 'button', 'aria-label': `Editar el rol ${r.name}`, onclick: () => edit(r) }, 'Editar'),
        h('button', { class: 'btn btn--ghost btn--sm', type: 'button', 'aria-label': `${r.system ? 'Restablecer' : 'Eliminar'} el rol ${r.name}`, onclick: () => remove(r) }, r.system ? 'Restablecer' : 'Eliminar')));
  }

  async function edit(r) {
    const permissions = permissionsControl(data.permissions);
    let general = r?.client_access ?? 'none';
    const clients = clientAccessControl({ clients: data.clients, inheritLabel: 'General', inherited: () => general });
    const saved = await openForm({
      title: r ? `Editar rol: ${r.name}` : 'Nuevo rol', wide: true, submitLabel: r ? 'Guardar cambios' : 'Crear rol',
      description: r?.users ? `${count(r.users, 'persona tiene', 'personas tienen')} este rol: los cambios valen al instante.` : null,
      draft: draftKey(`rol|${r?.key ?? 'nuevo'}`, { everywhere: true }),
      fields: [
        ...(r?.system ? [] : [{ name: 'name', label: 'Nombre del rol', type: 'text', required: true, placeholder: 'Auxiliar contable' }, { name: 'description', label: 'Descripción', type: 'text' }]),
        { type: 'section', label: 'Clientes', help: 'Primero la regla general; después, las excepciones para clientes concretos.' },
        { name: 'client_access', label: 'Regla general (incluye los clientes nuevos)', type: 'select', wide: true, options: Object.entries(LEVELS_ALL).map(([value, label]) => ({ value, label })) },
        { name: 'clients', label: 'Excepciones por cliente', type: 'custom', control: clients, wide: true },
        { type: 'section', label: 'Permisos', help: 'Registrar y editar datos depende del acceso a cada cliente. Estos son los permisos adicionales.' },
        { name: 'permissions', label: 'Además, puede', type: 'custom', control: permissions, wide: true },
      ],
      values: r ? { ...r } : { client_access: 'none', permissions: ['export'], clients: {} },
      prepare: (controls) => {
        const c = controls.find((x) => x.field.name === 'client_access');
        const sync = () => { general = c.value() || 'none'; clients.refresh(); };
        const set = c.control.set; c.control.set = (v) => { set(v); sync(); };      // también al recuperar un borrador
        c.wrap.addEventListener('change', sync); sync();
      },
      onSubmit: async (v) => {
        await api(r ? `/roles/${r.key}` : '/roles', { method: r ? 'PUT' : 'POST', body: { name: v.name || null, description: v.description || null, permissions: v.permissions, client_access: v.client_access, clients: v.clients } });
        toast.success(r ? 'Rol actualizado.' : 'Rol creado. Asígnalo en la lista de usuarios.');
      },
    });
    if (saved) { await load(); emit('roles-changed'); }
  }

  async function remove(r) {
    const ok = await confirmDialog(r.system
      ? { title: `Restablecer «${r.name}»`, message: 'Volverá a sus permisos y acceso a clientes originales.', confirmLabel: 'Restablecer', danger: true }
      : { title: `Eliminar «${r.name}»`, message: 'El rol dejará de existir. Solo se puede si nadie lo tiene asignado.', confirmLabel: 'Eliminar', danger: true });
    if (!ok) return;
    try { await api(`/roles/${r.key}`, { method: 'DELETE' }); toast.success(r.system ? 'Rol restablecido.' : 'Rol eliminado.'); await load(); emit('roles-changed'); } catch (err) { toast.error(err.message); }
  }

  async function load() {
    if (!data) list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      data = await api('/roles', { signal });
      list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'device__icon' }, icon('lock', { size: 18 })),
        h('div', { class: 'device__info' }, h('div', { class: 'device__name' }, data.owner_name), h('div', { class: 'device__meta' }, 'Tu cuenta: administra todo, incluidos los roles, Google Drive y las copias. No se puede limitar.'))),
      ...data.items.map(row));
    } catch (err) {
      if (err.name !== 'AbortError') list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }
  on('users-changed', load, { signal });
  load();
  return [h('section', { class: 'card', 'aria-labelledby': 'roles-title' },
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'roles-title' }, 'Roles y permisos'),
      h('p', {}, 'Decide qué puede hacer cada rol y qué clientes ve o modifica. Para una sola persona, usa «Clientes» en la lista de usuarios.')),
    h('button', { class: 'btn btn--primary btn--sm', type: 'button', id: 'role-new', onclick: () => data && edit(null) }, 'Nuevo rol')),
    list)];
}
