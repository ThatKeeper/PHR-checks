// Configuración → Google Drive (solo el propietario): a qué cuenta y carpeta van los documentos y las copias de
// seguridad, espacio disponible, traslado de los documentos existentes y copias (crear, descargar, restaurar).
import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';
import { api, ApiError } from '../core/api.js';
import { state } from '../core/state.js';
import { formatBytes, formatDateTime } from '../core/format.js';
import { downloadFile } from '../core/download.js';
import { confirmDialog } from '../components/dialog.js';
import { openForm } from '../components/form.js';
import { toast } from '../components/toast.js';

const size = (n) => (n >= 1073741824 ? `${(n / 1073741824).toFixed(n >= 10737418240 ? 0 : 1)} GB` : formatBytes(n));
const row = (label, ...content) => h('div', { class: 'sys-row' }, h('dt', {}, label), h('dd', {}, ...content));
const badge = (kind, text, ico) => h('span', { class: `badge badge--${kind}` }, icon(ico ?? (kind === 'success' ? 'circle-check' : 'triangle-alert'), { size: 14 }), ` ${text}`);

// Resultado de la vuelta desde Google (?drive=connected|cancelled|error&msg=…): se avisa una vez y se limpia la dirección.
function consumeOAuthResult() {
  const params = new URLSearchParams(location.search);
  const result = params.get('drive');
  if (!result) return;
  if (result === 'connected') toast.success('Google Drive conectado. Los documentos nuevos se guardarán allí.');
  else if (result === 'cancelled') toast.warning('Se canceló la conexión con Google Drive.');
  else toast.error(params.get('msg') || 'No se pudo conectar con Google Drive.');
  history.replaceState(null, '', `${location.pathname}${location.hash}`);
}

// La CSP no permite atributos style en línea: el ancho se asigna por JavaScript.
function meterFill(pct) {
  const fill = h('span', { class: pct > 90 ? 'is-full' : '' });
  fill.style.width = `${pct ?? 0}%`;
  return fill;
}

