// PHR Consultas — pasarela de Vercel (v1.6).
//
// Vercel NO guarda ningún dato: no hay base de datos ni archivos aquí. Esta función recibe al visitante con HTTPS
// y reenvía cada petición, tal cual, a la PC de la oficina (por el túnel de Tailscale Funnel), donde viven la
// aplicación y la base de datos. La respuesta de la PC vuelve al navegador sin guardarse.
//
// Variables del proyecto en Vercel (Settings → Environment Variables):
//   PHR_ORIGIN          https://mi-pc.tail1234.ts.net   (la dirección del túnel; la da windows\phr.ps1 pasarela)
//   PHR_GATEWAY_SECRET  la misma clave que GATEWAY_SECRET en el .env de la PC (mín. 32 caracteres)

export const config = { matcher: '/:path*' };

// Cabeceras que no deben reenviarse (de conexión) o que solo la pasarela puede poner.
const DROP = ['connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer',
  'transfer-encoding', 'upgrade', 'host', 'x-phr-gateway', 'x-phr-client-ip', 'x-phr-forwarded-host'];
const TIMEOUT_MS = 25000;

function page(status, title, text) {
  const html = `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · PHR Consultas</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#F3F6FA;color:#14233C;font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:34rem;padding:2.5rem 2rem;text-align:left}h1{font-size:1.5rem;margin:0 0 .75rem;color:#1E5290}p{margin:0 0 1rem;color:#3B4A63}
button{font:inherit;font-weight:600;color:#fff;background:#1E5290;border:0;border-radius:8px;padding:.7rem 1.2rem;cursor:pointer}
@media (prefers-color-scheme:dark){body{background:#0B111C;color:#E6EBF4}h1{color:#9FBCEB}p{color:#A9B5C9}button{background:#2F67B8}}
</style></head><body><main><h1>${title}</h1><p>${text}</p><button onclick="location.reload()">Reintentar</button></main></body></html>`;
  return new Response(html, { status, headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-robots-tag': 'noindex' } });
}

const offline = () => page(503, 'La oficina no responde',
  'PHR Consultas guarda los datos en la computadora de la oficina, y ahora no está disponible. Verifica que esté encendida, con Internet y con PHR Consultas en marcha, y vuelve a intentarlo.');

export default async function middleware(request) {
  const origin = (process.env.PHR_ORIGIN || '').replace(/\/+$/, '');
  const secret = process.env.PHR_GATEWAY_SECRET || '';
  if (!origin.startsWith('https://') || secret.length < 32) {
    return page(503, 'Falta configurar la pasarela', 'Define PHR_ORIGIN y PHR_GATEWAY_SECRET en el proyecto de Vercel (ver docs/pasarela-vercel.md).');
  }

  const url = new URL(request.url);
  const target = origin + url.pathname + url.search;
  const headers = new Headers(request.headers);
  for (const name of DROP) headers.delete(name);
  for (const name of [...headers.keys()]) if (name.startsWith('x-vercel-')) headers.delete(name);
  const clientIp = request.headers.get('x-real-ip') || (request.headers.get('x-forwarded-for') || '').split(',')[0].trim();
  headers.set('x-phr-gateway', secret);
  headers.set('x-phr-forwarded-host', url.host);
  if (clientIp) headers.set('x-phr-client-ip', clientIp);

  const init = { method: request.method, headers, redirect: 'manual', signal: AbortSignal.timeout(TIMEOUT_MS) };
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    init.body = request.body;
    init.duplex = 'half';
  }

  let upstream;
  try {
    upstream = await fetch(target, init);
  } catch {
    return offline();
  }
  const wantsPage = (request.headers.get('accept') || '').includes('text/html');
  if (wantsPage && upstream.status >= 502 && upstream.status <= 504) return offline();

  const out = new Headers(upstream.headers);
  const location = out.get('location');
  if (location && location.startsWith(origin)) out.set('location', url.origin + location.slice(origin.length));
  out.delete('content-encoding');   // el cuerpo ya llega descomprimido a fetch; Vercel vuelve a comprimir
  out.delete('content-length');
  out.set('x-robots-tag', 'noindex');
  return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: out });
}
