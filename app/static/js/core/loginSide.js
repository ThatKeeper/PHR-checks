// Lado de la foto en las pantallas de inicio de sesión y registro. Es solo una preferencia visual (no un dato
// sensible): se recuerda en este navegador para mostrarlo siempre igual, por ejemplo al enseñárselo a un cliente.
const KEY = 'phr-login-side';
const root = document.documentElement;

function apply(swapped) {
  if (swapped) root.dataset.loginSide = 'swapped'; else delete root.dataset.loginSide;
  const button = document.getElementById('login-swap');
  if (button) button.setAttribute('aria-pressed', String(swapped));
}

let stored = false;
try { stored = localStorage.getItem(KEY) === 'swapped'; } catch { /* almacenamiento bloqueado */ }
apply(stored);

document.getElementById('login-swap')?.addEventListener('click', () => {
  const next = root.dataset.loginSide !== 'swapped';
  try { localStorage.setItem(KEY, next ? 'swapped' : 'default'); } catch { /* sin almacenamiento: solo esta vez */ }
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (document.startViewTransition && !reduce) document.startViewTransition(() => apply(next));
  else apply(next);
});
