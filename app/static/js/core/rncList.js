// Lee el listado de RNC de la DGII (DGII_RNC.zip o .txt) en el navegador y lo entrega por partes. El archivo completo
// no cabe en una petición de Vercel; así se importa igual en la nube que en el servidor local.
const ZIP = 0x04034b50;
const CENTRAL = 0x02014b50;
const END = 0x06054b50;

/** Flujo de bytes del primer .txt/.csv del ZIP (sin cargarlo descomprimido en memoria). */
async function zipEntry(file) {
  const tail = new DataView(await file.slice(Math.max(0, file.size - 65_557)).arrayBuffer());
  let end = tail.byteLength - 22;
  while (end >= 0 && tail.getUint32(end, true) !== END) end -= 1;
  if (end < 0) throw new Error('El archivo ZIP está dañado.');
  const size = tail.getUint32(end + 12, true); const start = tail.getUint32(end + 16, true);
  const dir = new DataView(await file.slice(start, start + size).arrayBuffer());
  for (let p = 0; p + 46 <= dir.byteLength && dir.getUint32(p, true) === CENTRAL;) {
    const nameLength = dir.getUint16(p + 28, true);
    const name = new TextDecoder('latin1').decode(new Uint8Array(dir.buffer, p + 46, nameLength));
    if (/\.(txt|csv)$/i.test(name)) {
      const method = dir.getUint16(p + 10, true); const packed = dir.getUint32(p + 20, true); const at = dir.getUint32(p + 42, true);
      const local = new DataView(await file.slice(at, at + 30).arrayBuffer());
      if (local.getUint32(0, true) !== ZIP) throw new Error('El archivo ZIP está dañado.');
      const data = at + 30 + local.getUint16(26, true) + local.getUint16(28, true);
      const stream = file.slice(data, data + packed).stream();
      if (method === 0) return stream;
      if (method !== 8 || typeof DecompressionStream === 'undefined') throw new Error('Este navegador no puede abrir el ZIP: descomprímelo y sube el .txt.');
      return stream.pipeThrough(new DecompressionStream('deflate-raw'));
    }
    p += 46 + nameLength + dir.getUint16(p + 30, true) + dir.getUint16(p + 32, true);
  }
  throw new Error('El ZIP no contiene el archivo de texto del listado de RNC.');
}

/** Recorre el listado y llama `send(lote, fracción)` con lotes de [rnc, nombre]. Devuelve cuántos contribuyentes leyó. */
export async function eachBatch(file, send, { size = 5000 } = {}) {
  const head = new DataView(await file.slice(0, 4).arrayBuffer());
  const zipped = head.byteLength === 4 && head.getUint32(0, true) === ZIP;
  let read = 0;
  const counter = new TransformStream({ transform(chunk, c) { read += chunk.byteLength; c.enqueue(chunk); } });
  const stream = (zipped ? await zipEntry(file) : file.stream()).pipeThrough(counter).pipeThrough(new TextDecoderStream('windows-1252'));
  const expected = zipped ? file.size * 4.5 : file.size;      // en el ZIP el avance es aproximado
  const reader = stream.getReader();
  let rest = ''; let batch = []; let total = 0;
  const flush = async () => { if (batch.length) { const rows = batch; batch = []; total += rows.length; await send(rows, Math.min(0.99, read / expected)); } };
  for (;;) {
    const { done, value } = await reader.read();
    const lines = ((done ? `${rest}\n` : rest + value)).split('\n');
    rest = done ? '' : lines.pop();
    for (const line of lines) {
      const parts = line.split('|');
      if (parts.length < 2) continue;
      const rnc = parts[0].replace(/[\s-]/g, ''); const name = (parts[1].trim() || (parts[2] ?? '').trim()).replace(/\s+/g, ' ');
      if (!/^\d{8,11}$/.test(rnc) || !name) continue;
      batch.push([rnc, name.slice(0, 250)]);
      if (batch.length >= size) await flush();
    }
    if (done) break;
  }
  await flush();
  return total;
}
