"""Artículos de una factura: descripción, cantidad y precio, a partir de las filas reconocidas.

Cada fila se entiende buscando la cantidad y el precio que MULTIPLICADOS dan el importe; así no depende del orden de las
columnas. Lo dudoso se resuelve con el subtotal: gana la interpretación cuya suma se acerca más.
"""
import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.services.scanner.amounts import parse_amount

CENT = Decimal("0.01")
MAX_ITEMS = 100
_NUM = re.compile(r"(?<![\w.,/-])(?:RD\s?\$|\$)?\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,3})?|\d{1,3}(?:\.\d{3})+,\d{2}|\d+(?:[.,]\d{1,3})?)(?![\w%/]|[.,-]\d|\s?%)", re.I)
_STOP = re.compile(r"sub\s*[-.]?\s*total|(?<![a-z])total(?![a-z])|[i1l]tb[i1l]s?\s*(?:\d|:|$)|gravad|^\W*(?:monto|total|valor|importe)\b|exento\s*:|propina|efectivo|cambio|devuelta|tarjeta|forma de pago|descuento\s+(?:total|global)")
_HEADER = re.compile(r"descrip|cantidad|\bcant\b|articulo|producto|\bprecio|importe|\bvalor\b")
_SKIP = re.compile(r"\brnc\b|\bncf\b|\btel|fecha|valid|factura|comprobante|cliente|direccion|\bav\b|\bcalle|ticket|caja|cajer|hora|vence|pagina|vendedor|codigo de seguridad|firma|cedula|condicion")
_TIMES = re.compile(r"^\W*(\d+(?:[.,]\d{1,3})?)\s*(?:und?s?\.?|lbs?\.?|kgs?\.?|pzas?\.?)?\s*[x×*@]\s*(?:RD\s?\$|\$)?\s*([\d.,]+\d)\b(?:\D+([\d.,]+\d))?", re.I)
_UNITS = re.compile(r"(?i)^(?:und?s?|unidad(?:es)?|lbs?|kgs?|pzas?|cajas?|gal(?:ones)?|pqt?e?s?|sacos?)\.?\s+")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


@dataclass
class Item:
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    ambiguous: bool = False      # solo se vio un número además de la cantidad: ¿precio o importe?
    checked: bool = False        # cantidad × precio dio exactamente el importe impreso

    def as_dict(self) -> dict:
        price = f"{self.unit_price:.6f}".rstrip("0")
        head, _, tail = price.partition(".")
        return {"description": self.description, "quantity": f"{self.quantity.normalize():f}", "unit_price": f"{head}.{tail.ljust(2, '0')}",
                "amount": f"{self.amount:.2f}"}


def _quantity(raw: str) -> Decimal | None:
    text = raw.replace(",", ".") if raw.count(",") == 1 and len(raw.rpartition(",")[2]) != 3 else raw.replace(",", "")
    try:
        value = Decimal(text)
    except ArithmeticError:
        return None
    return value if 0 < value < 1_000_000 else None


def _money(raw: str) -> bool:
    return bool(re.search(r"[.,]\d{2}$", raw))


def _describe(line: str, spans: list[tuple[int, int]]) -> str:
    """El tramo de texto con más letras una vez quitados los números que son cantidad, precio o importe."""
    pieces, last = [], 0
    for a, b in spans:
        pieces.append(line[last:a])
        last = b
    pieces.append(line[last:])
    best = max(pieces, key=lambda p: sum(c.isalpha() for c in p))
    best = re.sub(r"\(?\d{1,2}(?:[.,]\d+)?\s*%\)?", " ", best)
    best = re.sub(r"^\W*(?:\d{4,}|[A-Z]{0,4}-?\d{3,}[A-Z0-9-]*)\s+", "", best.strip())      # código o código de barras
    best = re.sub(r"(\d)\s*[Ii1|]b\b", r"\1 lb", best)      # «50 ib» → «50 lb»
    best = _UNITS.sub("", re.sub(r"\s+", " ", best).strip(" .:-*|_=$#"))
    return re.sub(r"(?i)\s+(?:rd|rd\$|e|g|i)$", "", best).strip(" .:-*|_=$#")[:300]


