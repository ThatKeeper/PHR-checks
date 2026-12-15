import { h } from '../core/dom.js';
import { LIMITS, mb } from '../core/limits.js';
import { icon } from '../core/icons.js';
import { api, upload, fetchBlob } from '../core/api.js';
import { scoped } from '../core/scope.js';
import { state } from '../core/state.js';
import { formatBytes } from '../core/format.js';
import { fileToJpeg, frameToJpeg, rotate, crop } from '../core/imaging.js';
import { pageHeader } from '../components/page.js';
import { withClient } from '../components/guard.js';
import { toast } from '../components/toast.js';
import { confirmDialog } from '../components/dialog.js';
import { pickTransaction } from '../components/pickTransaction.js';
import { loadCategories, downloadHref } from '../components/docPreview.js';
import { recognize, base64ToBlob } from '../core/ocr.js';
import { downloadPost } from '../core/download.js';
import { money } from '../core/format.js';

const MAX_PAGES = LIMITS.scanPages;
const today = () => new Date().toISOString().slice(0, 10);
let seq = 0;

export const scannerPage = withClient((view, { signal }) => {
  const S = { pages: [], stream: null, facing: 'environment', transaction: null, busy: false, result: null, ocr: null, canUpload: true };

  // ------------------------------------------------------------------ contenedores persistentes
  const sourceBox = h('section', { class: 'card', 'aria-labelledby': 'src-title' });
  const cameraBox = h('section', { class: 'card camera', hidden: true, 'aria-label': 'Cámara' });
  const pagesBox = h('section', { class: 'card', 'aria-labelledby': 'pg-title' });
  const ocrBox = h('section', { class: 'card', 'aria-labelledby': 'ocr-title' });
  const formBox = h('section', { class: 'card', 'aria-labelledby': 'fm-title', 'data-write': '' });
  const driveNotice = h('div', { hidden: true });
  const resultBox = h('section', { class: 'card', hidden: true, 'aria-label': 'Resultado' });
  const stack = h('div', { class: 'stack' }, driveNotice, sourceBox, cameraBox, pagesBox, ocrBox, formBox, resultBox);
  view.append(pageHeader('Escáner', 'Captura o importa páginas, lee sus datos automáticamente, descárgalos en el formato que quieras y guarda el PDF en Google Drive.'), stack);

  // Los archivos se guardan en Google Drive: sin Drive se puede leer y descargar, pero no guardar el PDF.
  api('/documents/storage', { signal }).then((st) => {
    S.canUpload = st.can_upload;
    driveNotice.hidden = st.can_upload;
    driveNotice.replaceChildren(st.can_upload ? '' : h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }),
      h('span', {}, 'Google Drive no está conectado: puedes leer los datos y descargarlos, pero el PDF no se puede guardar hasta que el propietario lo conecte en Configuración → Google Drive.')));
    updateForm();
  }).catch(() => {});

  const guard = (e) => { if (S.pages.length && !S.result) { e.preventDefault(); e.returnValue = ''; } };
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
    h('button', { class: 'btn btn--ghost', type: 'button', onclick: stopCamera }, 'Cerrar cámara')));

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
    try { addImage(await frameToJpeg(video), `Captura ${S.pages.length + 1}`); toast.success(`Página ${S.pages.length} capturada.`); } catch (err) { toast.error(err.message); }
  }

  // ------------------------------------------------------------------ páginas
  function addImage(blob, name) { S.pages.push({ id: ++seq, kind: 'image', blob, url: URL.createObjectURL(blob), name }); renderPages(); }

  async function addFiles(files) {
    sourceMessage(null);
    for (const file of files) {
      if (S.pages.length >= MAX_PAGES) { toast.error(`Máximo ${MAX_PAGES} páginas por escaneo. Se omitieron los archivos restantes.`); break; }
      const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
      if (isPdf) { S.pages.push({ id: ++seq, kind: 'pdf', file, name: file.name }); continue; }
      try { addImage(await fileToJpeg(file), file.name); } catch (err) { toast.error(`«${file.name}»: ${err.message}`); }
    }
    renderPages();
  }

  function renderPages() {
    const n = S.pages.length;
    const list = n ? h('ol', { class: 'thumbs' }, S.pages.map((p, i) => h('li', { class: 'thumb' },
      p.kind === 'image' ? h('img', { class: 'thumb__img', src: p.url, alt: `Página ${i + 1}` })
        : h('div', { class: 'thumb__pdf' }, icon('file-text', { size: 32 }), h('span', {}, p.name), h('small', {}, `PDF · ${formatBytes(p.file.size)}`)),
      h('span', { class: 'thumb__n' }, `Página ${i + 1}`),
      h('div', { class: 'thumb__tools', role: 'group', 'aria-label': `Acciones de la página ${i + 1}` },
        p.kind === 'image' ? [
          tool('rotate-ccw', 'Girar a la izquierda', () => mutate(p, () => rotate(p.blob, -90))),
          tool('rotate-cw', 'Girar a la derecha', () => mutate(p, () => rotate(p.blob, 90))),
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
      const blob = await op();
      URL.revokeObjectURL(page.url);
      page.blob = blob; page.url = URL.createObjectURL(blob);
      renderPages();
    } catch (err) { toast.error(err.message); }
  }
  function move(i, delta) { const j = i + delta; if (j < 0 || j >= S.pages.length) return; [S.pages[i], S.pages[j]] = [S.pages[j], S.pages[i]]; renderPages(); }
  function removePage(p) { if (p.url) URL.revokeObjectURL(p.url); S.pages = S.pages.filter((x) => x !== p); renderPages(); }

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
      await mutate(page, () => crop(page.blob, { left: m.left / 100, top: m.top / 100, right: m.right / 100, bottom: m.bottom / 100 }));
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
    ['name', 'Emisor', 'text', true], ['rnc', 'RNC o cédula', 'text'], ['ncf', 'NCF', 'text'], ['date', 'Fecha', 'date'],
    ['subtotal', 'Subtotal', 'money'], ['itbis', 'ITBIS', 'money'], ['tip', 'Propina legal', 'money'], ['total', 'Total', 'money'],
  ];
  const FORMATS = [['pdf', 'PDF'], ['docx', 'Word (.docx)'], ['xlsx', 'Excel (.xlsx)'], ['csv', 'CSV'], ['json', 'JSON'], ['txt', 'Texto (.txt)']];
  const ocrInputs = {};
  const ocrText = h('textarea', { class: 'input input--area ocr__text', id: 'ocr-text', rows: 8, spellcheck: 'false' });
  const ocrProgress = h('progress', { max: '100', value: '0', hidden: true });
  const ocrStatus = h('p', { class: 'form__status', 'aria-live': 'polite', hidden: true });
  const ocrWarnings = h('div', { class: 'stack stack--tight' });
  const ocrResult = h('div', { class: 'form-grid ocr', hidden: true });
  const readBtn = h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-ocr', disabled: true, onclick: readPages }, icon('scan-line', { size: 18 }), 'Leer datos automáticamente');
  const formatSel = h('select', { class: 'select', id: 'ocr-format', 'aria-label': 'Formato del archivo' }, FORMATS.map(([v, l]) => h('option', { value: v }, l)));
  const txType = h('select', { class: 'select', id: 'ocr-type', 'aria-label': 'Registrar como' },
    h('option', { value: 'expense' }, 'Gasto'), h('option', { value: 'purchase' }, 'Compra'));
  const registerBtn = h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-register', onclick: registerTx }, icon('plus', { size: 18 }), 'Registrar');

  for (const [key, label, type, wide] of OCR_FIELDS) {
    const input = h('input', { class: 'input', id: `ocr-${key}`, type: type === 'date' ? 'date' : 'text', inputmode: type === 'money' ? 'decimal' : undefined, autocomplete: 'off' });
    const badge = h('span', { class: 'badge', hidden: true });
    ocrInputs[key] = { input, badge, type };
    ocrResult.append(h('div', { class: `field ${wide ? 'field--wide' : ''}` },
      h('label', { class: 'field__label', for: `ocr-${key}` }, label, ' ', badge), input));
  }
  ocrResult.append(
    h('div', { class: 'field field--wide' }, ocrWarnings),
    h('details', { class: 'field field--wide reference' }, h('summary', {}, 'Texto reconocido (puedes corregirlo y volver a analizar)'), ocrText,
      h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: () => analyze(ocrText.value).catch((e) => toast.error(e.message)) }, 'Volver a analizar')),
    h('div', { class: 'field field--wide ocr__actions' },
      h('div', { class: 'ocr__group' }, h('span', { class: 'field__label' }, 'Descargar los datos'),
        h('div', { class: 'toolbar' }, formatSel, h('button', { class: 'btn btn--secondary', type: 'button', onclick: downloadData }, icon('download', { size: 18 }), 'Descargar'))),
      h('div', { class: 'ocr__group', 'data-write': '' }, h('span', { class: 'field__label' }, 'Registrar en la contabilidad'),
        h('div', { class: 'toolbar' }, txType, registerBtn))));

  ocrBox.replaceChildren(
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'ocr-title' }, '3. Lee los datos (opcional)'),
      h('p', {}, 'El texto se reconoce en este equipo; se detectan emisor, RNC, NCF, fecha y montos para descargarlos o registrarlos como gasto o compra.'))),
    h('div', { class: 'card__body stack' }, h('div', { class: 'toolbar' }, readBtn), ocrStatus, ocrProgress, ocrResult));

  function setOcrStatus(text, pct = null) {
    ocrStatus.hidden = !text; ocrStatus.textContent = text ?? '';
    ocrProgress.hidden = pct === null; if (pct !== null) ocrProgress.value = pct;
  }

  async function readPages() {
    if (!S.pages.length) return;
    readBtn.disabled = true; readBtn.classList.add('is-loading');
    const texts = [];
    try {
      let n = 0;
      const total = S.pages.length;
      for (const p of S.pages) {
        n += 1;
        const images = [];
        if (p.kind === 'image') images.push(p.blob);
        else {
          setOcrStatus(`Abriendo «${p.name}»…`, 0);
          const fd = new FormData(); fd.append('file', p.file, p.file.name);
          const res = await upload(scoped('/scanner/pdf-text'), fd, { signal });
          for (const page of res.pages) { if (page.text) texts.push(page.text); else images.push(base64ToBlob(page.image)); }
        }
        for (const img of images) {
          texts.push(await recognize(img, (fraction, stage) => setOcrStatus(`${stage}: página ${n} de ${total}… ${Math.round(fraction * 100)} %`, Math.round(fraction * 100))));
        }
      }
      ocrText.value = texts.join('\n\n----- página siguiente -----\n\n').trim();
      if (!ocrText.value) { toast.warning('No se reconoció texto. Prueba con una foto más nítida y bien iluminada.'); return; }
      await analyze(ocrText.value);
    } catch (err) {
      if (err.name !== 'AbortError') toast.error(err.message);
    } finally {
      readBtn.disabled = !S.pages.length; readBtn.classList.remove('is-loading'); setOcrStatus(null);
    }
  }

  async function analyze(text) {
    if (!text.trim()) return;
    const res = await api(scoped('/scanner/extract'), { method: 'POST', body: { text: text.slice(0, 100000) }, signal });
    S.ocr = res;
    for (const [key, , type] of OCR_FIELDS) {
      const f = res.fields[key] ?? { value: null, confidence: 'none' };
      const { input, badge } = ocrInputs[key];
      input.value = f.value ?? '';
      const [label, cls] = CONF[f.confidence] ?? CONF.none;
      badge.hidden = false; badge.className = `badge ${cls}`; badge.textContent = label;
      badge.title = f.source ? `Leído de: ${f.source}` : '';
      if (type === 'money' && f.value) input.title = money(f.value);
    }
    ocrWarnings.replaceChildren(...res.warnings.map((w) => h('div', { class: 'alert alert--warning', role: 'note' }, icon('triangle-alert', { size: 18 }), h('span', {}, w))));
    ocrResult.hidden = false;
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

  const apiMessage = (err) => (err.details?.length ? err.details.map((d) => d.message).join(' ') : err.message);

  async function downloadData() {
    try {
      await downloadPost(scoped('/scanner/export'), { format: formatSel.value, filename: name.value.trim() || 'Documento escaneado', fields: ocrValues(), text: ocrText.value.slice(0, 100000) });
    } catch (err) { toast.error(apiMessage(err)); }
  }

  async function registerTx() {
    const v = ocrValues();
    if (!v.name || !v.date || !v.subtotal) { toast.error('Para registrar hacen falta emisor, fecha y subtotal.'); return; }
    const type = txType.value;
    const body = {
      type, transaction_date: v.date, ncf: v.ncf, third_party_name: v.name, third_party_rnc: v.rnc,
      purchase_class: type === 'purchase' ? '09' : '02', legal_tip: v.tip || '0.00',
      ...(Number(v.itbis || 0) > 0 ? { taxable_amount: v.subtotal, itbis_treatment: 'manual', itbis_amount: v.itbis }
        : { taxable_amount: '0.00', itbis_treatment: 'exempt', exempt_amount: v.subtotal }),
      notes: 'Registrado desde el escáner (lectura automática). Revisa forma de pago y retenciones.',
    };
    registerBtn.disabled = true;
    try {
      const res = await api(scoped('/transactions'), { method: 'POST', body });
      for (const w of res.warnings ?? []) toast.warning(w.message);
      S.transaction = { id: res.item.id, ncf: res.item.ncf, third_party_name: res.item.third_party_name };
      renderTx();
      toast.success(`${type === 'purchase' ? 'Compra registrada' : 'Gasto registrado'}. Completa la forma de pago en ${type === 'purchase' ? 'Compras' : 'Gastos'}; el PDF quedará vinculado.`);
    } catch (err) { toast.error(apiMessage(err)); } finally { registerBtn.disabled = false; }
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
  const generate = h('button', { class: 'btn btn--primary', type: 'button', id: 'btn-generate', disabled: true, onclick: generatePdf }, 'Generar PDF');
  const labelled = (id, text, control, wide = false) => h('div', { class: `field ${wide ? 'field--wide' : ''}` }, h('label', { class: 'field__label', for: id }, text), control);

  loadCategories().then((cats) => category.append(...cats.map((c) => h('option', { value: c.id }, c.name)))).catch(() => {});
  confirmBox.addEventListener('change', updateForm);

  formBox.replaceChildren(
    h('div', { class: 'card__header' }, h('div', {}, h('h2', { id: 'fm-title' }, '4. Clasifica y guarda'), h('p', {}, 'El PDF se genera en el servidor y se guarda en Google Drive, en la carpeta del cliente.'))),
    h('div', { class: 'card__body form' },
      h('div', { class: 'client-banner' }, icon('users', { size: 18 }), h('span', {}, 'Se guardará en: ', h('strong', {}, clientName()))),
      h('div', { class: 'form-grid' },
        labelled('scan-name', 'Nombre del documento', name, true), labelled('scan-category', 'Categoría', category), labelled('scan-date', 'Fecha del documento', docDate),
        labelled('scan-notes', 'Notas', notes, true),
        h('div', { class: 'field field--wide' }, h('span', { class: 'field__label' }, 'Transacción vinculada (opcional)'),
          h('div', { class: 'chip-row' }, txChip, h('button', { class: 'btn btn--secondary btn--sm', type: 'button', onclick: pickTx }, 'Vincular transacción'),
            h('button', { class: 'btn btn--ghost btn--sm', type: 'button', id: 'tx-clear', hidden: true, onclick: () => { S.transaction = null; renderTx(); } }, 'Quitar')))),
      h('label', { class: 'check check--block' }, confirmBox, h('span', {}, `Confirmo que estas páginas pertenecen a «${clientName()}».`)),
      status, progress, errorBox, h('div', { class: 'toolbar' }, generate)));

  async function pickTx() { const tx = await pickTransaction(); if (tx) { S.transaction = tx; renderTx(); } }
  function renderTx() {
    const t = S.transaction;
    txChip.hidden = !t;
    txChip.textContent = t ? `${t.ncf ?? '(sin NCF)'} · ${t.third_party_name}` : '';
    formBox.querySelector('#tx-clear').hidden = !t;
  }
  function updateForm() {
    generate.disabled = S.busy || !S.pages.length || !confirmBox.checked || !S.canUpload;
    readBtn.disabled = !S.pages.length;
  }

  async function generatePdf() {
    errorBox.hidden = true;
    const fd = new FormData();
    S.pages.forEach((p, i) => (p.kind === 'image' ? fd.append('pages', p.blob, `pagina-${i + 1}.jpg`) : fd.append('pages', p.file, p.file.name)));
    if (name.value.trim()) fd.append('name', name.value.trim());
    if (category.value) fd.append('category_id', category.value);
    if (docDate.value) fd.append('document_date', docDate.value);
    if (notes.value.trim()) fd.append('notes', notes.value.trim());
    if (S.transaction) fd.append('transaction_id', S.transaction.id);
    // El servidor rechaza peticiones más grandes que su límite (en Vercel, ~4.5 MB): se avisa antes de subir.
    const total = S.pages.reduce((sum, p) => sum + (p.kind === 'image' ? p.blob.size : p.file.size), 0);
    if (total > LIMITS.request - 64 * 1024) {
      toast.error(`Las páginas suman ${mb(total)} y el servidor acepta hasta ${mb(LIMITS.request)} por escaneo. Guarda este documento en dos partes (quita algunas páginas y escanéalas después).`);
      return;
    }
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
      errorBox.replaceChildren(icon('circle-alert', { size: 18 }), h('span', {}, `${err.message} Tus páginas siguen aquí: corrige el problema y vuelve a intentarlo.`));
      errorBox.hidden = false;
    } finally {
      S.busy = false; generate.classList.remove('is-loading'); progress.hidden = true; status.hidden = true; updateForm();
    }
  }

  // ------------------------------------------------------------------ resultado
  async function showResult(doc) {
    S.result = doc;
    S.pages.forEach((p) => p.url && URL.revokeObjectURL(p.url));
    S.pages = [];
    stopCamera();
    for (const box of [sourceBox, pagesBox, ocrBox, formBox]) box.hidden = true;
    const preview = h('div', { class: 'result__preview' }, h('div', { class: 'skeleton viewer__skeleton' }));
    resultBox.hidden = false;
    resultBox.replaceChildren(
      h('div', { class: 'card__header' }, h('div', {}, h('h2', {}, 'PDF generado'), h('p', {}, `«${doc.original_filename}»: ${doc.pages} ${doc.pages === 1 ? 'página' : 'páginas'}, ${formatBytes(doc.size_bytes)}, ${doc.category_name ? `categoría ${doc.category_name}` : 'sin categoría'}.`))),
      h('div', { class: 'card__body result' }, preview,
        h('div', { class: 'preview__actions' },
          h('a', { class: 'btn btn--primary', href: downloadHref(doc.id), download: '' }, icon('download', { size: 18 }), 'Descargar'),
          h('a', { class: 'btn btn--secondary', href: '#/documentos/archivo' }, 'Abrir en documentos'),
          h('button', { class: 'btn btn--secondary', type: 'button', onclick: reset }, 'Escanear otro documento'))));
    try {
      const { blob } = await fetchBlob(scoped(`/documents/${doc.id}/preview`, { page: 1 }));
      const url = URL.createObjectURL(blob);
      preview.replaceChildren(h('img', { class: 'viewer__img', src: url, alt: `Primera página de ${doc.original_filename}` }));
    } catch (err) { preview.replaceChildren(h('p', { class: 'note' }, 'No se pudo cargar la vista previa, pero el documento se guardó.')); }
  }
  function reset() {
    S.result = null; S.transaction = null;
    name.value = `Escaneo ${today()}`; notes.value = ''; docDate.value = ''; category.value = ''; confirmBox.checked = false;
    renderTx();
    resultBox.hidden = true;
    for (const box of [sourceBox, pagesBox, ocrBox, formBox]) box.hidden = false;
    S.ocr = null; ocrResult.hidden = true; ocrText.value = ''; ocrWarnings.replaceChildren();
    renderPages();
  }

  renderPages();
  return () => {
    window.removeEventListener('beforeunload', guard);
    stopCamera();
    S.pages.forEach((p) => p.url && URL.revokeObjectURL(p.url));
  };
});
