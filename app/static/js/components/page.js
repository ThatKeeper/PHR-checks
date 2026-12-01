import { h } from '../core/dom.js';

export function pageHeader(title, subtitle) {
  return h('header', { class: 'page-header' },
    h('h1', { tabindex: '-1' }, title),
    subtitle ? h('p', {}, subtitle) : null,
  );
}
