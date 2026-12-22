# PHR Consultas — sistema de diseño "Acero y tinta" (v1.6)

## Para quién y para qué
Un contador que lleva la contabilidad de varias empresas dominicanas (RD$, ITBIS, NCF, formatos 606/607/608 de la DGII).
Los datos viven en la computadora de la oficina; se entra desde ahí, desde la red local o por la dirección de Vercel.
Trabaja casi todo el día en el PC y usa el celular sobre todo para escanear comprobantes.
Modo de la interfaz: **operar** (completar tareas). La ambición está en la precisión y la legibilidad de las cifras.

## Idea
La identidad sale de dos piezas reales de la oficina: el **monograma PHR** (azul `#1E5290`) y la **fachada**
(vidrio, acero, letras de metal sobre gris frío). Superficies neutras frías, una sola tinta azul para la acción,
rojo solo para negativos y peligro. Sustituye al sistema «Libro mayor» (papel verde) de la v1.2–1.5.

## Marca
- Monograma vectorizado del logotipo oficial: `app/templates/_logo.svg` (toma `currentColor`), `app/static/images/logo.svg`
  (azul), `logo-white.svg`, y para la web `logo.png` / `logo.webp` (1024 px, fondo transparente).
- Ícono de la app y favicon: monograma blanco sobre el cuadro azul (`favicon.svg`, `icon-*.png`).
- En la interfaz, `.brand-mark` es el monograma blanco sobre `--primary-solid`; sobre la foto, `.brand-mark--glass`.

## Color (tokens en `app/static/css/tokens.css`)
| Nombre | Claro (día) | Oscuro (noche) | Uso |
|---|---|---|---|
| Fondo | `#F3F5F8` | `#0A0F18` | fondo |
| Hoja | `#FFFFFF` | `#111826` | paneles, campos |
| Regla | `#CDD5E0` / `#E1E6ED` | `#2A3449` / `#1E273A` | bordes y divisiones |
| Tinta | `#14233C` | `#E6EBF4` | texto |
| Azul PHR | `#1E5290` | `#8FB2E8` (sólido `#2F67B8`) | acciones, enlaces, selección, regla de marca |
| Rojo | `#B3261E` | `#F08A80` | negativos y peligro |

Todos los pares de texto/fondo cumplen WCAG AA (texto atenuado 5.0:1 en el peor caso; azul sobre blanco 7.9:1).
El color nunca es la única señal: los negativos llevan siempre el signo «−» y los estados llevan texto e icono.

## Tipografía
- **Source Serif 4** (variable, eje óptico): títulos de página y **cifras de dinero** importantes (indicadores, totales,
  estados financieros). Es la voz del informe impreso.
- **IBM Plex Sans** (variable): toda la interfaz operativa. Sus dígitos son tabulares por diseño: las columnas de
  importes se alinean solas.
- Ambas van incluidas en `app/static/fonts/` (licencia OFL): no se necesita Internet.
- Escala: 12 · 13 · 14.5 (base) · 16 · 19 · 24 · 30 px. Sin mayúsculas sostenidas en etiquetas ni cabeceras.

## Forma y estructura
- El radio crece con la jerarquía: controles 5–7 px, paneles 10 px, diálogos 14 px.
- Elevación con reglas, no con sombras; solo diálogos, menús y avisos flotantes llevan sombra.
- **Indicadores del dashboard**: una sola hoja con ocho casillas separadas por reglas y la regla azul de la marca.
- **Tablas**: columnas contables; importes a la derecha; negativos en rojo.
- **Estados financieros**: regla simple sobre el total y **doble regla** debajo, como en contabilidad.
- **Inicio de sesión**: pantalla partida. Una mitad es la foto de la fachada (WebP 960/1600 con respaldo JPG) con la
  marca arriba y la frase en la franja inferior libre (el letrero queda limpio); la otra mitad, el formulario. En el celular
  la foto es una franja arriba, solo con la marca.
- **Formularios largos** (compras, gastos, ventas): secciones con título en versalitas pequeñas
  (Comprobante · Montos · Formato 606/607 · Retenciones · Otros impuestos).

## Movimiento
- Un único momento orquestado: al llegar al dashboard las cifras cuentan y los gráficos se trazan (una vez).
- En el inicio de sesión, la foto se asienta (aparece con un leve acercamiento inverso) y la frase sube.
- El resto del movimiento solo responde a acciones (abrir diálogos, menús, cajón lateral, avisos).
- Cambio de sección: la vista anterior se desvanece y la nueva se asienta con un leve ascenso (View Transitions; sin
  soporte, solo la entrada). El menú lateral y el encabezado no se mueven.
- Menú lateral: los grupos se despliegan deslizándose, la regla azul de la sección activa se desliza de una entrada a
  otra y, contraído, los textos se desvanecen en su sitio. El título emergente aparece tras una pausa breve, deslizándose.
- Todo se desactiva si el sistema pide reducir el movimiento.

## Ambiente de temporada
- Es la única excepción al movimiento sobrio, y solo en fechas señaladas (`js/core/season.js`). Una capa por encima, sin recibir clics ni
  ocupar sitio (`js/core/fall.js`, `components/ambience.js`, `css/ambience.css`): guirnalda, detalle en el logo y lo que cae.
- El lugar para lucirse es el inicio de sesión. Dentro de la app dura 12 s como mucho, cesa con la primera acción y la guirnalda se recoge
  al bajar: nunca tapa cifras. Siempre se puede quitar, no se imprime y respeta «reducir movimiento».
- No cambia los colores de la interfaz: el rojo y el verde navideños viven solo en los adornos.

## Comportamientos de la interfaz
- `Ctrl K` o `/`: buscar secciones y acciones (las visitadas hace poco aparecen primero).
- `?`: atajos · `g` + letra: ir a una sección · `n`: nuevo registro · `Ctrl Enter`: guardar un formulario.
- Campos de importe: debajo se repite la cifra formateada (RD$) para detectar un cero de más.
- Sin conexión: franja visible con texto y botón de reintento; aviso al recuperarla.
- RNC/cédula: al escribir uno conocido se completa el nombre desde el directorio de contribuyentes; al escribir el
  nombre se sugieren contribuyentes y se completa su RNC.
- Celular: barra inferior (Inicio, Escanear, Ventas, Archivo, Más).
- Preferencias del usuario: tema (sistema, claro, oscuro) y filas cómodas o compactas.
- Listas desplegables propias (`js/components/select.js`) en lugar de las del navegador: mismo aspecto en todos los
  sistemas, opción elegida marcada, teclado completo, y buscador cuando hay más de 10 opciones. El `<select>` original
  sigue oculto debajo, así que formularios, validación y eventos funcionan igual.
