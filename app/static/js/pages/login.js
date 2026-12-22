import { api } from '../core/api.js';
import { icon } from '../core/icons.js';
import { decorateLogin } from '../components/ambience.js';

const form = document.getElementById('login-form');
const card = document.querySelector('.login__card');
const email = document.getElementById('email');
const password = document.getElementById('password');
const submit = document.getElementById('login-submit');
const errorBox = document.getElementById('login-error');
const toggle = document.getElementById('toggle-password');
const caps = document.getElementById('caps-warning');
const greeting = document.getElementById('login-greeting');
const secure = document.getElementById('login-secure');
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// Saludo según la hora del día
const hour = new Date().getHours();
greeting.textContent = hour < 12 ? 'Buenos días' : hour < 19 ? 'Buenas tardes' : 'Buenas noches';

decorateLogin();

// Indicador de conexión cifrada
if (window.location.protocol === 'https:') {
  secure.replaceChildren(icon('lock', { size: 14 }), document.createTextNode('Conexión cifrada'));
  secure.hidden = false;
}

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
  password.focus();
});

// Aviso de Bloq Mayús (evita el error más común al escribir la contraseña)
const checkCaps = (e) => { if (e.getModifierState) caps.hidden = !e.getModifierState('CapsLock'); };
password.addEventListener('keydown', checkCaps);
password.addEventListener('keyup', checkCaps);
password.addEventListener('blur', () => { caps.hidden = true; });

function showError(message) {
  errorBox.replaceChildren(icon('circle-alert', { size: 18 }), Object.assign(document.createElement('span'), { textContent: message }));
  errorBox.hidden = false;
  card.classList.remove('is-shaking');
  void card.offsetWidth; // reinicia la animación
  card.classList.add('is-shaking');
}
const clearError = () => { errorBox.hidden = true; errorBox.replaceChildren(); };
[email, password].forEach((el) => el.addEventListener('input', () => { el.removeAttribute('aria-invalid'); }));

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
    if (!emailValue) email.setAttribute('aria-invalid', 'true');
    if (!password.value) password.setAttribute('aria-invalid', 'true');
    showError('Escribe tu correo y tu contraseña.');
    (emailValue ? password : email).focus();
    return;
  }
  setLoading(true);
  try {
    await api('/auth/login', { method: 'POST', body: { email: emailValue, password: password.value } });
    submit.classList.remove('is-loading');
    submit.replaceChildren(icon('circle-check', { size: 20 }), Object.assign(document.createElement('span'), { textContent: 'Entrando…' }));
    if (reduceMotion) { window.location.assign('/'); return; }
    card.classList.add('is-success');
    setTimeout(() => window.location.assign('/'), 380);
  } catch (err) {
    setLoading(false);
    if (err.status === 401) showError('Correo o contraseña incorrectos.');
    else if (err.status === 429 || err.status === 0 || err.status === 403) showError(err.message); // 403: cuenta pendiente o rechazada
    else showError('No se pudo iniciar sesión. Inténtalo de nuevo en unos minutos.');
    password.setAttribute('aria-invalid', 'true');
    password.focus();
    password.select();
  }
});
