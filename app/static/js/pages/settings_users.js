// Configuración → Usuarios y registro. El propietario ve todo: quién pidió acceso, quién trabaja en la oficina, quién
// puede aprobar, si el registro está abierto y a qué correo llegan las solicitudes. Un miembro con permiso de aprobar
// solo ve y decide las solicitudes pendientes.
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { state } from '../core/state.js';
import { formatDateTime } from '../core/format.js';
import { confirmDialog } from '../components/dialog.js';
import { toast } from '../components/toast.js';

const STATUS = { pending: ['Pendiente', 'badge--warning'], active: ['Activo', 'badge--success'], rejected: ['Rechazado', 'badge--danger'] };

export function usersCards(signal) {
  const owner = state.user?.role === 'owner';
  if (!owner && !state.user?.can_approve) return [];
  const list = h('div', { class: 'device-list', 'aria-live': 'polite' });
  const enabled = h('input', { type: 'checkbox', id: 'reg-enabled' });
  const approver = h('input', { class: 'input', type: 'email', id: 'reg-approver', autocomplete: 'off', placeholder: 'Vacío = tu correo' });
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
      const cfg = await api('/users/registration-settings', { method: 'PUT', body: { enabled: enabled.checked, approver_email: approver.value.trim() || null } });
      renderConfig(cfg);
      toast.success('Ajustes de registro guardados.');
    } catch (err) {
      toast.error(err.details?.[0]?.message ?? err.message);
    } finally { saveBtn.classList.remove('is-loading'); }
  });

  function renderConfig(cfg) {
    enabled.checked = cfg.enabled;
    approver.value = cfg.approver_email ?? '';
    mailNote.replaceChildren(cfg.mail_configured
      ? `Las solicitudes llegan a ${cfg.effective_approver_email ?? 'tu correo'} con un enlace para aprobarlas o rechazarlas.`
      : h('span', { class: 'mail-off' }, icon('triangle-alert', { size: 16 }),
        'El envío de correos no está configurado: las solicitudes solo aparecen en esta lista. Para recibirlas por correo, configura Gmail (ver docs/vercel.md).'));
  }

  function row(u) {
    const [label, cls] = STATUS[u.status] ?? [u.status, ''];
    const you = u.id === state.user.id;
    const actions = [];
    if (u.status === 'pending') {
      actions.push(h('button', { class: 'btn btn--primary btn--sm', type: 'button', onclick: () => act(u, 'approve', `${u.full_name ?? u.email} ya puede entrar.`) }, 'Aprobar'));
      actions.push(h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => act(u, 'reject', 'Solicitud rechazada.') }, 'Rechazar'));
    } else if (u.role !== 'owner' && owner) {
      if (u.is_active && u.status === 'active') {
        const toggle = h('input', { type: 'checkbox', checked: u.can_approve, 'aria-label': `Permitir que ${u.full_name ?? u.email} apruebe solicitudes` });
        toggle.addEventListener('change', async () => {
          toggle.disabled = true;
          try {
            await api(`/users/${u.id}/approver`, { method: 'PUT', body: { can_approve: toggle.checked } });
            toast.success(toggle.checked ? `${u.full_name ?? u.email} ya puede aprobar solicitudes.` : `${u.full_name ?? u.email} ya no aprueba solicitudes.`);
          } catch (err) { toggle.checked = !toggle.checked; toast.error(err.message); }
          toggle.disabled = false;
        });
        actions.push(h('label', { class: 'check check--compact' }, toggle, 'Puede aprobar'));
      }
      actions.push(u.is_active
        ? h('button', { class: 'btn btn--danger btn--sm', type: 'button', onclick: async () => {
          if (await confirmDialog({ title: 'Desactivar usuario', message: `${u.full_name ?? u.email} no podrá entrar y se cerrarán sus sesiones abiertas. Podrás reactivarlo cuando quieras.`, confirmLabel: 'Desactivar', danger: true })) act(u, 'deactivate', 'Usuario desactivado.');
        } }, 'Desactivar')
        : h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => act(u, 'activate', 'Usuario activado.') }, 'Activar'));
    }
    const meta = u.status === 'pending' ? `Pidió acceso el ${formatDateTime(u.created_at)}`
      : u.last_login_at ? `Último acceso: ${formatDateTime(u.last_login_at)}` : 'Todavía no ha entrado';
    return h('div', { class: 'device' },
      h('div', { class: 'device__icon' }, icon('user', { size: 18 })),
      h('div', { class: 'device__info' },
        h('div', { class: 'device__name' }, u.full_name ?? u.email,
          h('span', { class: `badge ${u.is_active || u.status !== 'active' ? cls : 'badge--danger'}` }, u.status === 'active' && !u.is_active ? 'Desactivado' : label),
          u.role === 'owner' ? h('span', { class: 'badge' }, you ? 'Propietario (tú)' : 'Propietario') : null,
          u.role !== 'owner' && u.can_approve && u.status === 'active' ? h('span', { class: 'badge badge--info' }, 'Aprueba solicitudes') : null),
        h('div', { class: 'device__meta' }, `${u.email} · ${meta}`)),
      actions.length ? h('div', { class: 'row-actions' }, actions) : null);
  }

  async function act(u, action, message) {
    try { await api(`/users/${u.id}/${action}`, { method: 'POST' }); toast.success(message); load(); }
    catch (err) { toast.error(err.message); }
  }

  async function load() {
    list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const data = await api('/users', { signal });
      renderConfig(data.registration);
      list.replaceChildren(...(data.items.length ? data.items.map(row)
        : [h('div', { class: 'device' }, h('p', { class: 'note' }, 'No hay solicitudes pendientes.'))]));
    } catch (err) {
      if (err.name === 'AbortError') return;
      list.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }
  load();

  return [h('section', { class: 'card', 'aria-labelledby': 'users-title' },
    h('div', { class: 'card__header' }, h('div', {},
      h('h2', { id: 'users-title' }, owner ? 'Usuarios y registro' : 'Solicitudes de acceso'),
      h('p', {}, owner
        ? 'Las personas que apruebes trabajan con los mismos clientes que tú. Marca «Puede aprobar» en quien quieras que también decida las solicitudes nuevas; desactivar cuentas y estos ajustes son solo tuyos.'
        : 'El propietario te permitió aprobar o rechazar a las personas que piden acceso.'))),
    owner ? h('div', { class: 'card__body' }, form) : null,
    list)];
}
