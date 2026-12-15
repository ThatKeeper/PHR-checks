// Configuración → Usuarios y roles.
// Propietario y administradores: ven a todos, eligen el rol de cada persona (administrador, usuario o solo lectura),
// aprueban solicitudes eligiendo su rol, activan o desactivan cuentas y configuran el registro.
// Un usuario con permiso de aprobar solo ve y decide las solicitudes pendientes. El servidor aplica todas las reglas.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { state } from '../core/state.js';
import { formatDateTime } from '../core/format.js';
import { confirmDialog } from '../components/dialog.js';
import { toast } from '../components/toast.js';

const ROLES = {
  owner: { label: 'Propietario', text: 'Todo, incluido nombrar o quitar administradores y conectar Google Drive.' },
  admin: { label: 'Administrador', text: 'Todo con los datos y gestiona usuarios (aprobar, desactivar, cambiar entre usuario y solo lectura).' },
  member: { label: 'Usuario', text: 'Registra, edita, escanea y exporta los datos de todos los clientes. Aprueba solicitudes solo si se lo permites.' },
  readonly: { label: 'Solo lectura', text: 'Ve y descarga todo (reportes, TXT, Excel, PDF), pero no puede crear, cambiar ni borrar nada.' },
};
const FILTERS = [
  ['all', 'Todos'], ['pending', 'Pendientes'], ['admin', 'Administradores'], ['member', 'Usuarios'], ['readonly', 'Solo lectura'], ['inactive', 'Desactivados'],
];

export function usersCards(signal) {
  const me = state.user;
  if (!me) return [];
  const isOwner = me.role === 'owner';
  const isAdmin = isOwner || me.role === 'admin';
  if (!isAdmin && !me.can_approve) return [];

  const ui = { items: [], filter: 'all', q: '' };
  const list = h('div', { class: 'device-list users-list', 'aria-live': 'polite' });
  const counts = h('p', { class: 'note users-count' });

  // ------------------------------------------------------------------ registro (solo administración)
  const enabled = h('input', { type: 'checkbox', id: 'reg-enabled' });
  const approver = h('input', { class: 'input', type: 'email', id: 'reg-approver', autocomplete: 'off', placeholder: 'Vacío = correo del propietario' });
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
      ? `Las solicitudes llegan a ${cfg.effective_approver_email ?? 'el correo del propietario'} con un enlace para aprobarlas o rechazarlas.`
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
    if (key === 'inactive') return u.status === 'active' && !u.is_active;
    return u.status === 'active' && u.is_active && (u.role === key || (key === 'admin' && u.role === 'owner'));
  }

  // ------------------------------------------------------------------ reglas de la interfaz (iguales a las del servidor)
  const canManage = (u) => isAdmin && u.id !== me.id && u.role !== 'owner' && (isOwner || u.role !== 'admin');
  const roleOptions = () => Object.entries(ROLES).filter(([k]) => k !== 'owner' && (k !== 'admin' || isOwner));

  function roleSelect(u, { pending = false } = {}) {
    const select = h('select', { class: 'select select--sm', 'aria-label': `Rol de ${u.full_name ?? u.email}` },
      roleOptions().map(([k, r]) => h('option', { value: k, selected: k === (pending ? 'member' : u.role) }, r.label)));
    if (!pending) {
      select.addEventListener('change', async () => {
        const previous = u.role;
        select.disabled = true;
        try {
          Object.assign(u, await api(`/users/${u.id}/role`, { method: 'PUT', body: { role: select.value } }));
          toast.success(`${u.full_name ?? u.email} ahora es ${ROLES[u.role].label.toLowerCase()}.`);
          render();
        } catch (err) { select.value = previous; toast.error(err.message); } finally { select.disabled = false; }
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
      if (canManage(u)) {
        controls.push(h('label', { class: 'users-role' }, h('span', { class: 'sr-only' }, 'Rol'), roleSelect(u)));
        if (u.role === 'member' && u.is_active) controls.push(approverToggle(u));
        controls.push(u.is_active
          ? h('button', { class: 'btn btn--ghost btn--sm users-danger', type: 'button', onclick: () => deactivate(u) }, 'Desactivar')
          : h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => act(u, 'activate', 'Usuario activado.') }, 'Activar'));
      } else {
        controls.push(h('span', { class: `role-pill role-pill--${u.role}` }, ROLES[u.role]?.label ?? u.role));
      }
    }
    return h('div', { class: `device users-row ${inactive ? 'is-inactive' : ''}` },
      h('div', { class: 'device__icon' }, icon('user', { size: 18 })),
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
    try { await api(`/users/${u.id}/${action}`, { method: 'POST', body }); toast.success(message); load(); }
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
      const data = await api('/users', { signal });
      renderConfig(data.registration);
      ui.items = data.items;
      if (!isAdmin) ui.filter = 'pending';
      render();
    } catch (err) {
      if (err.name === 'AbortError') return;
      list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }
  load();

  const legend = h('details', { class: 'reference roles-legend' }, h('summary', {}, '¿Qué puede hacer cada rol?'),
    h('dl', { class: 'roles-legend__list' }, Object.values(ROLES).flatMap((r) => [h('dt', {}, r.label), h('dd', {}, r.text)])));

  return [h('section', { class: 'card', 'aria-labelledby': 'users-title' },
    h('div', { class: 'card__header' }, h('div', {},
      h('h2', { id: 'users-title' }, isAdmin ? 'Usuarios y roles' : 'Solicitudes de acceso'),
      h('p', {}, isAdmin
        ? 'Elige el rol de cada persona: administrador, usuario o solo lectura. Los cambios valen al instante, sin que tenga que volver a entrar.'
        : 'Te permitieron aprobar o rechazar a las personas que piden acceso.'))),
    isAdmin ? h('div', { class: 'card__body stack stack--tight' }, legend, form) : null,
    h('div', { class: 'card__body users-toolbar' }, isAdmin ? search : null, chips, counts),
    list)];
}
