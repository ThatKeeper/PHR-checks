"""Reconstruye las filas de una página PDF a partir de la posición de cada palabra.

El texto «normal» de un PDF sale por bloques: primero todas las etiquetas («Subtotal», «ITBIS», «Total») y después todos
los importes. Al agrupar por altura, cada etiqueta vuelve a quedar en la misma línea que su importe.
"""


def rows_from_words(words) -> str:
    """`words`: tuplas (x0, y0, x1, y1, texto, …) como las de PyMuPDF."""
    items = sorted((w for w in words if str(w[4]).strip()), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows: list[dict] = []
    for x0, y0, x1, y1, text, *_ in items:
        middle, height = (y0 + y1) / 2, max(y1 - y0, 1)
        row = next((r for r in reversed(rows[-3:]) if abs(r["middle"] - middle) <= 0.45 * min(r["height"], height)), None)
        if row is None:
            row = {"middle": middle, "height": height, "words": []}
            rows.append(row)
        row["words"].append((x0, x1, str(text), height))
    lines = []
    for row in sorted(rows, key=lambda r: r["middle"]):
        line, last = "", None
        for x0, x1, text, height in sorted(row["words"]):
            if last is not None:
                line += "   " if x0 - last > 1.2 * height else " "      # columnas separadas por varios espacios
            line += text
            last = x1
        lines.append(line)
    return "\n".join(lines)
