// Revisión de una solicitud desde el enlace del correo. Abrir la página no decide nada: solo los botones lo hacen.
import { api } from '../core/api.js';
import { icon } from '../core/icons.js';

const $ = (id) => document.getElementById(id);
const token = new URLSearchParams(location.search).get('t') ?? '';
// El token sale de la barra de direcciones (no queda en el historial ni se reenvía como Referer)
history.replaceState(null, '', '/aprobar');

const lead = $('apr-lead');
const errorBox = $('apr-error');
const actions = $('apr-actions');

function showError(message) {
  errorBox.replaceChildren(icon('circle-alert', { size: 18 }), Object.assign(document.createElement('span'), { textContent: message }));
  errorBox.hidden = false;
}

async function load() {
  if (!token) { lead.textContent = 'Este enlace está incompleto.'; return; }
  try {
    const r = await api('/auth/registrations/lookup', { method: 'POST', body: { token } });
    lead.textContent = 'Revisa quién pide acceso y decide.';
    $('apr-name').textContent = r.full_name ?? '—';
    $('apr-email').textContent = r.email;
    $('apr-date').textContent = new Intl.DateTimeFormat('es-DO', { dateStyle: 'long', timeStyle: 'short' }).format(new Date(r.requested_at));
    $('apr-request').hidden = false; $('apr-note').hidden = false; actions.hidden = false;
  } catch (err) {
    lead.textContent = 'No se puede revisar esta solicitud.';
    showError(err.message);
  }
}

async function decide(approve, button) {
  errorBox.hidden = true;
  actions.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  button.classList.add('is-loading');
  try {
    const r = await api('/auth/registrations/decide', { method: 'POST', body: { token, approve } });
    actions.hidden = true; $('apr-note').hidden = true;
    $('apr-title').textContent = approve ? 'Acceso aprobado' : 'Solicitud rechazada';
    lead.textContent = approve
      ? `${r.full_name ?? r.email} ya puede entrar. Le enviamos un aviso a ${r.email}.`
      : `${r.full_name ?? r.email} no tendrá acceso. Puedes cambiarlo después en Configuración → Usuarios.`;
  } catch (err) {
    actions.querySelectorAll('button').forEach((b) => { b.disabled = false; });
    button.classList.remove('is-loading');
    showError(err.message);
  }
}

$('apr-approve').addEventListener('click', (e) => decide(true, e.currentTarget));
$('apr-reject').addEventListener('click', (e) => decide(false, e.currentTarget));
load();
