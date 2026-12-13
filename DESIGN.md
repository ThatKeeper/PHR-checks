# PHR Contable — sistema de diseño "Libro mayor" (v1.4)

## Para quién y para qué
Un contador que lleva la contabilidad de varias empresas dominicanas (RD$, ITBIS, NCF, formatos 606/607 de la DGII),
en su propio servidor local. Trabaja casi todo el día en el PC y usa el celular sobre todo para escanear comprobantes.
Modo de la interfaz: **operar** (completar tareas). Por eso la ambición está en la precisión y la legibilidad de las
cifras, no en la decoración.

## Idea
El mundo visual de la papelería contable, llevado a una herramienta moderna:
papel verde de libro mayor, reglas verdes, tinta azul-negra y **tinta roja para los negativos** ("números rojos").

## Color (tokens en `app/static/css/tokens.css`)
| Nombre | Claro (papel) | Oscuro (noche) | Uso |
|---|---|---|---|
| Papel | `#EEF2EC` | `#0A0E16` (negro azulado) | fondo |
| Hoja | `#FBFCFA` | `#111724` | paneles, campos |
| Regla | `#C9D6CB` / `#DDE6DE` | `#2A3348` / `#1E2638` | bordes y divisiones |
| Tinta | `#18221D` | `#E6EAF3` | texto |
| Tinta azul | `#1F3D8C` | `#9DB4F2` | acciones, enlaces, selección |
| Tinta roja | `#B3261E` | `#F08A80` | negativos, peligro, margen del papel |

Todos los pares de texto/fondo cumplen WCAG AA (mínimo 4.6:1). El color nunca es la única señal:
los negativos llevan siempre el signo «−» y los estados llevan texto e icono.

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
- **Indicadores del dashboard**: una sola hoja con ocho casillas separadas por reglas y el margen rojo del papel.
- **Tablas**: columnas de libro mayor; importes a la derecha; negativos en tinta roja.
- **Estados financieros**: regla simple sobre el total y **doble regla** debajo, como en contabilidad.
- **Inicio de sesión**: el texto se asienta sobre las reglas reales de una hoja rayada con doble margen rojo.

## Movimiento
- Un único momento orquestado: al llegar al dashboard las cifras cuentan y los gráficos se trazan (una vez).
- En el inicio de sesión, los renglones se "escriben" de izquierda a derecha.
- El resto del movimiento solo responde a acciones (abrir diálogos, menús, cajón lateral, avisos).
- Cambio de sección: la vista anterior se desvanece y la nueva se asienta con un leve ascenso (View Transitions; sin
  soporte, solo la entrada). El menú lateral y el encabezado no se mueven.
- Menú lateral: los grupos se despliegan deslizándose, la regla azul de la sección activa se desliza de una entrada a
  otra y, contraído, los textos se desvanecen en su sitio. El título emergente aparece tras una pausa breve, deslizándose.
- Todo se desactiva si el sistema pide reducir el movimiento.

## Comportamientos de la interfaz
- `Ctrl K` o `/`: buscar secciones y acciones (las visitadas hace poco aparecen primero).
- `?`: atajos · `g` + letra: ir a una sección · `n`: nuevo registro · `Ctrl Enter`: guardar un formulario.
- Campos de importe: debajo se repite la cifra formateada (RD$) para detectar un cero de más.
- Sin conexión: franja visible con texto y botón de reintento; aviso al recuperarla.
- Celular: barra inferior (Inicio, Escanear, Ventas, Archivo, Más).
- Preferencias del usuario: tema (sistema, claro, oscuro) y filas cómodas o compactas.
- Listas desplegables propias (`js/components/select.js`) en lugar de las del navegador: mismo aspecto en todos los
  sistemas, opción elegida marcada, teclado completo, y buscador cuando hay más de 10 opciones. El `<select>` original
  sigue oculto debajo, así que formularios, validación y eventos funcionan igual.
