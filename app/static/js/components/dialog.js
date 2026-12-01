import { h } from '../core/dom.js';

let counter = 0;

// Diálogo de confirmación accesible (<dialog> nativo: gestiona foco, Escape y fondo).
// Devuelve una promesa con true (confirmó) o false (canceló).
export function confirmDialog({ title, message, confirmLabel = 'Confirmar', cancelLabel = 'Cancelar', danger = false }) {
  return new Promise((resolve) => {
    const id = `dlg-${++counter}`;
    const cancel = h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close('cancel') }, cancelLabel);
    const confirm = h('button', { class: `btn ${danger ? 'btn--danger-solid' : 'btn--primary'}`, type: 'button', onclick: () => dialog.close('ok') }, confirmLabel);
    const dialog = h('dialog', { class: 'dialog', 'aria-labelledby': `${id}-t`, 'aria-describedby': `${id}-d` },
      h('div', { class: 'dialog__body' },
        h('h2', { class: 'dialog__title', id: `${id}-t` }, title),
        h('p', { class: 'dialog__text', id: `${id}-d` }, message),
      ),
      h('div', { class: 'dialog__actions' }, cancel, confirm),
    );
    dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close('cancel'); });
    dialog.addEventListener('close', () => {
      const confirmed = dialog.returnValue === 'ok';
      dialog.remove();
      resolve(confirmed);
    });
    document.body.append(dialog);
    dialog.showModal();
    cancel.focus(); // en acciones destructivas el foco inicial va a "Cancelar"
  });
}
