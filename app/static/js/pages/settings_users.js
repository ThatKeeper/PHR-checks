// Configuración → Usuarios.
// Quien gestiona usuarios ve a todos, elige el rol de cada persona (predeterminado o personalizado), aprueba solicitudes,
// activa o desactiva cuentas y configura el registro. El desarrollador, además, decide qué clientes ve o modifica cada una.
// Quien solo puede aprobar ve únicamente las solicitudes pendientes. El servidor aplica todas las reglas.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { state, can, emit, on } from '../core/state.js';
import { formatDateTime } from '../core/format.js';
import { avatar } from '../components/avatar.js';
import { confirmDialog } from '../components/dialog.js';
import { toast } from '../components/toast.js';
import { editUserClients } from './settings_roles.js';

const FILTERS = [['all', 'Todos'], ['pending', 'Pendientes'], ['active', 'Activos'], ['inactive', 'Desactivados']];
const APPROVE = 'users.approve'; const MANAGE = 'users.manage';

export function usersCards(signal) {
  const me = state.user;
  if (!me) return [];
  const isOwner = me.role === 'owner';
  const isAdmin = can(MANAGE);
  if (!isAdmin && !can(APPROVE) && !me.can_approve) return [];

  const ui = { items: [], roles: [], filter: 'all', q: '' };
  const list = h('div', { class: 'device-list users-list', 'aria-live': 'polite' });
  const counts = h('p', { class: 'note users-count' });

  // ------------------------------------------------------------------ registro (solo administración)
  const enabled = h('input', { type: 'checkbox', id: 'reg-enabled' });
  const approver = h('input', { class: 'input', type: 'email', id: 'reg-approver', autocomplete: 'off', placeholder: 'Vacío = correo del desarrollador' });
  const mailNote = h('p', { class: 'note' });
  const saveBtn = h('button', { class: 'btn btn--primary btn--sm', type: 'submit' }, 'Guardar');
  const form = h('form', { class: 'reg-settings', novalidate: true },
    h('label', { class: 'check' }, enabled, 'Permitir que nuevas personas soliciten acceso desde la pantalla de inicio'),
    h('div', { class: 'field' },
      h('label', { class: 'field__label', for: 'reg-approver' }, 'Correo que recibe las solicitudes'),
      h('div', { class: 'reg-settings__row' }, approver, saveBtn)),
    mailNote);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    saveBtn.classList.add('is-loading');
    try {
      renderConfig(await api('/users/registration-settings', { method: 'PUT', body: { enabled: enabled.checked, approver_email: approver.value.trim() || null } }));
      toast.success('Ajustes de registro guardados.');
    } catch (err) { toast.error(err.details?.[0]?.message ?? err.message); } finally { saveBtn.classList.remove('is-loading'); }
  });
  function renderConfig(cfg) {
    enabled.checked = cfg.enabled;
    approver.value = cfg.approver_email ?? '';
    mailNote.replaceChildren(cfg.mail_configured
      ? `Las solicitudes llegan a ${cfg.effective_approver_email ?? 'el correo del desarrollador'} con un enlace para aprobarlas o rechazarlas.`
      : h('span', { class: 'mail-off' }, icon('triangle-alert', { size: 16 }), 'El envío de correos no está configurado: las solicitudes solo aparecen en esta lista.'));
  }

  // ------------------------------------------------------------------ búsqueda y filtros
  const search = h('input', { class: 'input', type: 'search', placeholder: 'Buscar por nombre o correo', 'aria-label': 'Buscar usuarios' });
  search.addEventListener('input', () => { ui.q = search.value.trim().toLowerCase(); render(); });
  const chips = h('div', { class: 'chip-row users-filters', role: 'group', 'aria-label': 'Filtrar usuarios' });
  function renderChips() {
    chips.replaceChildren(...FILTERS.filter(([k]) => isAdmin || k === 'pending').map(([key, label]) => {
      const n = ui.items.filter((u) => matches(u, key)).length;
      return h('button', { class: `chip-btn ${ui.filter === key ? 'is-active' : ''}`, type: 'button', 'aria-pressed': String(ui.filter === key),
        onclick: () => { ui.filter = key; render(); } }, `${label} · ${n}`);
    }));
  }
  function matches(u, key) {
    if (key === 'all') return true;
    if (key === 'pending') return u.status === 'pending';
    return u.status === 'active' && u.is_active === (key === 'active');
  }

  function roleSelect(u, { pending = false } = {}) {
    const wanted = pending ? 'member' : u.role_key;
    const choices = ui.roles.some((r) => r.key === wanted) || pending ? ui.roles : [{ key: u.role_key, name: u.role_name }, ...ui.roles];
    const select = h('select', { class: 'select select--sm', 'aria-label': `Rol de ${u.full_name ?? u.email}` },
      choices.map((r) => h('option', { value: r.key, selected: r.key === wanted }, r.name)));
    if (!pending) {
      select.addEventListener('change', async () => {
        select.disabled = true;
        try {
          Object.assign(u, await api(`/users/${u.id}/role`, { method: 'PUT', body: { role: select.value } }));
          toast.success(`${u.full_name ?? u.email} ahora tiene el rol «${u.role_name}».`);
          render(); emit('users-changed');
        } catch (err) { select.value = u.role_key; toast.error(err.message); } finally { select.disabled = false; }
      });
    }
    return select;
  }

  function row(u) {
    const you = u.id === me.id;
    const inactive = u.status === 'active' && !u.is_active;
    const badges = [
      u.status === 'pending' ? h('span', { class: 'badge badge--warning' }, 'Pendiente') : null,
      u.status === 'rejected' ? h('span', { class: 'badge badge--danger' }, 'Rechazado') : null,
      inactive ? h('span', { class: 'badge badge--danger' }, 'Desactivado') : null,
      you ? h('span', { class: 'badge' }, 'Tú') : null,
    ];
    const meta = u.status === 'pending' ? `Pidió acceso el ${formatDateTime(u.created_at)}`
      : u.last_login_at ? `Último acceso: ${formatDateTime(u.last_login_at)}` : 'Todavía no ha entrado';
    const controls = [];

    if (u.status === 'pending') {
      const select = isAdmin ? roleSelect(u, { pending: true }) : null;
      controls.push(...(select ? [h('label', { class: 'users-role' }, h('span', { class: 'sr-only' }, 'Rol al aprobar'), select)] : []),
        h('button', { class: 'btn btn--primary btn--sm', type: 'button', onclick: () => act(u, 'approve', `${u.full_name ?? u.email} ya puede entrar.`, select ? { role: select.value } : undefined) }, 'Aprobar'),
        h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => act(u, 'reject', 'Solicitud rechazada.') }, 'Rechazar'));
    } else if (u.status === 'active') {
      if (u.manageable) {
        controls.push(h('label', { class: 'users-role' }, h('span', { class: 'sr-only' }, 'Rol'), roleSelect(u)));
        if (!u.approves_by_role && u.role !== 'readonly' && u.is_active) controls.push(approverToggle(u));
        if (isOwner && u.is_active) controls.push(h('button', { class: 'btn btn--secondary btn--sm', type: 'button', 'aria-label': `Clientes de ${u.full_name ?? u.email}`, onclick: () => editUserClients(u) }, 'Clientes'));
        controls.push(u.is_active
          ? h('button', { class: 'btn btn--ghost btn--sm users-danger', type: 'button', onclick: () => deactivate(u) }, 'Desactivar')
          : h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => act(u, 'activate', 'Usuario activado.') }, 'Activar'));
      } else {
        controls.push(h('span', { class: `role-pill role-pill--${u.role}` }, u.role_name));
      }
    }
    return h('div', { class: `device users-row ${inactive ? 'is-inactive' : ''}` },
      avatar(u, 'avatar--row'),
      h('div', { class: 'device__info' },
        h('div', { class: 'device__name' }, u.full_name ?? u.email, ...badges),
        h('div', { class: 'device__meta' }, `${u.email} · ${meta}`)),
      controls.length ? h('div', { class: 'row-actions users-actions' }, controls) : null);
  }

  function approverToggle(u) {
    const toggle = h('input', { type: 'checkbox', checked: u.can_approve, 'aria-label': `Permitir que ${u.full_name ?? u.email} apruebe solicitudes` });
    toggle.addEventListener('change', async () => {
      toggle.disabled = true;
      try {
        await api(`/users/${u.id}/approver`, { method: 'PUT', body: { can_approve: toggle.checked } });
        u.can_approve = toggle.checked;
        toast.success(toggle.checked ? `${u.full_name ?? u.email} ya puede aprobar solicitudes.` : `${u.full_name ?? u.email} ya no aprueba solicitudes.`);
      } catch (err) { toggle.checked = !toggle.checked; toast.error(err.message); }
      toggle.disabled = false;
    });
    return h('label', { class: 'check check--compact' }, toggle, 'Puede aprobar');
  }

  async function deactivate(u) {
    if (await confirmDialog({ title: 'Desactivar usuario', message: `${u.full_name ?? u.email} no podrá entrar y se cerrarán sus sesiones abiertas. Podrás reactivarlo cuando quieras.`, confirmLabel: 'Desactivar', danger: true })) {
      act(u, 'deactivate', 'Usuario desactivado.');
    }
  }

  async function act(u, action, message, body) {
    try { await api(`/users/${u.id}/${action}`, { method: 'POST', body }); toast.success(message); load(); emit('users-changed'); }
    catch (err) { toast.error(err.message); }
  }

  function render() {
    renderChips();
    const shown = ui.items.filter((u) => matches(u, ui.filter)
      && (!ui.q || `${u.full_name ?? ''} ${u.email}`.toLowerCase().includes(ui.q)));
    const active = ui.items.filter((u) => u.status === 'active' && u.is_active);
    counts.textContent = isAdmin
      ? `${active.length} ${active.length === 1 ? 'cuenta activa' : 'cuentas activas'} · ${ui.items.filter((u) => u.status === 'pending').length} pendientes`
      : '';
    list.replaceChildren(...(shown.length ? shown.map(row)
      : [h('div', { class: 'device' }, h('p', { class: 'note' }, ui.items.length ? 'Nadie coincide con la búsqueda o el filtro.' : 'No hay solicitudes pendientes.'))]));
  }

  async function load() {
    list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const [data, roles] = await Promise.all([api('/users', { signal }), isAdmin ? api('/roles', { signal }) : { items: [] }]);
      ui.roles = roles.items;
      renderConfig(data.registration);
      ui.items = data.items;
      if (!isAdmin) ui.filter = 'pending';
      render();
    } catch (err) {
      if (err.name === 'AbortError') return;
      list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }
  on('roles-changed', load, { signal });
  on('profile-change', load, { signal });
  load();

  return [h('section', { class: 'card', 'aria-labelledby': 'users-title' },
    h('div', { class: 'card__header' }, h('div', {},
      h('h2', { id: 'users-title' }, isAdmin ? 'Usuarios' : 'Solicitudes de acceso'),
      h('p', {}, isAdmin
        ? `Elige el rol de cada persona.${isOwner ? ' Con «Clientes» decides cuáles ve o modifica cada una.' : ''} Los cambios valen al instante, sin que tenga que volver a entrar.`
        : 'Te permitieron aprobar o rechazar a las personas que piden acceso.'))),
    isAdmin ? h('div', { class: 'card__body stack stack--tight' }, form) : null,
    h('div', { class: 'card__body users-toolbar' }, isAdmin ? search : null, chips, counts),
    list)];
}