export function driveCards(signal) {
  if (state.user?.role !== 'owner') return [];
  const box = h('section', { class: 'card drive-card', 'aria-labelledby': 'drive-title' });
  const backupsBox = h('div', { class: 'device-list', 'aria-live': 'polite' });

  const header = (extra) => h('div', { class: 'card__header' },
    h('div', {}, h('h2', { id: 'drive-title' }, h('span', { class: 'drive-card__mark', 'aria-hidden': 'true' }, icon('cloud', { size: 18 })), 'Google Drive'),
      h('p', {}, 'Los documentos de los clientes y las copias de seguridad se guardan en tu Google Drive, no en la base de datos.')),
    extra ?? null);

  async function connect(btn) {
    btn?.classList.add('is-loading');
    try {
      const { url } = await api('/drive/connect', { method: 'POST' });
      window.location.assign(url);   // Google pide elegir la cuenta y dar permiso; después vuelve aquí
    } catch (err) {
      btn?.classList.remove('is-loading');
      toast.error(err.message);
    }
  }

  async function disconnect(s) {
    const ok = await confirmDialog({
      title: 'Desconectar Google Drive',
      message: `La carpeta «${s.folder_name}» y sus archivos se quedan en ${s.email}. Mientras esté desconectado, los documentos guardados allí no se podrán abrir desde la aplicación; si vuelves a conectar la MISMA cuenta, todo vuelve a funcionar. Los documentos nuevos se guardarán en el servidor.`,
      confirmLabel: 'Desconectar', danger: true,
    });
    if (!ok) return;
    try { await api('/drive/disconnect', { method: 'POST' }); toast.success('Google Drive desconectado.'); load(); } catch (err) { toast.error(err.message); }
  }

  async function rename(s) {
    await openForm({
      title: 'Nombre de la carpeta en Drive', submitLabel: 'Renombrar',
      description: 'Se renombra la carpeta en tu Google Drive; su contenido no cambia.',
      fields: [{ name: 'folder_name', label: 'Nombre', required: true }], values: { folder_name: s.folder_name },
      onSubmit: async (v) => { await api('/drive/folder', { method: 'PUT', body: { folder_name: v.folder_name } }); toast.success('Carpeta renombrada.'); load(); },
    });
  }

  // Traslado por tandas (cada petición mueve lo que cabe en ~40 s) con progreso visible
  async function migrate(btn, total, progress) {
    btn.disabled = true;
    btn.classList.add('is-loading');
    let moved = 0;
    try {
      for (;;) {
        const r = await api('/drive/migrate', { method: 'POST' });
        moved += r.moved;
        progress.textContent = `Movidos ${moved} de ${total}…`;
        if (!r.remaining || !r.moved) {
          if (r.missing) toast.warning(`${r.missing} documento(s) no se encontraron en el almacenamiento original y no se pudieron mover.`);
          break;
        }
      }
      toast.success(`${moved} documento(s) movidos a Google Drive.`);
    } catch (err) {
      toast.error(err.message);
    } finally { load(); }
  }

  async function backupNow(btn) {
    btn.classList.add('is-loading');
    try {
      const r = await api('/drive/backups', { method: 'POST' });
      toast.success(`Copia guardada en Drive (${formatBytes(r.size_bytes)}${r.encrypted ? ', cifrada' : ''}).`);
      load();
    } catch (err) {
      toast.error(err.message);
      btn.classList.remove('is-loading');
    }
  }

  async function restore(b) {
    await openForm({
      title: 'Restaurar copia de seguridad',
      description: `Se reemplazarán TODOS los datos actuales (clientes, registros, documentos, usuarios y ajustes) por los de la copia del ${formatDateTime(b.created_at)}. Lo que se haya hecho después se perderá. Todas las sesiones se cerrarán. Te recomendamos hacer antes una copia del estado actual.`,
      submitLabel: 'Restaurar',
      fields: [{ name: 'confirm', label: 'Escribe RESTAURAR para confirmar', required: true, autocomplete: 'off' }],
      onSubmit: async (v) => {
        if (v.confirm.trim().toUpperCase() !== 'RESTAURAR') {
          throw new ApiError(422, 'validation_error', 'Escribe RESTAURAR para confirmar.', [{ field: 'confirm', message: 'Escribe RESTAURAR.' }]);
        }
        await api(`/drive/backups/${encodeURIComponent(b.id)}/restore`, { method: 'POST', body: { confirm: v.confirm } });
        toast.success('Copia restaurada. Vuelve a iniciar sesión.');
        setTimeout(() => window.location.assign('/login'), 1500);
      },
    });
  }

  async function loadBackups() {
    backupsBox.replaceChildren(h('div', { class: 'device' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const { items } = await api('/drive/backups', { signal });
      if (!items.length) {
        backupsBox.replaceChildren(h('p', { class: 'note drive-card__empty' }, 'Todavía no hay copias en Drive.'));
        return;
      }
      backupsBox.replaceChildren(...items.map((b) => h('div', { class: 'device' },
        h('div', { class: 'device__icon' }, icon(b.encrypted ? 'lock' : 'file-text', { size: 18 })),
        h('div', { class: 'device__info' },
          h('div', { class: 'device__name' }, formatDateTime(b.created_at), b.encrypted ? h('span', { class: 'badge badge--success' }, 'Cifrada') : h('span', { class: 'badge badge--warning' }, 'Sin cifrar')),
          h('div', { class: 'device__meta' }, `${b.name} · ${formatBytes(b.size_bytes)}`)),
        h('div', { class: 'drive-card__actions' },
          h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: async (e) => {
            e.currentTarget.classList.add('is-loading');
            const btn = e.currentTarget;
            try { await downloadFile(`/drive/backups/${encodeURIComponent(b.id)}/download`, b.name); } catch (err) { toast.error(err.message); } finally { btn.classList.remove('is-loading'); }
          } }, icon('download', { size: 16 }), 'Descargar'),
          h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => restore(b) }, 'Restaurar')))));
    } catch (err) {
      if (err.name === 'AbortError') return;
      backupsBox.replaceChildren(h('p', { class: 'note drive-card__empty' }, err.message));
    }
  }

  function renderNotConfigured(s) {
    box.replaceChildren(header(), h('div', { class: 'card__body stack' },
      h('div', { class: 'alert alert--warning' }, icon('triangle-alert', { size: 18 }),
        h('span', {}, 'Falta configurar el acceso a Google en el servidor: las variables GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET (se crean gratis en Google Cloud). Los pasos están en docs/google-drive.md.')),
      h('div', { class: 'field' },
        h('span', { class: 'field__label' }, 'Dirección de retorno que debes registrar en Google Cloud'),
        h('code', { class: 'drive-card__code' }, s.redirect_uri))));
  }

  function renderDisconnected(s) {
    const btn = h('button', { class: 'btn btn--primary', type: 'button', onclick: () => connect(btn) }, icon('cloud', { size: 18 }), 'Conectar con Google Drive');
    box.replaceChildren(header(), h('div', { class: 'card__body stack' },
      s.token_unreadable ? h('div', { class: 'alert alert--warning' }, icon('triangle-alert', { size: 18 }), h('span', {}, 'El acceso guardado ya no se puede leer (cambió la clave secreta del servidor). Vuelve a conectar la cuenta.')) : null,
      h('p', { class: 'note' }, 'Elige la cuenta de Google donde se guardarán los archivos. La aplicación crea su propia carpeta «', s.folder_name, '» y solo puede ver lo que hay dentro de ella, nunca el resto de tu Drive.'),
      s.previous_email ? h('p', { class: 'note' }, `Antes estaba conectada ${s.previous_email}. Si conectas la misma cuenta, se recuperan la carpeta y los documentos guardados allí.`) : null,
      s.pending_documents ? h('p', { class: 'note' }, `Hay ${s.pending_documents} documento(s) guardados en el servidor. Después de conectar podrás moverlos a Drive.`) : null,
      h('div', {}, btn)));
  }

  function renderConnected(s) {
    const q = s.quota;
    const pct = q?.limit ? Math.min(100, (100 * q.usage) / q.limit) : null;
    const backupBtn = h('button', { class: 'btn btn--primary btn--sm', type: 'button', onclick: () => backupNow(backupBtn) }, icon('upload', { size: 16 }), 'Hacer copia ahora');
    const changeBtn = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => connect(changeBtn) }, 'Cambiar de cuenta');
    const progress = h('span', { class: 'note', 'aria-live': 'polite' });
    const migrateBtn = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => migrate(migrateBtn, s.pending_documents, progress) }, 'Mover a Drive');
    const last = s.last_backup;

    box.replaceChildren(...[
      header(h('a', { class: 'btn btn--secondary btn--sm', href: s.folder_url, target: '_blank', rel: 'noopener' }, icon('external-link', { size: 16 }), 'Abrir la carpeta')),
      s.error ? h('div', { class: 'card__body' }, h('div', { class: 'alert alert--warning' }, icon('triangle-alert', { size: 18 }), h('span', {}, s.error))) : null,
      h('dl', { class: 'sys-list' },
        row('Cuenta', badge('success', 'Conectada'), h('p', { class: 'note' }, s.email),
          h('div', { class: 'drive-card__actions' }, changeBtn,
            h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => disconnect(s) }, 'Desconectar'))),
        row('Carpeta', h('strong', {}, s.folder_name),
          h('p', { class: 'note' }, 'Dentro: «Clientes/<cliente>/<año>/<categoría>» y «Copias de seguridad».'),
          h('div', { class: 'drive-card__actions' }, h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => rename(s) }, 'Renombrar'))),
        row('Espacio en Drive', q
          ? h('div', { class: 'drive-meter' },
            h('div', { class: 'drive-meter__bar', role: 'meter', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': pct === null ? '0' : pct.toFixed(0), 'aria-label': 'Espacio usado en Google Drive' },
              meterFill(pct)),
            h('p', { class: 'note' }, q.limit ? `${size(q.usage)} usados de ${size(q.limit)} (${pct.toFixed(1)} %)` : `${size(q.usage)} usados (sin límite)`))
          : h('p', { class: 'note' }, 'No disponible ahora.')),
        row('Documentos en el servidor', s.pending_documents
          ? h('div', {}, h('p', { class: 'note' }, `${s.pending_documents} documento(s) siguen en el almacenamiento del servidor. Muévelos a Drive para liberar espacio en la base de datos.`),
            h('div', { class: 'drive-card__actions' }, migrateBtn, progress))
          : badge('success', 'Todos están en Drive')),
        row('Copias de seguridad',
          last ? (last.ok ? badge('success', `Última: ${formatDateTime(last.at)}`) : badge('danger', `Falló: ${formatDateTime(last.at)}`)) : badge('warning', 'Sin copias todavía'),
          last && !last.ok ? h('p', { class: 'note' }, last.error) : null,
          h('p', { class: 'note' }, [
            s.cron_configured ? 'Se hace una copia automática cada día.' : 'Copia automática diaria desactivada (falta CRON_SECRET en Vercel).',
            s.backup_encrypted ? ' Las copias van cifradas con BACKUP_PASSPHRASE.' : ' Las copias NO van cifradas: añade BACKUP_PASSPHRASE para cifrarlas.',
            ` Se conservan las ${s.backup_keep} más recientes.`,
          ].join('')),
          h('div', { class: 'drive-card__actions' }, backupBtn)),
      ),
      h('div', { class: 'drive-card__backups' }, h('h3', {}, 'Copias guardadas en Drive'), backupsBox),
    ].filter(Boolean));   // replaceChildren escribiría «null» como texto
    loadBackups();
  }

  async function load() {
    box.replaceChildren(header(), h('div', { class: 'card__body' }, h('div', { class: 'skeleton skeleton--row' })));
    try {
      const s = await api('/drive/status', { signal });
      if (!s.configured) renderNotConfigured(s);
      else if (!s.connected) renderDisconnected(s);
      else renderConnected(s);
    } catch (err) {
      if (err.name === 'AbortError') return;
      box.replaceChildren(header(), h('div', { class: 'card__body' },
        h('div', { class: 'alert alert--danger', role: 'alert' }, icon('circle-alert', { size: 18 }), h('span', {}, err.message))));
    }
  }

  consumeOAuthResult();
  load();
  return [box];
}
