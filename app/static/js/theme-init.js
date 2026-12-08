// Se carga ANTES de pintar la página (script clásico, sin módulos) para aplicar el tema guardado sin parpadeo.
// Preferencia en localStorage 'phr.theme': 'dark' | 'light' | 'system' (por defecto 'system').
(function () {
  var pref = 'system';
  try { pref = JSON.parse(localStorage.getItem('phr.theme')) || 'system'; } catch (e) { /* sin almacenamiento */ }
  var light = pref === 'light' || (pref === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches);
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', light ? '#F3F6FB' : '#070C17');
})();
