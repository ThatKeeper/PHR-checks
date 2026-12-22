import { h } from '../core/dom.js';
import { LIMITS, mb } from '../core/limits.js';
import { icon } from '../core/icons.js';
import { api, upload, fetchBlob } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { state, canWrite } from '../core/state.js';
import { ago, autosave, draftKey, scanDrafts } from '../core/drafts.js';
import { formatBytes } from '../core/format.js';
import { filePage, framePage, rotate, crop } from '../core/imaging.js';
import { pageHeader } from '../components/page.js';
import { withClient } from '../components/guard.js';
import { toast } from '../components/toast.js';
import { confirmDialog } from '../components/dialog.js';
import { pickTransaction } from '../components/pickTransaction.js';
import { loadCategories, downloadHref } from '../components/docPreview.js';
import { looksElectronic, pageReader, readQr, base64ToBlob } from '../core/ocr.js';
import { linesEditor } from '../components/lines.js';
import { attachLookup } from '../components/taxpayerLookup.js';
import { accountControl } from '../components/accountPicker.js';
import { PURCHASE_PAYMENT_METHODS, SALE_PAYMENT_METHODS, options } from '../core/dgii.js';
import { downloadPost } from '../core/download.js';
import { money } from '../core/format.js';
import { SCAN_FORMATS as FORMATS, scanPanel } from '../components/scanData.js';

const MAX_PAGES = LIMITS.scanPages;
const today = () => new Date().toISOString().slice(0, 10);
let seq = 0;

