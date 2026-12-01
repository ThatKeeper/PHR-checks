let dateTime;
try {
  dateTime = new Intl.DateTimeFormat('es-DO', { dateStyle: 'medium', timeStyle: 'short' });
} catch {
  dateTime = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' });
}
export const formatDateTime = (iso) => (iso ? dateTime.format(new Date(iso)) : '—');

// Solo PRESENTACIÓN: los importes llegan calculados del servidor como texto decimal.
const moneyFmt = new Intl.NumberFormat('es-DO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export function money(value) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  return `${n < 0 ? '−' : ''}RD$ ${moneyFmt.format(Math.abs(n))}`; // el signo se escribe: no depende del color
}
export const plain = (value, digits = 2) =>
  value === null || value === undefined || value === '' ? '—'
    : new Intl.NumberFormat('es-DO', { minimumFractionDigits: 0, maximumFractionDigits: digits }).format(Number(value));

// 'AAAA-MM-DD' → 'DD/MM/AAAA' sin pasar por Date (evita desfases de zona horaria).
export const formatDate = (iso) => (iso ? iso.split('-').reverse().join('/') : '—');

export function formatBytes(n) {
  if (n === null || n === undefined) return '—';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
