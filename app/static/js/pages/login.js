import { api } from '../core/api.js';
import { icon } from '../core/icons.js';

const form = document.getElementById('login-form');
const email = document.getElementById('email');
const password = document.getElementById('password');
const submit = document.getElementById('login-submit');
const errorBox = document.getElementById('login-error');
const toggle = document.getElementById('toggle-password');

function renderToggle(visible) {
  toggle.replaceChildren(icon(visible ? 'eye-off' : 'eye', { size: 20 }));
  toggle.setAttribute('aria-label', visible ? 'Ocultar contraseña' : 'Mostrar contraseña');
  toggle.setAttribute('aria-pressed', String(visible));
}
renderToggle(false);
toggle.addEventListener('click', () => {
  const show = password.type === 'password';
  password.type = show ? 'text' : 'password';
  renderToggle(show);
});

function showError(message) {
  errorBox.replaceChildren(icon('circle-alert', { size: 18 }), Object.assign(document.createElement('span'), { textContent: message }));
  errorBox.hidden = false;
}
const clearError = () => { errorBox.hidden = true; errorBox.replaceChildren(); };

function setLoading(loading) {
  submit.disabled = loading;
  submit.classList.toggle('is-loading', loading);
  submit.setAttribute('aria-busy', String(loading));
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  clearError();
  const emailValue = email.value.trim();
  if (!emailValue || !password.value) {
    showError('Escribe tu correo y tu contraseña.');
    (emailValue ? password : email).focus();
    return;
  }
  setLoading(true);
  try {
    await api('/auth/login', { method: 'POST', body: { email: emailValue, password: password.value } });
    window.location.assign('/');
  } catch (err) {
    setLoading(false);
    if (err.status === 401) showError('Correo o contraseña incorrectos.');
    else if (err.status === 429 || err.status === 0) showError(err.message);
    else showError('No se pudo iniciar sesión. Inténtalo de nuevo en unos minutos.');
    password.focus();
    password.select();
  }
});
