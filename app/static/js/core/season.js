// Ambiente de temporada: qué se celebra hoy. Solo cambia la decoración, nunca los datos ni el funcionamiento.
// Para añadir una fecha: una entrada más en SEASONS (la primera que coincida gana).
// Para verla sin esperar al día: /login?ambiente=navidad o /?ambiente=navidad

const FLAG = ['#0B3B8C', '#FFFFFF', '#CE1126'];
const between = (m, a, b) => (d) => d.getMonth() + 1 === m && d.getDate() >= a && d.getDate() <= b;
/** Último domingo del mes (Día de las Madres y de los Padres en República Dominicana). */
const lastSunday = (m) => (d) => d.getMonth() + 1 === m && d.getDay() === 0 && d.getDate() + 7 > new Date(d.getFullYear(), m, 0).getDate();
const newYear = (d) => (d.getMonth() === 11 ? d.getFullYear() + 1 : d.getFullYear());

// fall: qué cae (snow | confetti | stars | hearts | petals) · garland: qué cuelga (lights | flags | hearts | stars)
export const SEASONS = [
  { id: 'navidad', label: 'Navidad', when: between(12, 20, 30), wish: () => 'Felices fiestas.', fall: 'snow', garland: 'lights', hat: true,
    colors: ['#D93A32', '#2E9E5B', '#F2B632', '#3B82D6'] },
  { id: 'ano-nuevo', label: 'Año Nuevo', when: (d) => between(12, 31, 31)(d) || between(1, 1, 1)(d), wish: (d) => `Feliz Año Nuevo ${newYear(d)}.`,
    fall: 'confetti', garland: 'lights', fireworks: true, colors: ['#E9B949', '#F6DD8F', '#A9B6C9', '#5B8FD9'] },
  { id: 'reyes', label: 'Día de Reyes', when: between(1, 5, 6), wish: () => 'Feliz Día de Reyes.', fall: 'stars', garland: 'stars', colors: ['#E9B949', '#F2CE6B', '#7C6BC4'] },
  { id: 'duarte', label: 'Natalicio de Duarte', when: between(1, 26, 26), wish: () => 'Feliz Día de Duarte.', fall: 'confetti', garland: 'flags', colors: FLAG },
  { id: 'amor', label: 'Amor y Amistad', when: between(2, 14, 14), wish: () => 'Feliz Día del Amor y la Amistad.', fall: 'hearts', garland: 'hearts', colors: ['#D6336C', '#F06595', '#E5484D'] },
  { id: 'independencia', label: 'Independencia Nacional', when: between(2, 26, 27), wish: () => 'Feliz Día de la Independencia.', fall: 'confetti', garland: 'flags', fireworks: true, colors: FLAG },
  { id: 'madres', label: 'Día de las Madres', when: lastSunday(5), wish: () => 'Feliz Día de las Madres.', fall: 'petals', garland: 'hearts', colors: ['#F2A7BE', '#E8799B', '#F7CAD7'] },
  { id: 'padres', label: 'Día de los Padres', when: lastSunday(7), wish: () => 'Feliz Día de los Padres.', fall: 'confetti', garland: 'flags', colors: ['#1E5290', '#5B8FD9', '#E9B949'] },
  { id: 'restauracion', label: 'Restauración', when: between(8, 16, 16), wish: () => 'Feliz Día de la Restauración.', fall: 'confetti', garland: 'flags', colors: FLAG },
  { id: 'constitucion', label: 'Día de la Constitución', when: between(11, 6, 6), wish: () => 'Feliz Día de la Constitución.', fall: 'confetti', garland: 'flags', colors: FLAG },
];

/** La temporada de hoy, o null. `key` distingue cada año: quien la quita este año la vuelve a ver el próximo. */
export function currentSeason(now = new Date(), search = globalThis.location?.search ?? '') {
  const asked = new URLSearchParams(search).get('ambiente');
  const found = asked ? SEASONS.find((s) => s.id === asked) : SEASONS.find((s) => s.when(now));
  return found ? { ...found, preview: Boolean(asked), key: `${found.id}-${found.id === 'ano-nuevo' ? newYear(now) : now.getFullYear()}`, wish: found.wish(now) } : null;
}
