import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api } from '../core/api.js';
import { formatDateTime } from '../core/format.js';
import { pageHeader } from '../components/page.js';
import { confirmDialog } from '../components/dialog.js';
import { can } from '../core/state.js';
import { toast } from '../components/toast.js';
import { openForm } from '../components/form.js';
import { documentSettingsCards } from './settings_documents.js';
import { securityCards } from './settings_security.js';
import { profileCard } from './settings_profile.js';
import { rolesCards } from './settings_roles.js';
import { usersCards } from './settings_users.js';
import { driveCards } from './settings_drive.js';

// Configuración (Fase 1): sesiones y dispositivos con acceso a la cuenta.
export function renderSettings(view, { signal }) {
  const list = h('div', { class: 'device-list', 'aria-live': 'polite' });
  const closeAllBtn = h('button', { class: 'btn btn--danger btn--sm', type: 'button', onclick: closeAll }, 'Cerrar todas las sesiones');

  const taxBox = h('section', { class: 'card', 'aria-labelledby': 'tax-title' });
  view.append(
    pageHeader('Configuración', 'Tu perfil, usuarios y roles, Google Drive, parámetros fiscales, documentos, seguridad de la cuenta y estado del sistema.'),
    profileCard(),
    ...usersCards(signal),
    ...rolesCards(signal),
    ...driveCards(signal),
    taxBox,
    ...documentSettingsCards(signal),
    ...securityCards(signal),
    h('section', { class: 'card', 'aria-labelledby': 'sessions-title' },
      h('div', { class: 'card__header' },
        h('div', {},
          h('h2', { id: 'sessions-title' }, 'Sesiones y dispositivos'),
          h('p', {}, 'Las sesiones inactivas se cierran automáticamente.'),
        ),
        closeAllBtn,
      ),
      list,
    ),
  );

  function skeleton() {
    list.replaceChildren(
      ...[0, 1].map(() => h('div', { class: 'device' }, h('div', { class: 'skeleton skeleton--row' }))),
    );
    list.setAttribute('aria-busy', 'true');
  }

  async function load() {
    skeleton();
    try {
      const sessions = await api('/auth/sessions', { signal });
      list.removeAttribute('aria-busy');
      list.replaceChildren(...sessions.map(renderDevice));
    } catch (err) {
      if (err.name === 'AbortError') return;
      list.removeAttribute('aria-busy');
      list.replaceChildren(
        h('div', { class: 'device' },
          h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message)),
          h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: load }, 'Reintentar'),
        ),
      );
    }
  }

  function renderDevice(s) {
    const meta = `Última actividad: ${formatDateTime(s.last_seen_at)}${s.ip_address ? ` · IP ${s.ip_address}` : ''}`;
    return h('div', { class: 'device' },
      h('div', { class: 'device__icon' }, icon('monitor')),
      h('div', { class: 'device__info' },
        h('p', { class: 'device__name' }, s.device_label ?? 'Dispositivo desconocido',
          s.is_current ? h('span', { class: 'badge badge--success' }, 'Este dispositivo') : null),
        h('p', { class: 'device__meta' }, meta),
      ),
      s.is_current ? null : h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: (e) => revoke(s, e.currentTarget) }, 'Cerrar sesión'),
    );
  }

  async function revoke(session, button) {
    const ok = await confirmDialog({
      title: 'Cerrar sesión en este dispositivo',
      message: `Se cerrará la sesión en «${session.device_label ?? 'Dispositivo desconocido'}». Para volver a entrar tendrá que iniciar sesión de nuevo.`,
      confirmLabel: 'Cerrar sesión',
      danger: true,
    });
    if (!ok) return;
    button.disabled = true;
    try {
      await api(`/auth/sessions/${session.id}`, { method: 'DELETE' });
      toast.success('Sesión cerrada.');
    } catch (err) {
      if (err.status === 404) toast.info('Esa sesión ya estaba cerrada.');
      else toast.error(err.message);
    }
    load();
  }

  async function closeAll() {
    const ok = await confirmDialog({
      title: 'Cerrar todas las sesiones',
      message: 'Se cerrará la sesión en todos los dispositivos, incluido este. Tendrás que iniciar sesión de nuevo.',
      confirmLabel: 'Cerrar todas',
      danger: true,
    });
    if (!ok) return;
    closeAllBtn.disabled = true;
    try {
      await api('/auth/logout-all', { method: 'POST' });
      window.location.assign('/login');
    } catch (err) {
      closeAllBtn.disabled = false;
      toast.error(err.message);
    }
  }

  async function loadTax() {
    taxBox.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const t = await api('/settings/tax', { signal });
      taxBox.replaceChildren(
        h('div', { class: 'card__header' },
          h('div', {}, h('h2', { id: 'tax-title' }, 'Parámetros fiscales'), h('p', {}, 'Valores usados por ventas, compras, gastos e impuestos.')),
          can('office') ? h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => editTax(t) }, 'Editar') : null),
        h('dl', { class: 'totals card__body' },
          h('div', { class: 'totals__item' }, h('dt', {}, 'Tasa de ITBIS predeterminada'), h('dd', {}, `${Number(t.itbis_default_rate)} %`)),
          h('div', { class: 'totals__item' }, h('dt', {}, 'Tasa de ISR estimado'), h('dd', {}, t.isr_rate === null ? 'No configurada' : `${Number(t.isr_rate)} %`))));
    } catch (err) {
      if (err.name === 'AbortError') return;
      taxBox.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }

  async function editTax(t) {
    const saved = await openForm({
      title: 'Parámetros fiscales',
      fields: [
        { name: 'itbis_default_rate', label: 'Tasa de ITBIS predeterminada (%)', type: 'number', required: true, help: 'Se usa al registrar operaciones sin indicar otra tasa. Puede cambiarse en cada registro.' },
        { name: 'isr_rate', label: 'Tasa de ISR estimado (%)', type: 'number', nullable: true, help: 'Depende del régimen del cliente. Vacía = sin estimación de ISR.' },
      ],
      values: { itbis_default_rate: String(Number(t.itbis_default_rate)), isr_rate: t.isr_rate === null ? '' : String(Number(t.isr_rate)) },
      onSubmit: async (v) => { await api('/settings/tax', { method: 'PUT', body: { itbis_default_rate: v.itbis_default_rate, isr_rate: v.isr_rate || null } }); toast.success('Parámetros guardados.'); },
    });
    if (saved) loadTax();
  }

  loadTax();
  load();
}