export const scannerPage = withClient((view, { signal }) => {
  const S = { pages: [], stream: null, facing: 'environment', transaction: null, busy: false, result: null, ocr: null, canUpload: true, ready: false, unsaved: false };

  // ------------------------------------------------------------------ contenedores persistentes
  const sourceBox = h('section', { class: 'card', 'aria-labelledby': 'src-title' });
  const cameraBox = h('section', { class: 'card camera', hidden: true, 'aria-label': 'Cámara' });
  const pagesBox = h('section', { class: 'card', 'aria-labelledby': 'pg-title' });
  const ocrBox = h('section', { class: 'card', 'aria-labelledby': 'ocr-title' });
  const formBox = h('section', { class: 'card', 'aria-labelledby': 'fm-title', 'data-write': '' });
  const driveNotice = h('div', { hidden: true });
  const resultBox = h('section', { class: 'card', hidden: true, 'aria-label': 'Resultado' });
  const draftNote = h('div', { class: 'draft-note', role: 'status', hidden: true });
  const stack = h('div', { class: 'stack' }, draftNote, driveNotice, sourceBox, cameraBox, pagesBox, ocrBox, formBox, resultBox);
  view.append(pageHeader('Escáner', 'Captura o importa páginas, lee sus datos y regístralos: las compras y ventas entran y salen del inventario al momento, con la foto archivada.'), stack);

  // Los archivos se guardan en Google Drive: sin Drive se puede leer y descargar, pero no guardar el PDF.
  api('/documents/storage', { signal }).then((st) => {
    S.canUpload = st.can_upload;
    driveNotice.hidden = st.can_upload;
    driveNotice.replaceChildren(st.can_upload ? '' : h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }),
      h('span', {}, 'Google Drive no está conectado: puedes leer los datos y registrar la compra o venta, pero la foto no se puede archivar hasta que el desarrollador lo conecte en Configuración → Google Drive.')));
    updateForm();
  }).catch(() => {});

  // ------------------------------------------------------------------ borrador: salir por accidente no pierde el escaneo
  const KEY = draftKey('escaner'); const PAGES = `${KEY}|paginas`; const DATA = `${KEY}|datos`;
  const failed = () => { S.unsaved = true; };
  function savePages() {
    if (!S.ready || S.result) return;
    S.unsaved = true;
    scanDrafts.put(PAGES, { pages: S.pages.map(({ kind, blob, source, file, name: label }) => ({ kind, blob, source, file, name: label })) }).then(() => { S.unsaved = false; }).catch(failed);
  }
  const saver = autosave(() => {
    if (!S.ready || S.result) return;
    scanDrafts.put(DATA, {
      ocr: S.ocr, qr: S.qr, manual: S.manual, purchaseClass: S.purchaseClass, transaction: S.transaction, text: ocrText.value,
      fields: Object.fromEntries(Object.entries(ocrInputs).map(([k, f]) => [k, { value: f.input.value, hidden: f.wrap.hidden, badge: f.badge.hidden ? null : [f.badge.className, f.badge.textContent] }])),
      type: txType.value, payment: payment.value, account: account.get(), concept: concept.value, lines: lines.draft(),
      name: name.value, category: category.value, docDate: docDate.value, notes: notes.value,
    }).catch(() => {});
  });
  const dropScan = () => { saver.cancel(); S.unsaved = false; scanDrafts.drop(PAGES, DATA).catch(() => {}); };
  for (const type of ['input', 'change']) stack.addEventListener(type, () => { if (S.pages.length) saver.touch(); });
  async function restore() {
    let pages = null; let data = null;
    try { [pages, data] = await Promise.all([scanDrafts.get(PAGES), scanDrafts.get(DATA)]); } catch { /* sin IndexedDB: se avisa al salir */ }
    S.ready = true;
    if (signal.aborted) return;
    if (S.pages.length || !pages?.pages.length) { if (S.pages.length) savePages(); return; }
    S.pages = pages.pages.map((p) => ({ ...p, id: ++seq, url: p.kind === 'image' ? URL.createObjectURL(p.blob) : undefined }));
    if (data) {
      Object.assign(S, { ocr: data.ocr, qr: data.qr, manual: data.manual, purchaseClass: data.purchaseClass, transaction: data.transaction });
      for (const [k, f] of Object.entries(data.fields)) {
        const target = ocrInputs[k]; if (!target) continue;
        target.input.value = f.value; target.wrap.hidden = f.hidden; target.badge.hidden = !f.badge;
        if (f.badge) [target.badge.className, target.badge.textContent] = f.badge;
      }
      ocrText.value = data.text; txType.value = data.type; applyType({ payment: data.payment, account: data.account }); concept.value = data.concept; lines.set(data.lines);
      name.value = data.name; docDate.value = data.docDate; notes.value = data.notes; S.category = data.category; category.value = data.category;
      if (S.ocr) showNotices(S.ocr);
      ocrResult.hidden = !S.ocr && !S.manual;
      if (!ocrResult.hidden) checkSum();
      renderTx();
    }
    draftNote.replaceChildren(icon('rotate-ccw', { size: 16 }), h('span', {}, `Recuperamos el escaneo que dejaste a medias ${ago(data?.at ?? pages.at)}.${S.transaction?.registered ? ' Ya estaba registrado: solo falta archivar la foto.' : ''}`),
      h('button', { class: 'btn btn--ghost btn--sm', type: 'button', onclick: () => reset() }, 'Empezar de cero'));
    draftNote.hidden = false;
    renderPages({ save: false });
    if (!S.ocr && !S.manual) readPages();
  }
  const guard = (e) => { if (S.pages.length && !S.result && (S.unsaved || S.busy)) { e.preventDefault(); e.returnValue = ''; } };
  window.addEventListener('beforeunload', guard);

  // ------------------------------------------------------------------ fuentes
  const fileInput = h('input', { type: 'file', class: 'sr-only', accept: 'image/*,application/pdf,.pdf', multiple: true, tabindex: '-1', 'aria-hidden': 'true' });
  const captureInput = h('input', { type: 'file', class: 'sr-only', accept: 'image/*', capture: 'environment', tabindex: '-1', 'aria-hidden': 'true' });
  fileInput.addEventListener('change', () => { addFiles(Array.from(fileInput.files)); fileInput.value = ''; });
  captureInput.addEventListener('change', () => { addFiles(Array.from(captureInput.files)); captureInput.value = ''; });

  sourceBox.replaceChildren(
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'src-title' }, '1. Elige cómo agregar páginas'),
      h('p', {}, `Hasta ${MAX_PAGES} páginas por escaneo. Si la cámara no está disponible, puedes importar archivos.`))),
    h('div', { class: 'card__body scan-sources' },
      h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-camera', onclick: startCamera }, icon('camera', { size: 18 }), 'Usar cámara'),
      h('button', { class: 'btn btn--secondary', type: 'button', id: 'btn-capture', onclick: () => captureInput.click() }, icon('camera', { size: 18 }), 'Tomar foto con el dispositivo'),
      h('button', { class: 'btn btn--secondary', type: 'button', id: 'btn-import', onclick: () => fileInput.click() }, icon('upload', { size: 18 }), 'Importar imágenes o PDF'),
      fileInput, captureInput),
    h('div', { class: 'card__body', id: 'camera-msg', hidden: true }));

  function sourceMessage(text, level = 'warning') {
    const box = sourceBox.querySelector('#camera-msg');
    box.hidden = !text;
    box.replaceChildren(text ? h('div', { class: `alert alert--${level}`, role: 'alert' }, icon('triangle-alert', { size: 18 }), h('span', {}, text)) : '');
  }

  // ------------------------------------------------------------------ cámara
  const video = h('video', { class: 'camera__video', autoplay: true, playsinline: true, muted: true, 'aria-label': 'Vista de la cámara' });
  cameraBox.replaceChildren(video, h('div', { class: 'camera__bar' },
    h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-snap', onclick: snap }, icon('camera', { size: 18 }), 'Capturar página'),
    h('button', { class: 'btn btn--secondary', type: 'button', onclick: switchCamera }, 'Cambiar cámara'),
    h('button', { class: 'btn btn--ghost', type: 'button', onclick: closeCamera }, 'Listo: leer los datos')));

  async function startCamera() {
    sourceMessage(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      sourceMessage('Este navegador no permite usar la cámara aquí. Usa «Tomar foto con el dispositivo» o «Importar imágenes o PDF».');
      return;
    }
    if (!window.isSecureContext) {
      sourceMessage('La cámara solo funciona con HTTPS (o en localhost). Usa «Tomar foto con el dispositivo» o importa archivos.');
      return;
    }
    stopCamera(false);
    try {
      S.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: S.facing }, width: { ideal: 2560 } }, audio: false });
    } catch (err) {
      const messages = {
        NotAllowedError: 'Permiso de cámara denegado. Habilítalo en el navegador o importa archivos.',
        NotFoundError: 'No se encontró ninguna cámara. Importa archivos en su lugar.',
        NotReadableError: 'La cámara está en uso por otra aplicación.',
      };
      sourceMessage(messages[err.name] ?? 'No se pudo abrir la cámara. Importa archivos en su lugar.');
      return;
    }
    video.srcObject = S.stream;
    cameraBox.hidden = false;
    document.getElementById('btn-snap')?.focus();
  }
  function closeCamera() { stopCamera(); if (S.pages.length && !S.ocr && !S.manual) readPages(); }
  function stopCamera(hide = true) {
    S.stream?.getTracks().forEach((t) => t.stop());
    S.stream = null;
    video.srcObject = null;
    if (hide) cameraBox.hidden = true;
  }
  async function switchCamera() { S.facing = S.facing === 'environment' ? 'user' : 'environment'; await startCamera(); }
  async function snap() {
    if (!video.videoWidth) { toast.info('La cámara todavía se está iniciando.'); return; }
    if (S.pages.length >= MAX_PAGES) { toast.error(`Máximo ${MAX_PAGES} páginas por escaneo.`); return; }
    try { addImage(await framePage(video), `Captura ${S.pages.length + 1}`); toast.success(`Página ${S.pages.length} capturada.`); } catch (err) { toast.error(err.message); }
  }

  // ------------------------------------------------------------------ páginas
  function addImage({ blob, source }, name) { S.pages.push({ id: ++seq, kind: 'image', blob, source, url: URL.createObjectURL(blob), name }); renderPages(); }

  async function addFiles(files) {
    sourceMessage(null);
    for (const file of files) {
      if (S.pages.length >= MAX_PAGES) { toast.error(`Máximo ${MAX_PAGES} páginas por escaneo. Se omitieron los archivos restantes.`); break; }
      const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
      if (isPdf) { S.pages.push({ id: ++seq, kind: 'pdf', file, name: file.name }); continue; }
      try { addImage(await filePage(file), file.name); } catch (err) { toast.error(`«${file.name}»: ${err.message}`); }
    }
    renderPages();
    if (S.pages.length && !S.ocr && !S.manual) readPages();      // la lectura empieza sola
  }

  function renderPages({ save = true } = {}) {
    if (save) savePages();
    const n = S.pages.length;
    const list = n ? h('ol', { class: 'thumbs' }, S.pages.map((p, i) => h('li', { class: 'thumb' },
      p.kind === 'image' ? h('img', { class: 'thumb__img', src: p.url, alt: `Página ${i + 1}` })
        : h('div', { class: 'thumb__pdf' }, icon('file-text', { size: 32 }), h('span', {}, p.name), h('small', {}, `PDF · ${formatBytes(p.file.size)}`)),
      h('span', { class: 'thumb__n' }, `Página ${i + 1}`),
      h('div', { class: 'thumb__tools', role: 'group', 'aria-label': `Acciones de la página ${i + 1}` },
        p.kind === 'image' ? [
          tool('rotate-ccw', 'Girar a la izquierda', () => mutate(p, (b) => rotate(b, -90))),
          tool('rotate-cw', 'Girar a la derecha', () => mutate(p, (b) => rotate(b, 90))),
          tool('crop', 'Recortar', () => openCrop(p)),
        ] : null,
        tool('arrow-up', 'Mover antes', () => move(i, -1), i === 0),
        tool('arrow-down', 'Mover después', () => move(i, 1), i === n - 1),
        tool('trash-2', 'Quitar página', () => removePage(p), false, true))))) : h('p', { class: 'chart__empty' }, 'Todavía no hay páginas. Usa la cámara o importa archivos.');
    pagesBox.replaceChildren(
      h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'pg-title' }, '2. Revisa y ordena las páginas'), h('p', { 'aria-live': 'polite' }, `${n} de ${MAX_PAGES} páginas`))),
      h('div', { class: 'card__body' }, list));
    updateForm();
  }
  function tool(iconName, label, onClick, disabled = false, danger = false) {
    return h('button', { class: `btn btn--sm btn--icon ${danger ? 'btn--danger' : 'btn--secondary'}`, type: 'button', 'aria-label': label, title: label, disabled: disabled ? true : undefined, onclick: onClick }, icon(iconName, { size: 16 }));
  }
  async function mutate(page, op) {
    try {
      const [blob, source] = [await op(page.blob), await op(page.source)];
      URL.revokeObjectURL(page.url);
      page.source = source; page.blob = blob; page.read = null; page.url = URL.createObjectURL(blob);
      renderPages();
    } catch (err) { toast.error(err.message); }
  }
  function move(i, delta) { const j = i + delta; if (j < 0 || j >= S.pages.length) return; [S.pages[i], S.pages[j]] = [S.pages[j], S.pages[i]]; renderPages(); }
  function removePage(p) { if (p.url) URL.revokeObjectURL(p.url); S.pages = S.pages.filter((x) => x !== p); if (!S.pages.length) clearRead(); renderPages(); }

  // ------------------------------------------------------------------ recorte (por márgenes)
  function openCrop(page) {
    const m = { left: 0, top: 0, right: 0, bottom: 0 };
    const shades = { top: h('div', { class: 'crop__shade' }), bottom: h('div', { class: 'crop__shade' }), left: h('div', { class: 'crop__shade' }), right: h('div', { class: 'crop__shade' }) };
    const sliders = {};
    const paint = () => {
      Object.assign(shades.top.style, { left: '0', right: '0', top: '0', height: `${m.top}%` });
      Object.assign(shades.bottom.style, { left: '0', right: '0', bottom: '0', height: `${m.bottom}%` });
      Object.assign(shades.left.style, { left: '0', top: `${m.top}%`, bottom: `${m.bottom}%`, width: `${m.left}%` });
      Object.assign(shades.right.style, { right: '0', top: `${m.top}%`, bottom: `${m.bottom}%`, width: `${m.right}%` });
    };
    const field = (key, label) => {
      const out = h('output', {}, '0 %');
      const input = h('input', { type: 'range', min: '0', max: '45', step: '1', value: '0', id: `crop-${key}`, 'aria-label': `Margen ${label.toLowerCase()}` });
      input.addEventListener('input', () => { m[key] = Number(input.value); out.textContent = `${m[key]} %`; paint(); });
      sliders[key] = input;
      return h('div', { class: 'crop__field' }, h('label', { for: `crop-${key}` }, label), input, out);
    };
    const apply = h('button', { class: 'btn btn--primary', type: 'button' }, 'Aplicar recorte');
    const dialog = h('dialog', { class: 'dialog dialog--form dialog--wide', 'aria-labelledby': 'crop-title' },
      h('div', { class: 'dialog__body' }, h('h2', { class: 'dialog__title', id: 'crop-title' }, 'Recortar página'),
        h('p', { class: 'dialog__text' }, 'Ajusta los márgenes que quieres quitar. La zona oscura se descartará.'),
        h('div', { class: 'crop' }, h('img', { src: page.url, alt: 'Página a recortar', class: 'crop__img' }), ...Object.values(shades)),
        h('div', { class: 'crop__fields' }, field('left', 'Izquierda'), field('top', 'Arriba'), field('right', 'Derecha'), field('bottom', 'Abajo'))),
      h('div', { class: 'dialog__actions' },
        h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => dialog.close() }, 'Cancelar'),
        h('button', { class: 'btn btn--ghost', type: 'button', onclick: () => { for (const k of Object.keys(m)) { m[k] = 0; sliders[k].value = '0'; sliders[k].dispatchEvent(new Event('input')); } } }, 'Restablecer'), apply));
    apply.addEventListener('click', async () => {
      if (!Object.values(m).some(Boolean)) { dialog.close(); return; }
      apply.disabled = true;
      await mutate(page, (b) => crop(b, { left: m.left / 100, top: m.top / 100, right: m.right / 100, bottom: m.bottom / 100 }));
      dialog.close();
    });
    dialog.addEventListener('close', () => dialog.remove());
    paint();
    document.body.append(dialog);
    dialog.showModal();
  }

  // ------------------------------------------------------------------ lectura automática (OCR en el navegador)
  const CONF = { high: ['Seguro', 'badge--success'], medium: ['Revisar', 'badge--warning'], low: ['Dudoso', 'badge--warning'], none: ['No encontrado', 'badge--danger'] };
  const OCR_FIELDS = [
    ['rnc', 'RNC o cédula', 'text'], ['name', 'Emisor', 'text'], ['ncf', 'NCF', 'text'], ['date', 'Fecha', 'date'], ['modified_ncf', 'NCF modificado', 'text'],
    ['subtotal', 'Subtotal sin ITBIS', 'money'], ['exempt', 'De eso, exento', 'money'], ['itbis', 'ITBIS', 'money'], ['tip', 'Propina legal', 'money'],
    ['other_taxes', 'ISC y otros impuestos', 'money'], ['itbis_withheld', 'ITBIS retenido', 'money'], ['isr_withheld', 'ISR retenido', 'money'], ['total', 'Total', 'money'],
  ];
  const OPTIONAL = new Set(['modified_ncf', 'exempt', 'tip', 'other_taxes', 'itbis_withheld', 'isr_withheld']);      // solo se muestran si aparecen
  const EXPORTED = ['name', 'rnc', 'ncf', 'date', 'subtotal', 'itbis', 'tip', 'total'];
  const ocrInputs = {};
  const ocrText = h('textarea', { class: 'input input--area ocr__text', id: 'ocr-text', rows: 8, spellcheck: 'false' });
  const ocrProgress = h('progress', { max: '100', value: '0', hidden: true });
  const ocrStatus = h('p', { class: 'form__status', 'aria-live': 'polite', hidden: true });
  const ocrWarnings = h('div', { class: 'stack stack--tight' });
  const ocrResult = h('div', { class: 'form-grid ocr', hidden: true });
  const readBtn = h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-ocr', disabled: true, onclick: readPages }, icon('scan-line', { size: 18 }), 'Leer datos automáticamente');
  const formatSel = h('select', { class: 'select', id: 'ocr-format', 'aria-label': 'Formato del archivo' }, FORMATS.map(([v, l]) => h('option', { value: v }, l)));
  const txType = h('select', { class: 'select', id: 'ocr-type', 'aria-label': 'Registrar como' },
    h('option', { value: 'purchase' }, 'Compra (entra al inventario)'), h('option', { value: 'sale' }, 'Venta (sale del inventario)'), h('option', { value: 'expense' }, 'Gasto'),
    h('option', { value: 'none' }, 'Solo archivar la foto (sin registrar)'));
  txType.value = 'purchase';
  const manualBtn = h('button', { class: 'btn btn--ghost', type: 'button', id: 'btn-manual', onclick: () => { S.manual = true; ocrResult.hidden = false; ocrInputs.name.input.focus(); updateForm(); saver.touch(); } }, 'Escribir los datos a mano');

  for (const [key, label, type, wide] of OCR_FIELDS) {
    const input = h('input', { class: 'input', id: `ocr-${key}`, type: type === 'date' ? 'date' : 'text', inputmode: type === 'money' ? 'decimal' : undefined, autocomplete: 'off' });
    const badge = h('span', { class: 'badge', hidden: true });
    const labelText = h('span', {}, label);
    const wrap = h('div', { class: `field ${wide ? 'field--wide' : ''}` }, h('label', { class: 'field__label', for: `ocr-${key}` }, labelText, ' ', badge), input);
    ocrInputs[key] = { input, badge, type, wrap, labelText };
    input.addEventListener('input', (e) => { if (e.isTrusted) { badge.className = 'badge badge--info'; badge.textContent = 'Editado'; } if (type === 'money') checkSum(); });
    ocrResult.append(wrap);
  }
  attachLookup({ rncInput: ocrInputs.rnc.input, nameInput: ocrInputs.name.input, hintHost: ocrInputs.rnc.wrap });
  const sumCheck = h('p', { class: 'scan-check', 'aria-live': 'polite' });
  const cents = (key) => Math.round((Number(ocrInputs[key].input.value.replace(/[,\s]/g, '')) || 0) * 100);
  function checkSum() {
    const expected = cents('subtotal') + cents('itbis') + cents('tip') + cents('other_taxes'); const total = cents('total');
    const ok = total > 0 && Math.abs(expected - total) <= 100;
    sumCheck.dataset.tone = ok ? 'ok' : 'warn';
    sumCheck.textContent = !total ? '' : ok ? '✓ Los montos cuadran: subtotal + impuestos = total.' : `No cuadra: subtotal + impuestos suman ${money(expected / 100)} y el total es ${money(total / 100)}.`;
  }
  // Cómo se registrará: concepto, cuenta, forma de pago y artículos
  const concept = h('input', { class: 'input', id: 'ocr-concept', type: 'text', maxlength: '300', placeholder: 'En qué se gastó, con tus palabras' });
  const payment = h('select', { class: 'select', id: 'ocr-payment' });
  const accountBox = h('div', {}); let account = null;
  const lines = linesEditor({ kind: () => txType.value, scan: true });
  const linesHelp = h('p', { class: 'form-section__help' });
  const expenseHint = h('div', { class: 'alert alert--warning', role: 'note', hidden: true }, icon('triangle-alert', { size: 18 }),
    h('span', {}, 'Como gasto, los artículos que no existan en el inventario no se crean. Si es mercancía o materia prima, regístralo como compra.'),
    h('button', { class: 'btn btn--secondary btn--sm', type: 'button', id: 'btn-as-purchase', onclick: () => { txType.value = 'purchase'; txType.dispatchEvent(new Event('change', { bubbles: true })); } }, 'Registrar como compra'));
  const LINES_HELP = { purchase: 'Los leídos de la factura. Al guardar entran al inventario; los nuevos se crean solos.', sale: 'Los leídos de la factura. Al guardar salen del inventario; los que falten se crean.', expense: 'Al guardar suman existencia los que ya están en el inventario.', none: 'Solo se guardan con la foto: no mueven el inventario.' };
  const hintExpense = () => { expenseHint.hidden = txType.value !== 'expense' || !lines.get().some((l) => l.track && !l.item_id); };
  lines.node.addEventListener('input', () => hintExpense());
  lines.node.addEventListener('change', () => hintExpense());
  const conceptField = h('div', { class: 'field field--wide' }, h('label', { class: 'field__label', for: 'ocr-concept' }, 'Concepto'), concept);
  const paymentField = h('div', { class: 'field', 'data-write': '' }, h('label', { class: 'field__label', for: 'ocr-payment' }, 'Forma de pago o cobro'), payment);
  const accountField = h('div', { class: 'field field--wide', 'data-write': '' }, h('label', { class: 'field__label', for: 'ocr-account' }, 'Cuenta contable'), accountBox);
  function applyType(keep = {}) {
    const sale = txType.value === 'sale';
    ocrInputs.name.labelText.textContent = sale ? 'Cliente' : 'Emisor';
    conceptField.hidden = txType.value !== 'expense';
    const wanted = keep.payment ?? payment.value;
    payment.replaceChildren(...options(sale ? SALE_PAYMENT_METHODS : PURCHASE_PAYMENT_METHODS).filter((o) => !(sale && o.value === '08')).map((o) => h('option', { value: o.value }, o.label)));
    payment.value = wanted || '';
    const input = h('input', { class: 'input', id: 'ocr-account', type: 'text', placeholder: 'Opcional' });
    const code = keep.account ?? '';
    account = accountControl(input, { groups: sale ? ['income'] : ['expense', 'production', 'cost', 'asset'] });
    accountBox.replaceChildren(account.node); account.set(code);
    const none = txType.value === 'none';
    paymentField.hidden = none; accountField.hidden = none;
    linesHelp.textContent = LINES_HELP[txType.value];
    lines.refresh(); hintExpense();
  }
  txType.addEventListener('change', () => { applyType(); updateForm(); });
  const qrNote = h('div', { class: 'alert alert--info', role: 'note', hidden: true }, icon('circle-check', { size: 18 }), h('span', {}, 'RNC, e-NCF, fecha y total tomados del código QR de la DGII impreso en la factura.'));
  ocrResult.prepend(h('div', { class: 'field field--wide' }, qrNote));
  ocrResult.append(
    h('div', { class: 'field field--wide' }, sumCheck, ocrWarnings),
    h('div', { class: 'field field--wide field--section' }, h('h3', { class: 'form-section__title' }, 'Artículos'), linesHelp, lines.node, expenseHint),
    h('div', { class: 'field field--wide field--section', 'data-write': '' }, h('h3', { class: 'form-section__title' }, 'Cómo registrarlo')),
    h('div', { class: 'field', 'data-write': '' }, h('label', { class: 'field__label', for: 'ocr-type' }, 'Registrar como'), txType),
    paymentField,
    conceptField,
    accountField,
    h('details', { class: 'field field--wide reference' }, h('summary', {}, 'Texto reconocido (puedes corregirlo y volver a analizar)'), ocrText,
      h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => analyze([ocrText.value], S.qr).catch((e) => toast.error(e.message)) }, 'Volver a analizar')),
    h('div', { class: 'field field--wide ocr__actions' },
      h('div', { class: 'ocr__group', 'data-export': '' }, h('span', { class: 'field__label' }, 'Descargar los datos'),
        h('div', { class: 'toolbar' }, formatSel, h('button', { class: 'btn btn--secondary', type: 'button', onclick: downloadData }, icon('download', { size: 18 }), 'Descargar')))));

  ocrBox.replaceChildren(
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'ocr-title' }, '3. Comprueba los datos'),
      h('p', {}, 'Empieza sola al importar. Todo se reconoce en este equipo: emisor, RNC, NCF, fecha, montos, artículos y el código QR de los e-CF.'))),
    h('div', { class: 'card__body stack' }, h('div', { class: 'toolbar' }, readBtn, manualBtn), ocrStatus, ocrProgress, ocrResult));

  function setOcrStatus(text, pct = null) {
    ocrStatus.hidden = !text; ocrStatus.textContent = text ?? '';
    ocrProgress.hidden = pct === null; if (pct !== null) ocrProgress.value = pct;
  }

  // Olvida lo leído: los datos de unas páginas no pueden guardarse con la foto de otras
  function clearRead() {
    S.ocr = null; S.qr = []; S.manual = false; lines.set([]); ocrResult.hidden = true;
    for (const f of Object.values(ocrInputs)) { f.input.value = ''; f.badge.hidden = true; }
    if (S.transaction?.registered) { S.transaction = null; renderTx(); }
    ocrText.value = ''; ocrWarnings.replaceChildren();
  }

  async function readPages() {
    if (!S.pages.length || S.reading) return;
    readBtn.disabled = true; readBtn.classList.add('is-loading');
    S.reading = true; updateForm();
    const texts = []; const alternates = [[], []]; const codes = new Set(); const readers = [];
    try {
      let n = 0;
      const total = S.pages.length;
      for (const p of S.pages) {
        n += 1;
        const images = [];
        if (p.kind === 'image') images.push(p.source);
        else {
          setOcrStatus(`Abriendo «${p.name}»…`, 0);
          const fd = new FormData(); fd.append('file', p.file, p.file.name);
          const res = await upload(scoped('/scanner/pdf-text'), fd, { signal });
          for (const page of res.pages) {
            if (page.qr_image) {
              const picture = base64ToBlob(page.qr_image); const quick = await readQr(picture);
              for (const c of quick.length || !looksElectronic(page.text) ? quick : await readQr(picture, { deep: true })) codes.add(c);
            }
            if (page.text) { texts.push(page.text); alternates.forEach((a) => a.push(page.text)); } else images.push(base64ToBlob(page.image));
          }
        }
        for (const img of images) {
          setOcrStatus(`Buscando el código QR: página ${n} de ${total}…`, 0);
          const quick = await readQr(img);
          quick.forEach((c) => codes.add(c));
          const reader = pageReader(img, (fraction, stage) => setOcrStatus(`${stage}: página ${n} de ${total}… ${Math.round(fraction * 100)} %`, Math.round(fraction * 100)));
          const first = await reader.first();
          if (first.degrees && p.kind === 'image') await mutate(p, (b) => rotate(b, first.degrees));      // la foto estaba de lado
          if (!quick.length && looksElectronic(first.text)) {
            setOcrStatus(`Comprobante electrónico: buscando su código QR en la página ${n} de ${total}…`, 100);
            for (const c of await readQr(img, { deep: true })) codes.add(c);
          }
          readers.push({ reader, at: texts.length });
          texts.push(first.text); alternates.forEach((a) => a.push(''));
        }
      }
      const join = (list) => list.join('\n\n----- página siguiente -----\n\n').trim();
      S.qr = [...codes].slice(0, 20);
      ocrText.value = join(texts);
      if (ocrText.value || S.qr.length) {
        // Si algo quedó dudoso, se vuelve a leer con otro tratamiento de la imagen y se contrastan las lecturas
        let res = await analyze([ocrText.value], S.qr);
        for (let round = 0; round < 2 && readers.length && readers.length <= 5 && doubtful(res); round += 1) {
          for (const [i, r] of readers.entries()) {
            setOcrStatus(`Comprobando los datos dudosos: ${i + 1} de ${readers.length}…`, 0);
            alternates[round][r.at] = (await r.reader.more(round)).text;
          }
          res = await analyze([ocrText.value, ...alternates.slice(0, round + 1).map(join)], S.qr);
        }
        finishAnalysis(res);
        return;
      }
      if (!ocrText.value) { toast.warning('No se reconoció texto. Prueba con una foto más nítida y bien iluminada, o escribe los datos a mano.'); return; }
    } catch (err) {
      if (err.name !== 'AbortError') toast.error(err.message);
    } finally {
      S.reading = false; readBtn.classList.remove('is-loading'); setOcrStatus(null);
      if (!S.pages.length) clearRead();      // las quitaron mientras se leían
      updateForm();
    }
  }

  function doubtful(res) {
    const f = res.fields; const sure = (key) => f[key]?.confidence === 'high';
    return !res.balanced || !sure('ncf') || !sure('rnc') || !sure('date') || (!res.items.length && res.direction !== 'purchase');
  }

  async function analyze([text, ...others], qr = []) {
    if (!text.trim() && !qr?.length) return null;
    const res = await api(scoped('/scanner/extract'), { method: 'POST', body: { text: text.slice(0, 100000), alternates: others.filter(Boolean).map((t) => t.slice(0, 100000)), qr: qr ?? [] }, signal });
    S.ocr = res;
    for (const [key, , type] of OCR_FIELDS) {
      const f = res.fields[key] ?? { value: null, confidence: 'none' };
      const { input, badge } = ocrInputs[key];
      input.value = f.value ?? '';
      const [label, cls] = CONF[f.confidence] ?? CONF.none;
      badge.hidden = false; badge.className = `badge ${cls}`; badge.textContent = label;
      badge.title = f.source ? `Leído de: ${f.source}` : '';
      if (type === 'money' && f.value) input.title = money(f.value);
      ocrInputs[key].wrap.hidden = OPTIONAL.has(key) && !f.value;
    }
    const s = res.suggestion;
    txType.value = s.type; txType.dispatchEvent(new Event('change'));
    applyType({ payment: s.payment_method, account: s.account_code });
    concept.value = s.concept ?? '';
    S.purchaseClass = s.purchase_class;
    lines.set(res.items.map((i) => ({ ...i, track: true })));
    hintExpense();
    showNotices(res);
    checkSum();
    ocrResult.hidden = false;
    saver.touch(); updateForm();
    return res;
  }
  function showNotices(res) {
    qrNote.hidden = !res.from_qr;
    ocrWarnings.replaceChildren(...res.warnings.map((w) => h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }), h('span', {}, w))));
  }

  function finishAnalysis(res) {
    if (!res) return;
    // Sugerencias para el documento: nombre, fecha y notas con lo leído
    const v = ocrValues();
    if (v.ncf && name.value.startsWith('Escaneo ')) name.value = `Factura ${v.ncf}${v.name ? ` · ${v.name}` : ''}`.slice(0, 120);
    if (v.date && !docDate.value) docDate.value = v.date;
    if (!notes.value.trim()) notes.value = [v.rnc && `RNC ${v.rnc}`, v.ncf && `NCF ${v.ncf}`, v.total && `Total RD$ ${v.total}`].filter(Boolean).join(' · ');
    if (res.document_kind === 'credit_note') toast.info('Parece una nota de crédito (B04/E34).');
  }

  function ocrValues() {
    const out = {};
    for (const [key, , type] of OCR_FIELDS) {
      let value = ocrInputs[key].input.value.trim();
      if (type === 'money') value = value.replace(/[,\s]/g, '').replace(/^RD\$/i, '');
      out[key] = value || null;
    }
    return out;
  }

  const exported = () => { const v = ocrValues(); return Object.fromEntries(EXPORTED.map((k) => [k, v[k]])); };
  const apiMessage = (err) => (err.details?.length ? err.details.map((d) => d.message).join(' ') : err.message);

  async function downloadData() {
    try {
      await downloadPost(scoped('/scanner/export'), { format: formatSel.value, filename: name.value.trim() || 'Documento escaneado', fields: exported(), text: ocrText.value.slice(0, 100000) });
    } catch (err) { toast.error(apiMessage(err)); }
  }

  // ------------------------------------------------------------------ registro: la compra o venta y su inventario, a la vez
  const TYPES = { purchase: 'Compra', expense: 'Gasto', sale: 'Venta' };
  const movedText = (item) => { const n = item.lines.filter((l) => l.item_id).length; return n ? `: ${n} ${n === 1 ? 'artículo actualizado' : 'artículos actualizados'} en el inventario` : ''; };
  const linked = (item) => { S.transaction = { id: item.id, type: item.type, ncf: item.ncf, third_party_name: item.third_party_name, line_count: item.lines.length, registered: true, moved: item.lines.filter((l) => l.item_id).length }; renderTx(); saver.touch(); saver.flush(); };
  /** ¿Hay algo que registrar antes de archivar? */
  const toRegister = () => canWrite() && !ocrResult.hidden && txType.value !== 'none' && !S.transaction;

  /** Envía la operación; si falta existencia, pregunta y la cubre con un ajuste. Devuelve null si la persona prefirió corregir. */
  async function send(path, method, body) {
    try { return await api(scoped(path), { method, body }); } catch (err) {
      if (err.code !== 'stock_shortage' || body.stock_policy !== 'create') throw err;
      const ok = await confirmDialog({ title: 'No alcanza la existencia', message: `${apiMessage(err)} ¿Registrar igualmente? Se anotará en el inventario un ajuste por lo que falta, para que la existencia quede en cero y no en negativo.`,
        confirmLabel: 'Registrar y ajustar', cancelLabel: 'Corregir los datos' });
      return ok ? api(scoped(path), { method, body: { ...body, stock_policy: 'cover' } }) : null;
    }
  }

  /** Un registro que ya existía sin artículos: se le ponen los leídos, para que también mueva el inventario. */
  async function completeLines(tx) {
    const items = lines.get();
    if (tx.line_count || !items.length || txType.value !== tx.type || lines.validate(items)) return true;
    const res = await send(`/transactions/${tx.id}`, 'PATCH', { lines: items, stock_policy: tx.type === 'sale' ? 'create' : 'strict' });
    if (!res) return false;
    linked(res.item);
    toast.success(`Artículos añadidos a la ${TYPES[tx.type].toLowerCase()} que ya estaba registrada${movedText(res.item)}.`);
    return true;
  }

  /** Devuelve true cuando se puede seguir y archivar la foto. Nunca registra dos veces: lo hecho queda en S.transaction. */
  async function register() {
    if (S.transaction) return S.transaction.registered || !canWrite() || ocrResult.hidden ? true : completeLines(S.transaction);
    if (!toRegister()) return true;
    const v = ocrValues();
    const type = txType.value; const sale = type === 'sale';
    const missing = [['name', sale ? 'cliente' : 'emisor', type !== 'expense'], ['date', 'fecha', true], ['subtotal', 'subtotal', true]].filter(([k, , needed]) => needed && !v[k]);
    if (missing.length) { ocrInputs[missing[0][0]].input.focus(); throw new Error(`Para registrar falta: ${missing.map(([, l]) => l).join(', ')}. Complétalo en el paso 3 o elige «Solo archivar la foto».`); }
    const items = lines.get(); const problem = lines.validate(items);
    if (problem) throw new Error(problem);
    if (type !== 'expense' && !items.some((i) => i.track)) {
      const without = await confirmDialog({ title: `Esta ${TYPES[type].toLowerCase()} no moverá el inventario`, message: items.length ? 'Ningún artículo tiene marcada la casilla «Inventario».' : 'No se leyeron artículos en la factura. Agrégalos para que el inventario se actualice.',
        confirmLabel: 'Registrar sin inventario', cancelLabel: items.length ? 'Revisar los artículos' : 'Agregar artículos' });
      if (!without) { if (items.length) lines.input.scrollIntoView({ block: 'center' }); else lines.input.click(); return false; }
    }
    const credit = ['B04', 'E34'].includes((v.ncf ?? '').slice(0, 3)) ? -1 : 1;
    const itbis = Number(v.itbis || 0); const exempt = itbis > 0 ? Math.min(Number(v.exempt || 0), Number(v.subtotal)) : Number(v.subtotal);
    const taxed = Number(v.subtotal) - exempt;
    // En una nota de crédito los importes van en negativo y el servidor no admite un exento negativo: todo va en la base
    const amounts = credit < 0 ? { taxable_amount: (-Number(v.subtotal)).toFixed(2), exempt_amount: '0.00' } : { taxable_amount: taxed.toFixed(2), exempt_amount: exempt.toFixed(2) };
    const body = {
      type, transaction_date: v.date, ncf: v.ncf, third_party_name: v.name, third_party_rnc: v.rnc, stock_policy: sale ? 'create' : 'strict',
      ...(sale ? { income_type: '01' } : { purchase_class: S.purchaseClass || (type === 'purchase' ? '09' : '02') }),
      ...amounts, ...(itbis > 0 ? { itbis_treatment: 'manual', itbis_amount: (credit * itbis).toFixed(2) } : { itbis_treatment: 'exempt' }),
      legal_tip: v.tip || '0.00', other_taxes: v.other_taxes || '0.00', modified_ncf: v.modified_ncf, payment_method: payment.value || null, account_code: account.get() || null,
      ...(type === 'expense' ? { concept: concept.value.trim() || null } : {}), lines: items,
      ...(v.itbis_withheld || v.isr_withheld ? { itbis_withheld: v.itbis_withheld || '0.00', isr_withheld: v.isr_withheld || '0.00' } : {}),
      notes: 'Registrado desde el escáner (lectura automática).',
    };
    let res;
    try { res = await send('/transactions', 'POST', body); } catch (err) {
      const existing = err.code === 'duplicate_ncf' ? err.details?.[0]?.existing : null;
      if (!existing) throw new Error(apiMessage(err));
      const adds = existing.type === type && !existing.line_count && items.length;
      const ok = await confirmDialog({ title: 'Ese comprobante ya está registrado', confirmLabel: 'Usar el registro que existe', cancelLabel: 'Corregir los datos',
        message: `${TYPES[existing.type]} ${existing.ncf} · ${existing.third_party_name}. No se registrará otra vez: la foto quedará vinculada a ese registro${adds ? ' y se le añadirán los artículos leídos, para que muevan el inventario' : ''}.` });
      if (!ok || !(await completeLines(existing))) return false;
      if (!S.transaction) { S.transaction = { ...existing, registered: true }; renderTx(); saver.touch(); saver.flush(); }
      return true;
    }
    if (!res) return false;
    linked(res.item);
    for (const w of res.warnings ?? []) toast[w.code === 'stock' ? 'info' : 'warning'](w.message);
    toast.success(`${{ purchase: 'Compra registrada', expense: 'Gasto registrado', sale: 'Venta registrada' }[type]}${movedText(res.item)}.`);
    return true;
  }

  // ------------------------------------------------------------------ datos del documento y generación
  const clientName = () => state.clientNames[state.clientId] ?? 'el cliente activo';
  const name = h('input', { class: 'input', id: 'scan-name', type: 'text', value: `Escaneo ${today()}` });
  const category = h('select', { class: 'select', id: 'scan-category' }, h('option', { value: '' }, 'Sin categoría (se sugerirá por reglas)'));
  const docDate = h('input', { class: 'input', id: 'scan-date', type: 'date' });
  const notes = h('textarea', { class: 'input input--area', id: 'scan-notes', rows: 2 });
  const confirmBox = h('input', { type: 'checkbox', id: 'scan-confirm' });
  const txChip = h('span', { class: 'chip', hidden: true });
  const progress = h('progress', { max: '100', value: '0', hidden: true });
  const status = h('p', { class: 'form__status', 'aria-live': 'polite', hidden: true });
  const errorBox = h('div', { class: 'alert alert--danger', role: 'alert', hidden: true });
  const generate = h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-generate', disabled: true, onclick: save }, 'Guardar en el archivo');
  const labelled = (id, text, control, wide = false) => h('div', { class: `field ${wide ? 'field--wide' : ''}` }, h('label', { class: 'field__label', for: id }, text), control);

  loadCategories().then((cats) => { category.append(...cats.map((c) => h('option', { value: c.id }, c.name))); if (S.category) category.value = S.category; }).catch(() => {});
  confirmBox.addEventListener('change', updateForm);

  formBox.replaceChildren(
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'fm-title' }, '4. Registra y guarda'), h('p', {}, 'De una vez: la operación en la contabilidad, sus artículos en el inventario y la foto en el archivo documental del cliente.'))),
    h('div', { class: 'card__body form' },
      h('div', { class: 'client-banner' }, icon('users', { size: 18 }), h('span', {}, 'Se guardará en: ', h('strong', {}, clientName()))),
      h('div', { class: 'form-grid' },
        labelled('scan-name', 'Nombre del documento', name, true), labelled('scan-category', 'Categoría', category), labelled('scan-date', 'Fecha del documento', docDate),
        labelled('scan-notes', 'Notas', notes, true),
        h('div', { class: 'field field--wide' }, h('span', { class: 'field__label' }, 'Registro vinculado'),
          h('div', { class: 'chip-row' }, txChip, h('button', { class: 'btn btn--secondary btn--sm', type: 'button', id: 'tx-pick', onclick: pickTx }, 'Vincular a uno que ya existe'),
            h('button', { class: 'btn btn--ghost btn--sm', type: 'button', id: 'tx-clear', hidden: true, onclick: () => { S.transaction = null; renderTx(); updateForm(); saver.touch(); } }, 'Quitar')))),
      h('label', { class: 'check check--block' }, confirmBox, h('span', {}, `Confirmo que estas páginas pertenecen a «${clientName()}».`)),
      status, progress, errorBox, h('div', { class: 'toolbar' }, generate)));

  async function pickTx() { const tx = await pickTransaction(); if (tx) { S.transaction = tx; renderTx(); updateForm(); saver.touch(); } }
  function renderTx() {
    const t = S.transaction;
    txChip.hidden = !t;
    txChip.textContent = t ? `${t.registered ? '✓ ' : ''}${TYPES[t.type] ?? ''} ${t.ncf ?? '(sin NCF)'} · ${t.third_party_name}` : '';
    formBox.querySelector('#tx-clear').hidden = !t || Boolean(t.registered);      // lo ya registrado no se suelta: se registraría dos veces
    formBox.querySelector('#tx-pick').hidden = Boolean(t?.registered);
    txType.disabled = Boolean(t?.registered);
  }
  function updateForm() {
    const pending = toRegister();
    generate.disabled = S.busy || !S.pages.length || !confirmBox.checked || S.reading || (!S.canUpload && !pending);      // sin esperar la lectura se guardaría la foto sin sus datos
    generate.textContent = S.reading ? 'Leyendo los datos…' : !pending ? 'Guardar en el archivo' : `Registrar ${TYPES[txType.value].toLowerCase()}${S.canUpload ? ' y guardar' : ''}`;
    manualBtn.hidden = !canWrite() || !S.pages.length || S.reading || !ocrResult.hidden;
    readBtn.disabled = !S.pages.length || S.reading;
  }

  const fail = (text) => { errorBox.replaceChildren(icon('circle-alert', { size: 18 }), h('span', {}, text)); errorBox.hidden = false; };

  /** Un solo botón: primero registra (compra, venta o gasto, con su inventario) y después archiva la foto vinculada. */
  async function save() {
    errorBox.hidden = true;
    const total = S.pages.reduce((sum, p) => sum + (p.kind === 'image' ? p.blob.size : p.file.size), new Blob([readData()]).size);
    // El servidor rechaza peticiones más grandes que su límite (en Vercel, ~4.5 MB): se avisa antes de registrar nada.
    if (S.canUpload && total > LIMITS.request - 64 * 1024) {
      fail(`Las páginas suman ${mb(total)} y el servidor acepta hasta ${mb(LIMITS.request)} por escaneo. Guarda este documento en dos partes (quita algunas páginas y escanéalas después).`);
      return;
    }
    S.busy = true; updateForm(); generate.classList.add('is-loading');
    let go = false;
    try { go = await register(); } catch (err) { if (err.name !== 'AbortError') fail(apiMessage(err)); } finally { S.busy = false; generate.classList.remove('is-loading'); updateForm(); }
    if (!go) return;
    if (S.canUpload) await archive(); else showResult(null);
  }
  const readData = () => (!ocrResult.hidden ? JSON.stringify({
    fields: ocrValues(), text: ocrText.value.slice(0, 100000),
    items: lines.get().slice(0, 300).map(({ description, quantity, unit_price }) => ({ description, quantity, unit_price })),
  }) : '');

  async function archive() {
    const fd = new FormData();
    S.pages.forEach((p, i) => (p.kind === 'image' ? fd.append('pages', p.blob, `pagina-${i + 1}.jpg`) : fd.append('pages', p.file, p.file.name)));
    if (name.value.trim()) fd.append('name', name.value.trim());
    if (category.value) fd.append('category_id', category.value);
    if (docDate.value) fd.append('document_date', docDate.value);
    if (notes.value.trim()) fd.append('notes', notes.value.trim());
    if (S.transaction) fd.append('transaction_id', S.transaction.id);
    const read = readData();
    if (read) fd.append('scan_data', read);
    S.busy = true; updateForm();
    generate.classList.add('is-loading');
    status.hidden = false; progress.hidden = false; progress.value = 0; status.textContent = 'Subiendo páginas…';
    try {
      const res = await upload(scoped('/documents/scan'), fd, {
        signal, onProgress: (p) => { progress.value = p; status.textContent = p < 100 ? `Subiendo páginas… ${p} %` : 'Generando el PDF en el servidor…'; },
      });
      for (const w of res.warnings ?? []) toast.warning(w.message);
      showResult(res.item);
    } catch (err) {
      if (err.name === 'AbortError') return;
      // Las páginas se conservan para no repetir el trabajo.
      fail(`${S.transaction?.registered ? 'La operación ya quedó registrada, pero la foto no se pudo archivar: ' : ''}${err.message} Tus páginas siguen aquí: vuelve a intentarlo.`);
    } finally {
      S.busy = false; generate.classList.remove('is-loading'); progress.hidden = true; status.hidden = true; updateForm();
    }
  }

  // ------------------------------------------------------------------ resultado
  async function showResult(doc) {
    const tx = S.transaction;
    S.result = doc ?? { registered: true };
    dropScan(); draftNote.hidden = true; window.scrollTo(0, 0);
    S.pages.forEach((p) => p.url && URL.revokeObjectURL(p.url));
    S.pages = [];
    stopCamera();
    for (const box of [sourceBox, pagesBox, ocrBox, formBox]) box.hidden = true;
    const again = h('button', { class: 'btn btn--secondary', type: 'button', onclick: () => reset() }, 'Escanear otro documento');
    const summary = tx ? h('div', { class: 'alert alert--success', role: 'status' }, icon('circle-check', { size: 18 }),
      h('span', {}, `${TYPES[tx.type] ?? 'Registro'} ${tx.ncf ?? '(sin NCF)'} · ${tx.third_party_name}. ${tx.moved ? `Inventario actualizado: ${tx.moved} ${tx.moved === 1 ? 'artículo' : 'artículos'}. ` : ''}`,
        tx.moved ? h('a', { href: '#/contabilidad/inventario' }, 'Ver el inventario') : null)) : null;
    if (!doc) {
      resultBox.hidden = false;
      resultBox.replaceChildren(h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, 'Registrado'), h('p', {}, 'La foto no se archivó porque Google Drive no está conectado.'))),
        h('div', { class: 'card__body result' }, summary, h('div', { class: 'preview__actions' }, again)));
      return;
    }
    const preview = h('div', { class: 'result__preview' }, h('div', { class: 'skeleton viewer__skeleton' }));
    resultBox.hidden = false;
    resultBox.replaceChildren(
      h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, 'Guardado en el archivo documental'), h('p', {}, `«${doc.original_filename}»: ${doc.pages} ${doc.pages === 1 ? 'página' : 'páginas'}, ${formatBytes(doc.size_bytes)}, ${doc.category_name ? `categoría ${doc.category_name}` : 'sin categoría'}.`))),
      h('div', { class: 'card__body result' }, summary, preview, scanPanel(doc),
        h('div', { class: 'preview__actions' },
          h('a', { class: 'btn btn--primary', href: downloadHref(doc.id), download: '', 'data-export': '' }, icon('download', { size: 18 }), 'Descargar foto (PDF)'),
          h('a', { class: 'btn btn--secondary', href: '#/documentos/archivo' }, 'Ver en el archivo documental'),
          again)));
    try {
      const { blob } = await fetchBlob(scoped(`/documents/${doc.id}/preview`, { page: 1 }));
      const url = URL.createObjectURL(blob);
      preview.replaceChildren(h('img', { class: 'viewer__img', src: url, alt: `Primera página de ${doc.original_filename}` }));
    } catch (err) { preview.replaceChildren(h('p', { class: 'note' }, 'No se pudo cargar la vista previa, pero el documento se guardó.')); }
  }
  function reset() {
    dropScan(); draftNote.hidden = true;
    S.pages.forEach((p) => p.url && URL.revokeObjectURL(p.url)); S.pages = [];
    S.result = null; S.transaction = null;
    name.value = `Escaneo ${today()}`; notes.value = ''; docDate.value = ''; category.value = ''; confirmBox.checked = false;
    renderTx();
    resultBox.hidden = true;
    for (const box of [sourceBox, pagesBox, ocrBox, formBox]) box.hidden = false;
    errorBox.hidden = true; concept.value = ''; S.purchaseClass = null; txType.value = 'purchase'; applyType();
    clearRead();
    renderPages({ save: false });
  }

  applyType();
  renderPages({ save: false });
  restore();
  return () => {
    saver.flush(); saver.stop();
    window.removeEventListener('beforeunload', guard);
    stopCamera();
    S.pages.forEach((p) => p.url && URL.revokeObjectURL(p.url));
  };
});