def _row(line: str) -> Item | None:
    tokens = [(m.group(1), m.span()) for m in _NUM.finditer(line)]
    money = [t for t in tokens if _money(t[0])]
    if not money:
        return None
    amounts = [(parse_amount(raw), span) for raw, span in money]
    amounts = [(v, s) for v, s in amounts if v and v > 0]
    if not amounts:
        return None
    # cantidad × precio = importe (el importe puede llevar el ITBIS incluido)
    for total, ts in reversed(amounts):
        for price, ps in amounts:
            if ps == ts:
                continue
            for raw, qs in tokens:
                qty = _quantity(raw)
                if qs in (ps, ts) or not qty:
                    continue
                expected = (qty * price).quantize(CENT, rounding=ROUND_HALF_UP)
                if abs(expected - total) <= max(Decimal("0.02"), total * Decimal("0.002")) or abs(expected * Decimal("1.18") - total) <= Decimal("0.05"):
                    used = sorted([qs, ps, *(s for _, s in money)])
                    return Item(_describe(line, sorted(set(used))), qty, price, expected, checked=True)
    spans = sorted({s for _, s in money})
    value = amounts[-1][0]
    if len(amounts) >= 2 and 0 < (price := amounts[-2][0]) < value and value % price == 0 and value / price <= 10_000:
        # La cantidad no se leyó (o se leyó mal), pero importe ÷ precio da un número entero exacto: esa es
        lead = [s for raw, s in tokens if s[1] <= spans[0][0] and not line[:s[0]].strip(" .:-*|") and len(raw) <= 5]
        return Item(_describe(line, sorted([*lead, *spans])), value / price, price, value, checked=True)
    first = next(((q, s) for raw, s in tokens if s not in spans and "." not in raw and len(raw) <= 4 and (q := _quantity(raw))), None)
    if first and (not line[:first[1][0]].strip(" .:-*|") or first[1][1] <= spans[0][0] and not line[first[1][1]:spans[0][0]].strip()):
        qty, span = first
        if len(amounts) >= 2 and qty == 1:
            return Item(_describe(line, sorted([span, *spans])), qty, amounts[0][0], amounts[0][0])
        return Item(_describe(line, sorted([span, *spans])), qty, value, (qty * value).quantize(CENT), ambiguous=qty != 1)
    return Item(_describe(line, spans), Decimal(1), value, value)


def find_items(lines: list[str]) -> list[Item]:
    folded = [_fold(line) for line in lines]
    start = next((i + 1 for i, f in enumerate(folded) if len(_HEADER.findall(f)) >= 2), None)
    out: list[Item] = []
    pending: str | None = None      # descripción cuya cantidad y precio van en otra línea (tickets)
    last_multi = False
    for line, f in list(zip(lines, folded))[start or 0:]:
        if _STOP.search(f):
            if out:
                break
            continue
        times = _TIMES.match(line)
        if times and sum(c.isalpha() for c in re.sub(r"(?i)rd|und?s?|lbs?|kgs?|pzas?", "", line)) <= 3:      # «2 x 150.00   300.00»
            qty, price = _quantity(times.group(1)), parse_amount(times.group(2))
            if qty and price:
                amount = (qty * price).quantize(CENT, rounding=ROUND_HALF_UP)
                if pending:
                    out.append(Item(pending, qty, price, amount))
                    pending = None
                elif out and not last_multi and out[-1].quantity == 1 and abs(out[-1].amount - amount) <= Decimal("0.05"):
                    out[-1] = Item(out[-1].description, qty, price, amount)
                else:
                    last_multi = False
                    pending_multi = (qty, price, amount)
                    out.append(Item("", *pending_multi))
                last_multi = True
                continue
        if _SKIP.search(f) and not (start and _row(line)):
            pending = None
            continue
        item = _row(line)
        letters = sum(c.isalpha() for c in line)
        if item and sum(c.isalpha() for c in item.description) >= 3:
            if out and not out[-1].description and abs(out[-1].amount - item.amount) <= Decimal("0.05"):      # la cantidad iba en la línea de arriba
                out[-1].description = item.description
            else:
                out.append(item)
            pending, last_multi = None, False
        elif letters >= 4 and not item:
            if out and not out[-1].description:
                out[-1].description = re.sub(r"\s+", " ", line).strip(" .:-*|")[:300]
                pending = None
            else:
                pending = re.sub(r"\s+", " ", line).strip(" .:-*|")[:300]
        if len(out) >= MAX_ITEMS:
            break
    return [i for i in out if sum(c.isalpha() for c in i.description) >= 3]


