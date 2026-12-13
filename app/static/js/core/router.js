import { h } from './dom.js';
import { emptyState } from '../components/empty.js';
import { DEFAULT_PATH } from './nav.js';

// Router por hash (#/ruta). Cada `render(view, ctx)` es síncrono: pinta de inmediato
// (por ejemplo, un esqueleto) y lanza sus cargas con `ctx.signal`. Puede devolver una función de limpieza.
export function createRouter({ outlet, routes, onNavigate }) {
  const table = new Map(routes.map((r) => [r.path, r]));
  let controller = null;
  let cleanup = null;

  const currentPath = () => location.hash.replace(/^#/, '') || DEFAULT_PATH;

  // Transición entre secciones: con View Transitions la vista anterior se desvanece mientras entra la nueva.
  // Sin soporte (o con movimiento reducido) se usa solo la animación de entrada de `.view`.
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let first = true;
  let viaTransition = false;
  function navigate() {
    if (first || reduced.matches || typeof document.startViewTransition !== 'function') { first = false; render(); return; }
    const root = document.documentElement;
    root.classList.add('vt-active');
    try {
      const t = document.startViewTransition(() => { viaTransition = true; try { render(); } finally { viaTransition = false; } });
      t.finished.finally(() => root.classList.remove('vt-active'));
    } catch {
      root.classList.remove('vt-active');
      render();
    }
  }

  function render() {
    if (typeof cleanup === 'function') cleanup();
    cleanup = null;
    controller?.abort();
    controller = new AbortController();

    const path = currentPath();
    const route = table.get(path) ?? {
      path,
      title: 'Página no encontrada',
      group: null,
      render: (view) => view.append(
        emptyState({
          icon: 'circle-alert',
          title: 'No encontramos esa página',
          text: 'La dirección no existe o fue movida. Usa el menú para volver a una sección.',
        }),
      ),
    };

    const view = h('div', { class: viaTransition ? 'view view--vt' : 'view' });
    outlet.replaceChildren(view);
    onNavigate({ path, route });
    try {
      cleanup = route.render(view, { signal: controller.signal });
    } catch (err) {
      view.replaceChildren(
        emptyState({ icon: 'triangle-alert', title: 'No se pudo mostrar esta sección', text: 'Recarga la página e inténtalo de nuevo.' }),
      );
      console.error(err);
    }
    outlet.querySelector('h1')?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  return {
    refresh: render,
    start() {
      window.addEventListener('hashchange', navigate);
      if (!location.hash) history.replaceState(null, '', `#${DEFAULT_PATH}`);
      navigate();
    },
  };
}
