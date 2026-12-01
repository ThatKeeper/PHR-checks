import { h } from '../core/dom.js';
import { icon } from '../core/icons.js';

export function emptyState({ icon: iconName = 'info', title, text, action = null }) {
  return h('div', { class: 'empty' },
    h('div', { class: 'empty__icon' }, icon(iconName, { size: 24 })),
    h('p', { class: 'empty__title' }, title),
    text ? h('p', { class: 'empty__text' }, text) : null,
    action,
  );
}
