import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

const ICONS = { success: 'circle-check', error: 'circle-alert', info: 'info', warning: 'triangle-alert' };

function show(message, type = 'info', { timeout = 5000, action = null } = {}) {
  const host = document.getElementById('toasts');
  if (!host) return;
  const dismiss = () => toast.remove();
  const toast = h('div', { class: `toast toast--${type}`, role: type === 'error' || type === 'warning' ? 'alert' : 'status' },
    icon(ICONS[type], { size: 20 }),
    h('div', { class: 'toast__text' },
      h('p', {}, message),
      action ? h('button', { class: 'toast__action', type: 'button', onclick: () => { action.onClick(); dismiss(); } }, action.label) : null,
    ),
    h('button', { class: 'toast__close', type: 'button', 'aria-label': 'Cerrar notificación', onclick: dismiss }, icon('x', { size: 16 })),
  );
  host.append(toast);
  if (timeout) setTimeout(dismiss, timeout);
}

export const toast = {
  success: (m, opts) => show(m, 'success', opts),
  error: (m) => show(m, 'error', { timeout: 8000 }),
  info: (m) => show(m, 'info'),
  warning: (m) => show(m, 'warning', { timeout: 10000 }),
};
