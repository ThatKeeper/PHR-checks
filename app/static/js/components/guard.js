import { h } from '../core/dom.js';
import { state } from '../core/state.js';
import { emptyState } from './empty.js';

/** Envuelve una página que necesita un cliente activo. */
export function withClient(render) {
  return (view, ctx) => {
    if (!state.clientId) {
      view.append(emptyState({
        icon: 'users',
        title: 'Selecciona un cliente',
        text: 'Elige un cliente en el selector de arriba, o crea uno nuevo en la sección Clientes, para ver y registrar sus datos.',
        action: h('a', { class: 'btn btn--primary', href: '#/clientes' }, 'Ir a Clientes'),
      }));
      return undefined;
    }
    return render(view, ctx);
  };
}