def split_included(items: list[Item], subtotal: Decimal, tax: Decimal) -> tuple[list[Item], Decimal] | None:
    """Ticket con precios que ya incluyen ITBIS y artículos exentos mezclados: busca qué artículos son los gravados
    (los que, al quitarles el 18 %, dejan exactamente el ITBIS del ticket). Solo con pocos artículos y una única solución."""
    if len(items) > 14:
        return None
    hits = []
    for mask in range(1, 1 << len(items)):
        taxed = sum((i.amount for n, i in enumerate(items) if mask >> n & 1), Decimal(0))
        if abs(taxed - taxed / Decimal("1.18") - tax) <= Decimal("0.03"):
            hits.append(mask)
            if len(hits) > 1:
                return None
    if not hits:
        return None
    out, exempt = [], Decimal(0)
    for n, i in enumerate(items):
        if hits[0] >> n & 1:
            out.append(Item(i.description, i.quantity, (i.unit_price / Decimal("1.18")).quantize(Decimal("0.000001")), (i.amount / Decimal("1.18")).quantize(CENT), checked=i.checked))
        else:
            out.append(i)
            exempt += i.amount
    return (out, exempt) if abs(sum((i.amount for i in out), Decimal(0)) - subtotal) <= Decimal("0.10") else None


def fit_items(items: list[Item], *, subtotal: Decimal | None, total: Decimal | None, tax: Decimal | None) -> tuple[list[Item], Decimal | None]:
    """Ajusta las filas al subtotal: resuelve «precio o importe» y quita el ITBIS si los precios lo incluían.
    Si nada cuadra y las filas suman mucho más que la factura, se descartan: mejor nada que artículos falsos.
    Devuelve los artículos y, si se pudo deducir de ellos, el monto exento."""
    if not items or subtotal is None:
        return items, None

    def amount_as_total(i: Item) -> Item:
        if not i.ambiguous:
            return i
        value, price = i.unit_price, (i.unit_price / i.quantity).quantize(Decimal("0.000001"))
        # 180.00 ÷ 172 no da un precio real: la cantidad se leyó mal, así que no se usa
        return Item(i.description, i.quantity, price, value) if price == price.quantize(CENT) else Item(i.description, Decimal(1), value, value)

    options = [items, [amount_as_total(i) for i in items]]
    tolerance = max(Decimal("1.00"), subtotal * Decimal("0.005"))
    for goal in (subtotal, (subtotal + tax) if tax else None, total):
        if goal is None:
            continue
        for option in options:
            found = sum((i.amount for i in option), Decimal(0))
            if abs(found - goal) > tolerance:
                continue
            if goal == subtotal or not found or abs(goal - subtotal) <= tolerance:
                return option, None
            if tax and (split := split_included(option, subtotal, tax)):
                return split
            factor = subtotal / goal      # precios con ITBIS incluido → sin ITBIS
            return [Item(i.description, i.quantity, (i.unit_price * factor).quantize(Decimal("0.000001")), (i.amount * factor).quantize(CENT), checked=i.checked) for i in option], None
    best = min(options, key=lambda o: abs(sum((i.amount for i in o), Decimal(0)) - subtotal))
    return (best if sum((i.amount for i in best), Decimal(0)) <= subtotal * Decimal("1.25") else []), None
