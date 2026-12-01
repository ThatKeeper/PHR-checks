import { pageHeader } from '../components/page.js';
import { emptyState } from '../components/empty.js';

// Sección aún no construida: se dice con claridad, sin simular datos.
export function placeholderPage(route) {
  return (view) => {
    view.append(
      pageHeader(route.title, route.description),
      emptyState({
        icon: route.icon ?? 'layout-dashboard',
        title: 'Esta sección todavía no está disponible',
        text: `Se construye en la Fase ${route.phase} del plan. Hasta entonces no hay datos que mostrar aquí.`,
      }),
    );
  };
}
