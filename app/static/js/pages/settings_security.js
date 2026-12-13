import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, ApiError } from '../core/api.js';
import { formatDateTime, formatBytes } from '../core/format.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';

const failure = (box, err) => box.replaceChildren(h('div', { class: 'card__body' },
  h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));

const status = (kind, text) => h('span', { class: `badge badge--${kind}` },
  icon(kind === 'success' ? 'circle-check' : 'triangle-alert', { size: 14 }), ` ${text}`);

const BACKUP_BADGE = {
  ok: ['success', 'Al día'], stale: ['warning', 'Desactualizada'], failed: ['danger', 'Falló'],
  never: ['warning', 'Sin copias'], not_configured: ['warning', 'Sin configurar'], unreadable: ['warning', 'Ilegible'],
};

const row = (label, ...content) => h('div', { class: 'sys-row' }, h('dt', {}, label), h('dd', {}, ...content));

/** Devuelve [tarjeta de contraseña, tarjeta de estado del sistema y copias]. */
export function securityCards(signal) {
  const passwordBox = h('section', { class: 'card', 'aria-labelledby': 'pwd-title' });
  const systemBox = h('section', { class: 'card', 'aria-labelledby': 'sys-title' });

  // ---------------------------------------------------------------- contraseña
  async function changePassword() {
    await openForm({
      title: 'Cambiar contraseña',
      description: 'Se cerrará la sesión en todos los demás dispositivos. Esta sesión continúa abierta.',
      submitLabel: 'Cambiar contraseña',
      fields: [
        { name: 'current_password', label: 'Contraseña actual', type: 'password', required: true, autocomplete: 'current-password' },
        { name: 'new_password', label: 'Nueva contraseña', type: 'password', required: true, autocomplete: 'new-password', help: 'Mínimo 12 caracteres.' },
        { name: 'confirm_password', label: 'Repite la nueva contraseña', type: 'password', required: true, autocomplete: 'new-password' },
      ],
      onSubmit: async (v) => {
        if (v.new_password !== v.confirm_password) {
          throw new ApiError(422, 'validation_error', 'Las contraseñas no coinciden.', [{ field: 'confirm_password', message: 'No coincide con la nueva contraseña.' }]);
        }
        const result = await api('/auth/change-password', { method: 'POST', body: { current_password: v.current_password, new_password: v.new_password } });
        toast.success(result.revoked_other_sessions
          ? `Contraseña cambiada. Se cerraron ${result.revoked_other_sessions} sesión(es) en otros dispositivos.`
          : 'Contraseña cambiada.');
      },
    });
  }

  passwordBox.append(h('div', { class: 'card__header' },
    h('div', {}, h('h2', { id: 'pwd-title' }, 'Contraseña'), h('p', {}, 'Cámbiala si sospechas que alguien más la conoce.')),
    h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: changePassword }, 'Cambiar contraseña')));

  // ---------------------------------------------------------------- estado del sistema
  async function loadSystem() {
    systemBox.replaceChildren(h('div', { class: 'card__body' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const s = await api('/settings/system', { signal });
      const mig = s.database.migrations;
      const [backupKind, backupLabel] = BACKUP_BADGE[s.backup.state] ?? ['warning', s.backup.state];
      const gb = (n) => (n === null ? '—' : `${(n / 1073741824).toFixed(1)} GB`);
      systemBox.replaceChildren(
        h('div', { class: 'card__header' },
          h('div', {}, h('h2', { id: 'sys-title' }, 'Estado del sistema y copias de seguridad'), h('p', {}, `Comprobado: ${formatDateTime(s.checked_at)}`)),
          h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: loadSystem }, 'Actualizar')),
        h('dl', { class: 'sys-list' },
          row('Aplicación', `Versión ${s.app_version} (entorno: ${s.environment})`),
          row('Base de datos', s.database.ok ? status('success', 'Conectada') : status('danger', 'Sin conexión'),
            mig ? h('p', { class: 'note' }, mig.up_to_date === false ? `Migraciones pendientes (actual ${mig.current ?? '—'}, última ${mig.head}).` : `Migraciones al día${mig.current ? ` (${mig.current})` : ''}.`) : null),
          row('Almacenamiento de documentos', s.storage.ok ? status('success', 'Disponible') : status('danger', 'No se puede escribir'),
            h('p', { class: 'note' }, `Libre ${gb(s.storage.free_bytes)} de ${gb(s.storage.total_bytes)}${s.storage.used_percent === null ? '' : ` (${s.storage.used_percent} % usado)`}.`)),
          row('Última copia de seguridad', status(backupKind, backupLabel),
            h('p', { class: 'note' }, s.backup.message),
            s.backup.finished_at ? h('p', { class: 'note' }, `${formatDateTime(s.backup.finished_at)} · ${formatBytes(s.backup.size_bytes)} · ${s.backup.encrypted ? 'cifrada' : 'SIN cifrar'}`) : null),
          row('Conexión segura', s.https.secure_cookies ? status('success', 'Cookies solo por HTTPS') : status('warning', 'Cookies sin HTTPS (solo desarrollo)')),
        ));
    } catch (err) {
      if (err.name === 'AbortError') return;
      failure(systemBox, err);
    }
  }
  loadSystem();
  return [passwordBox, systemBox];
}
