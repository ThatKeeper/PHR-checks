import { h } from '../core/dom.js';

let counter = 0;

// Diálogo de confirmación accesible (<dialog> nativo: gestiona foco, Escape y fondo).
// Devuelve una promesa con true (confirmó) o false (canceló); con `altLabel` hay una tercera salida, que devuelve 'alt'.
export function confirmDialog({ title, message, confirmLabel = 'Confirmar', cancelLabel = 'Cancelar', altLabel = null, danger = false }) {
  return new Promise((resolve) => {
    const id = `dlg-${++counter}`;
    const cancel = h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close('cancel') }, cancelLabel);
    const confirm = h('button', { class: `btn ${danger ? 'btn--danger-solid' : 'btn--primary'}`, type: 'button', onclick: () => dialog.close('ok') }, confirmLabel);
    const alt = altLabel ? h('button', { class: 'btn btn--primary', type: 'button', onclick: () => dialog.close('alt') }, altLabel) : null;
    const dialog = h('dialog', { class: `dialog ${alt ? 'dialog--choices' : ''}`, 'aria-labelledby': `${id}-t`, 'aria-describedby': `${id}-d` },
      h('div', { class: 'dialog__body' },
        h('h2', { class: 'dialog__title', id: `${id}-t` }, title),
        h('p', { class: 'dialog__text', id: `${id}-d` }, message),
      ),
      h('div', { class: 'dialog__actions' }, cancel, confirm, alt),
    );
    dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close('cancel'); });
    dialog.addEventListener('close', () => {
      const answer = dialog.returnValue;
      dialog.remove();
      resolve(answer === 'alt' ? 'alt' : answer === 'ok');
    });
    document.body.append(dialog);
    dialog.showModal();
    cancel.focus(); // en acciones destructivas el foco inicial va a "Cancelar"
  });
}
