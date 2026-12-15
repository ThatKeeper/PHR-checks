// Se carga ANTES de pintar la página (script clásico, sin módulos) para aplicar tema y densidad sin parpadeo.
// 'phr.theme': 'dark' | 'light' | 'system' (por defecto 'system'). 'phr.density': 'comfortable' | 'compact'.
(function () {
  var pref = 'system';
  var density = 'comfortable';
  try {
    pref = JSON.parse(localStorage.getItem('phr.theme')) || 'system';
    density = JSON.parse(localStorage.getItem('phr.density')) || 'comfortable';
  } catch (e) { /* sin almacenamiento */ }
  var dark = pref === 'dark' || (pref === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  var root = document.documentElement;
  root.dataset.theme = dark ? 'dark' : 'light';
  root.dataset.density = density;
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', dark ? '#0A0F18' : '#F3F5F8');
})();
// Lado de la foto en el inicio de sesión (ver js/core/loginSide.js): se aplica antes de pintar para que no salte.
try { if (localStorage.getItem('phr-login-side') === 'swapped') document.documentElement.dataset.loginSide = 'swapped'; } catch (e) { /* sin almacenamiento */ }
