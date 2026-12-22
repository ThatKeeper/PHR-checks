// Configuración → Tu perfil: foto y nombre visible. Disponible para cualquier rol.
import { h } from '../core/dom.js';
import { api, upload } from '../core/api.js';
import { state, emit } from '../core/state.js';
import { squarePhoto } from '../core/imaging.js';
import { avatar } from '../components/avatar.js';
import { toast } from '../components/toast.js';

export function profileCard() {
  const photo = h('div', {});
  const file = h('input', { type: 'file', class: 'sr-only', accept: 'image/*', tabindex: '-1', 'aria-hidden': 'true' });
  const change = h('button', { class: 'btn btn--secondary btn--sm', type: 'button', id: 'avatar-change', onclick: () => file.click() }, 'Cambiar foto');
  const remove = h('button', { class: 'btn btn--ghost btn--sm', type: 'button' }, 'Quitar foto');
  const name = h('input', { class: 'input', id: 'profile-name', type: 'text', maxlength: '150', autocomplete: 'name', value: state.user.full_name ?? '' });
  const save = h('button', { class: 'btn btn--primary btn--sm', type: 'submit' }, 'Guardar');
  const error = h('p', { class: 'field__error', id: 'profile-error', hidden: true });

  function apply(user) {
    Object.assign(state.user, user);
    emit('profile-change');
    photo.replaceChildren(avatar(state.user, 'avatar--lg'));
    remove.hidden = !state.user.avatar_version;
  }
  async function busy(button, work, message) {
    button.disabled = true;
    try { apply(await work()); toast.success(message); } catch (err) { toast.error(err.details?.[0]?.message ?? err.message); } finally { button.disabled = false; }
  }
  file.addEventListener('change', () => {
    const picked = file.files[0]; file.value = '';
    if (picked) busy(change, async () => {
      const fd = new FormData(); fd.append('file', await squarePhoto(picked), 'foto.jpg');
      return upload('/auth/avatar', fd, { method: 'PUT' });
    }, 'Foto actualizada.');
  });
  remove.addEventListener('click', () => busy(remove, () => api('/auth/avatar', { method: 'DELETE' }), 'Foto quitada.'));

  const form = h('form', { class: 'profile__form', novalidate: true },
    h('div', { class: 'field' }, h('label', { class: 'field__label', for: 'profile-name' }, 'Nombre visible'),
      h('div', { class: 'profile__row' }, name, save),
      h('p', { class: 'field__help' }, 'Es el que aparece en la cabecera y en la lista de usuarios.'), error),
    h('p', { class: 'note' }, `Entras con ${state.user.email} · ${state.user.role_name}`));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    error.hidden = true; save.disabled = true;
    try { apply(await api('/auth/profile', { method: 'PATCH', body: { full_name: name.value } })); name.value = state.user.full_name; toast.success('Nombre actualizado.'); }
    catch (err) { error.textContent = err.details?.[0]?.message ?? err.message; error.hidden = false; name.focus(); } finally { save.disabled = false; }
  });
  photo.append(avatar(state.user, 'avatar--lg')); remove.hidden = !state.user.avatar_version;
  return h('section', { class: 'card', 'aria-labelledby': 'profile-title' },
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'profile-title' }, 'Tu perfil'), h('p', {}, 'Cómo te ven las demás personas de la oficina.'))),
    h('div', { class: 'card__body profile' }, h('div', { class: 'profile__photo' }, photo, file, change, remove), form));
}
