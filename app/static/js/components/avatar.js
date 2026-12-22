import { h } from '../core/dom.js';

/** Foto de la persona o, si no tiene, su inicial. Decorativa: el nombre va siempre al lado en texto. */
export function avatar(user, extra = '') {
  const initial = (user.full_name || user.email || '?').trim().charAt(0).toUpperCase();
  const box = h('span', { class: `avatar ${extra}`.trim(), 'aria-hidden': 'true' }, initial);
  if (user.avatar_version) {
    const img = h('img', { class: 'avatar__img', src: `/api/v1/users/${user.id}/avatar?v=${user.avatar_version}`, alt: '', decoding: 'async' });
    img.addEventListener('error', () => img.remove());
    box.append(img);
  }
  return box;
}
