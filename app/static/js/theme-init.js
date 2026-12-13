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
  if (meta) meta.setAttribute('content', dark ? '#0F1513' : '#EEF2EC');
})();
