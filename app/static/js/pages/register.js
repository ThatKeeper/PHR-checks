// Solicitud de acceso: crea una cuenta PENDIENTE; el responsable de la oficina la aprueba desde el correo o la app.
import { api } from '../core/api.js';
import { icon } from '../core/icons.js';
import { decorateLogin } from '../components/ambience.js';
import { autosave, dropDraft, readDraft, saveDraft } from '../core/drafts.js';

decorateLogin();
const form = document.getElementById('reg-form');
if (form) {
  const $ = (id) => document.getElementById(id);
  const fields = { full_name: $('full_name'), email: $('email'), password: $('password'), password2: $('password2') };
  const errorBox = $('reg-error');
  const submit = $('reg-submit');

  const showError = (message, field = null) => {
    errorBox.replaceChildren(icon('circle-alert', { size: 18 }), Object.assign(document.createElement('span'), { textContent: message }));
    errorBox.hidden = false;
    if (field && fields[field]) { fields[field].setAttribute('aria-invalid', 'true'); fields[field].focus(); }
  };
  Object.values(fields).forEach((el) => el.addEventListener('input', () => el.removeAttribute('aria-invalid')));

  // Borrador del nombre y el correo (las contraseñas nunca se guardan)
  const DRAFT = 'anon|registro';
  const saver = autosave(() => saveDraft(DRAFT, { full_name: fields.full_name.value, email: fields.email.value }));
  const stored = readDraft(DRAFT);
  for (const k of ['full_name', 'email']) {
    if (stored && !fields[k].value) fields[k].value = stored[k] ?? '';
    fields[k].addEventListener('input', () => saver.touch());
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorBox.hidden = true;
    const v = Object.fromEntries(Object.entries(fields).map(([k, el]) => [k, k.startsWith('password') ? el.value : el.value.trim()]));
    if (v.full_name.length < 2) return showError('Escribe tu nombre y apellido.', 'full_name');
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email)) return showError('Escribe un correo válido.', 'email');
    if (v.password.length < 12) return showError('La contraseña debe tener al menos 12 caracteres.', 'password');
    if (v.password !== v.password2) return showError('Las dos contraseñas no coinciden.', 'password2');

    submit.disabled = true; submit.classList.add('is-loading');
    try {
      const res = await api('/auth/register', { method: 'POST', body: { full_name: v.full_name, email: v.email, password: v.password } });
      saver.stop(); dropDraft(DRAFT);
      $('reg-head').hidden = true; form.hidden = true;
      $('reg-done-text').textContent = res.message;
      $('reg-done').hidden = false;
    } catch (err) {
      submit.disabled = false; submit.classList.remove('is-loading');
      const d = Array.isArray(err.details) ? err.details[0] : null;
      showError(d?.message ?? err.message, d?.field);
    }
  });
}
