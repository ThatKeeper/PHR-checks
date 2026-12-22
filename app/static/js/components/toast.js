import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

const ICONS = { success: 'circle-check', error: 'circle-alert', info: 'info', warning: 'triangle-alert' };

function show(message, type = 'info', { timeout = 5000, action = null } = {}) {
  const host = document.getElementById('toasts');
  if (!host) return;
  let gone = false;
  const dismiss = () => {
    if (gone) return;
    gone = true;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { toast.remove(); return; }
    toast.classList.add('is-leaving');
    toast.addEventListener('animationend', () => toast.remove(), { once: true });
    setTimeout(() => toast.remove(), 400); // por si la animación no llega a dispararse
  };
  const toast = h('div', { class: `toast toast--${type}`, role: type === 'error' || type === 'warning' ? 'alert' : 'status' },
    icon(ICONS[type], { size: 20 }),
    h('div', { class: 'toast__text' },
      h('p', {}, message),
      action ? h('button', { class: 'toast__action', type: 'button', onclick: () => { action.onClick(); dismiss(); } }, action.label) : null,
    ),
    h('button', { class: 'toast__close', type: 'button', 'aria-label': 'Cerrar notificación', onclick: dismiss }, icon('x', { size: 16 })),
  );
  if (timeout && matchMedia('(prefers-reduced-motion: reduce)').matches) setTimeout(dismiss, timeout);
  else if (timeout) {
    // Barra de tiempo restante; al pasar el ratón por encima se pausa (y el cierre automático también).
    const bar = h('span', { class: 'toast__bar', 'aria-hidden': 'true' });
    bar.style.animationDuration = `${timeout}ms`;
    bar.addEventListener('animationend', (e) => { e.stopPropagation(); dismiss(); });
    toast.append(bar);
  }
  host.append(toast);
}

export const toast = {
  success: (m, opts) => show(m, 'success', opts),
  error: (m) => show(m, 'error', { timeout: 8000 }),
  info: (m, opts) => show(m, 'info', opts),
  warning: (m) => show(m, 'warning', { timeout: 10000 }),
};
