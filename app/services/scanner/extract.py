"""Lectura de facturas dominicanas a partir del texto que reconoce el OCR (el OCR corre en el navegador).

No inventa nada: devuelve cada dato con su «confianza» y el fragmento de donde salió, para que la persona lo revise.
Cómo decide:
- Código QR de los e-CF: trae RNC, e-NCF, fecha y total exactos. Cuando existe, manda sobre el OCR.
- Varias lecturas de la misma imagen (`alternates`): si dos coinciden, sube la confianza; si no, gana la más coherente.
- Montos: junta todos los candidatos etiquetados y elige la combinación que cumple subtotal + ITBIS + propina = total.
- RNC del cliente activo: si es el EMISOR, el documento es una venta y el tercero es el comprador; si no, una compra.
- NCF (B + 2 + 8 dígitos) y e-CF (E + 2 + 10), corrigiendo confusiones típicas (O→0, I/l→1, S→5, 8→B…).
"""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import product
from urllib.parse import parse_qsl, urlsplit

from app.services.scanner.amounts import parse_amount
from app.services.scanner.items import find_items, fit_items, split_included

__all__ = ["MAX_TEXT", "extract", "parse_amount", "parse_qr", "valid_cedula", "valid_rnc"]

MAX_TEXT = 100_000
CENT = Decimal("0.01")
TOLERANCE = Decimal("1.00")

MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
_MONTH3 = {**{k[:3]: v for k, v in MONTHS.items()}, "jan": 1, "apr": 4, "aug": 8, "dec": 12}
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "L": "1", "S": "5", "s": "5",
                            "B": "8", "Z": "2", "G": "6"})
NCF_KINDS = {"B": {"01", "02", "03", "04", "11", "12", "13", "14", "15", "16", "17"},
             "E": {"31", "32", "33", "34", "41", "43", "44", "45", "46", "47"}}
LEVELS = ("none", "low", "medium", "high")


# ---------------------------------------------------------------- dígitos verificadores
def valid_rnc(value: str) -> bool:
    """RNC de 9 dígitos: pesos 7,9,8,6,5,4,3,2 sobre los 8 primeros (algoritmo de la DGII)."""
    if not re.fullmatch(r"\d{9}", value):
        return False
    total = sum(int(d) * w for d, w in zip(value[:8], (7, 9, 8, 6, 5, 4, 3, 2)))
    rest = total % 11
    check = 2 if rest == 0 else (1 if rest == 1 else 11 - rest)
    return check == int(value[8])


def valid_cedula(value: str) -> bool:
    """Cédula de 11 dígitos: Luhn con pesos 1,2 alternos sobre los 10 primeros."""
    if not re.fullmatch(r"\d{11}", value):
        return False
    total = 0
    for i, d in enumerate(value[:10]):
        n = int(d) * (1 if i % 2 == 0 else 2)
        total += n // 10 + n % 10
    return (10 - total % 10) % 10 == int(value[10])


def _valid_id(digits: str) -> bool:
    return valid_rnc(digits) if len(digits) == 9 else valid_cedula(digits) if len(digits) == 11 else False


# ---------------------------------------------------------------- utilidades
def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace("\u00a0", " ").replace("—", "-").replace("–", "-")


_CONFUSED_NUMBER = re.compile(r"(?<![A-Za-z\d])[\dOolI|]+(?:[.,/-][\dOolI|]+)+(?![A-Za-z])")


_LOST_POINT = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+) (\d{2})(?![\d.,%])")


def _fix_numbers(text: str) -> str:
    """«0l/12/2026» y «1,25O.OO» → «01/12/2026» y «1,250.00»: solo en grupos con separadores que ya tienen algún dígito."""
    table = str.maketrans("OolI|", "00111")
    text = _LOST_POINT.sub(r"\1.\2", text)      # «1,149 15»: el punto decimal no se imprimió bien
    return _CONFUSED_NUMBER.sub(lambda m: m.group(0).translate(table) if re.search(r"\d", m.group(0)) else m.group(0), text)


def _fold(text: str) -> str:
    """Minúsculas sin acentos, conservando la longitud (las posiciones siguen valiendo en el original)."""
    out = []
    for ch in text:
        base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        out.append(base[:1].lower() if base else " ")
    return "".join(out)


@dataclass
class Field_:
    value: object = None
    confidence: str = "none"      # high | medium | low | none
    source: str | None = None

    def as_dict(self) -> dict:
        v = self.value
        if isinstance(v, Decimal):
            v = format(v, "f")
        elif isinstance(v, date):
            v = v.isoformat()
        return {"value": v, "confidence": self.confidence, "source": self.source}


@dataclass
class Reading:
    """Lo que se entendió en UNA lectura del documento."""
    fields: dict = field(default_factory=dict)
    items: list = field(default_factory=list)
    direction: str = "purchase"
    balanced: bool = False
    ncfs: set = field(default_factory=set)

    @property
    def score(self) -> int:
        return (10 if self.balanced else 0) + sum(LEVELS.index(f.confidence) for f in self.fields.values())


# ---------------------------------------------------------------- código QR de los e-CF
def parse_qr(codes: list[str], today: date | None = None) -> dict:
    """Datos del timbre de un e-CF. La dirección del QR solo se LEE: nunca se visita."""
    for code in codes or []:
        try:
            parts = urlsplit(code.strip())
        except ValueError:
            continue
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("http", "https") or not (host == "dgii.gov.do" or host.endswith(".dgii.gov.do")):
            continue
        q = {k.lower(): v.strip() for k, v in parse_qsl(parts.query)}
        out = {}
        ncf = re.sub(r"\s", "", q.get("encf", "")).upper()
        if re.fullmatch(r"E\d{12}", ncf):
            out["ncf"] = ncf
        for key, name in (("rncemisor", "issuer"), ("rnccomprador", "buyer")):
            digits = re.sub(r"\D", "", q.get(key, ""))
            if len(digits) in (9, 11):
                out[name] = digits
        total = parse_amount(q.get("montototal", ""))
        if total:
            out["total"] = total
        found = find_date(q.get("fechaemision", ""), today)
        if found.value:
            out["date"] = found.value
        if out:
            return out
    return {}


# ---------------------------------------------------------------- NCF
_NCF_RE = re.compile(r"(?<![A-Z0-9])([BE])[ .]?([0-9OILSDQ|]{2})[ -]?([0-9OILSDQBZG|](?:[ -]?[0-9OILSDQBZG|]){7,9})(?![0-9A-Z])")
_NCF_LOOSE = re.compile(r"(?:NCF|COMPROBANTE)[^A-Z0-9]{0,6}([863£€F])\s?([O01-4][O0-7])\s?([\dOILS]{8,10})(?![\dA-Z])")
_MODIFIED = re.compile(r"modific|afecta|referen|aplica|ncf\s+original")


def _build_ncf(series: str, kind: str, seq: str) -> str | None:
    kind, seq = kind.translate(_DIGIT_FIX), re.sub(r"[ -]", "", seq).translate(_DIGIT_FIX)
    length = 8 if series == "B" else 10
    if len(seq) < length or not (kind + seq).isdigit():
        return None
    return series + kind + seq[:length]


def find_ncfs(text: str) -> tuple[Field_, Field_, set]:
    """(NCF del documento, NCF que modifica, todos los NCF propios vistos)."""
    main, modified, seen = Field_(), Field_(), set()
    upper = text.upper()
    if len(upper) != len(text):      # «ß» y similares cambian la longitud
        text = upper
    found = [(m.start(), _build_ncf(*m.groups()), m.group(0), False) for m in _NCF_RE.finditer(upper)]
    for m in _NCF_LOOSE.finditer(upper):      # el OCR leyó la «B» como 8 o la «E» como F: solo junto a «NCF»
        kind = m.group(2).translate(_DIGIT_FIX)
        series = next((s for s, kinds in NCF_KINDS.items() if kind in kinds), None)
        if series is None:
            continue
        found.append((m.start(1), _build_ncf(series, kind, m.group(3)), m.group(0), True))
    for start, ncf, raw, loose in sorted(found, key=lambda f: f[0]):
        if not ncf:
            continue
        context = _fold(text[max(0, start - 40):start]).rsplit("\n", 2)
        near = " ".join(context[-2:])
        known = ncf[1:3] in NCF_KINDS[ncf[0]]
        if _MODIFIED.search(near):
            if modified.value is None:
                modified = Field_(ncf, "high" if known else "low", raw.strip())
            continue
        labelled = "ncf" in near or "comprobante" in near or loose
        level = "low" if not known else ("medium" if loose or not labelled else "high")
        if known:
            seen.add(ncf)
        if LEVELS.index(level) > LEVELS.index(main.confidence):
            main = Field_(ncf, level, raw.strip())
    return main, modified, seen


# ---------------------------------------------------------------- RNC, cédula y quién es quién
# 9 u 11 dígitos con guiones o espacios sueltos entre ellos (1-01-54137-7, 001-1234567-8, 101541377…)
_ID_RE = re.compile(r"(?<![\d.,-])(\d(?:[ -]?\d){8,10})(?![\d]|[.,]\d)")
_ID_LABELLED = re.compile(r"(?i)(?:r\.?\s?n\.?\s?c\.?|c[eé]dula|ced\.)[^0-9A-Z\n]{0,12}([0-9OIlSBZ|](?:[ -]?[0-9OIlSBZ|]){8,12})(?![0-9])")
_BUYER = re.compile(r"client|comprador|adquir|receptor|factura(?:r|do)? a\b|vendid[oa] a|senor|sr\(|para:")
_ISSUER = re.compile(r"emisor|proveedor|vendedor")
_PHONE = re.compile(r"tel|fax|cel|whats|movil|phone")


@dataclass
class Id_:
    digits: str
    level: str
    start: int
    raw: str
    buyer: bool


def find_ids(text: str) -> list[Id_]:
    folded = _fold(text)
    matches = [(m.start(1), m.group(1), False) for m in _ID_RE.finditer(text)]
    matches += [(m.start(1), m.group(1), True) for m in _ID_LABELLED.finditer(text)]
    found: dict[str, Id_] = {}
    for start, raw, forced in sorted(matches, key=lambda m: (m[0], m[2])):
        digits = re.sub(r"[ -]", "", raw).translate(_DIGIT_FIX)
        if len(digits) not in (9, 11) and forced:      # «RNC 131-23456-7 01/02…»: sobran dígitos de lo siguiente
            digits = next((digits[:n] for n in (9, 11) if _valid_id(digits[:n])), "")
        if not digits.isdigit() or len(digits) not in (9, 11):
            continue
        line_start = folded.rfind("\n", 0, start) + 1
        before = folded[line_start:start]
        labelled = forced or bool(re.search(r"r\.?\s?n\.?\s?c|cedula|ced\.", before[-28:]))
        if not labelled and _PHONE.search(before[-16:]):
            continue
        ok = _valid_id(digits)
        if not ok and not labelled:
            continue      # un número suelto que no pasa el dígito verificador no es un RNC
        previous = folded[folded.rfind("\n", 0, max(0, line_start - 1)) + 1:line_start]
        buyer = bool(_BUYER.search(before)) or (not _ISSUER.search(before) and bool(_BUYER.search(previous)))
        # Algunos RNC reales (p. ej. series 30…) no siguen el dígito verificador: junto a «RNC» se aceptan con
        # confianza baja para que la persona los revise.
        level = ("high" if labelled else "medium") if ok else "low"
        old = found.get(digits)
        if old is None or LEVELS.index(level) > LEVELS.index(old.level):
            found[digits] = Id_(digits, level, old.start if old else start, raw.strip(), old.buyer if old else buyer)
    return sorted(found.values(), key=lambda i: i.start)


def pick_party(ids: list[Id_], client_rnc: str | None) -> tuple[str, Field_]:
    """(«sale» o «purchase», RNC del tercero). Sin RNC del cliente en el papel se supone que es una compra."""
    own = next((i for i in ids if i.digits == client_rnc), None)
    others = [i for i in ids if i.digits != client_rnc]
    rank = lambda i: (-LEVELS.index(i.level), i.start)      # noqa: E731
    issuers, buyers = [i for i in others if not i.buyer], [i for i in others if i.buyer]
    sale = bool(own and not own.buyer and (buyers or not others) and not any(i.start < own.start and i.level != "low" for i in issuers))
    pool = buyers if sale else (issuers or others)
    if not pool:
        return ("sale" if sale else "purchase"), Field_()
    best = min(pool, key=rank)
    return ("sale" if sale else "purchase"), Field_(best.digits, best.level, best.raw)


# ---------------------------------------------------------------- fechas
_DATE_NUM = re.compile(r"(?<![\d.,])(\d{1,2})\s?([/.-])\s?(\d{1,2})\s?\2\s?(\d{4}|\d{2})(?!\d|[.,]\d)|(?<!\d)(\d{4})([/.-])(\d{1,2})\6(\d{1,2})(?!\d)")
_DATE_TXT = re.compile(r"(?<!\d)(\d{1,2})[\s/.-]*(?:de\s+)?([a-z]{3,10})\.?[\s/.,-]*(?:del?\s+)?(\d{4}|\d{2})(?!\d)")
_DATE_US = re.compile(r"\b([a-z]{3,10})\.?\s+(\d{1,2}),?\s+(\d{4})(?!\d)")
_NOT_ISSUE = re.compile(r"venc|valid|hasta|limite|expira|firma|autoriz|desde|pago antes|entrega")


def _month(name: str) -> int | None:
    return MONTHS.get(name) or (_MONTH3.get(name[:3]) if len(name) <= 4 else None)


def _make_date(y: str, m: int, d: int) -> date | None:
    year = int(y) + (2000 if len(y) == 2 else 0)
    for month, day in ((m, d), (d, m)):      # día/mes/año; si no existe (03/15/2026), mes/día/año
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return None


def find_date(text: str, today: date | None = None) -> Field_:
    today = today or date.today()
    folded = _fold(text)
    found: list[tuple[int, int, date, str]] = []

    def add(start: int, d: date | None, raw: str) -> None:
        if d is None or not date(2000, 1, 1) <= d <= date(today.year + 1, 12, 31):
            return
        line_start = folded.rfind("\n", 0, start) + 1
        before = folded[line_start:start]
        near = before[-30:]
        if len(before.strip()) < 3:      # la etiqueta puede estar en la línea de arriba
            near = folded[max(0, line_start - 40):start]
        label = max(((m.end(), s) for pattern, s in ((r"fecha|emision|date", 3), (_NOT_ISSUE.pattern, 0)) for m in re.finditer(pattern, near)), default=(0, 1))
        score = label[1] + (1 if "emision" in near and label[1] else 0) - (2 if d > today else 0)
        found.append((score, -start, d, raw.strip()))

    for m in _DATE_NUM.finditer(text):
        if m.group(5):
            add(m.start(), _make_date(m.group(5), int(m.group(7)), int(m.group(8))), m.group(0))
        else:
            add(m.start(), _make_date(m.group(4), int(m.group(3)), int(m.group(1))), m.group(0))
    for m in _DATE_TXT.finditer(folded):
        if month := _month(m.group(2)):
            add(m.start(), _make_date(m.group(3), month, int(m.group(1))) if int(m.group(1)) <= 31 else None, m.group(0))
    for m in _DATE_US.finditer(folded):
        if month := _month(m.group(1)):
            add(m.start(), _make_date(m.group(3), month, int(m.group(2))), m.group(0))
    if not found:
        return Field_()
    score, _, d, raw = max(found)
    return Field_(d, "high" if score >= 2 else ("medium" if score >= 1 else "low"), raw)


# ---------------------------------------------------------------- montos
_D = r"[\dOoQIl|SB]"
AMOUNT_RE = re.compile(
    rf"(?<![\w.,/-])(?:RD\s?\$|US\s?\$|\$|DOP|RDS)?\s?(-?(?:\d{_D}{{0,2}}(?:[ ,.]{_D}{{3}})+(?:[.,]\s?{_D}{{2}})?|\d{_D}*[.,]\s?{_D}{{2}}|\d+))(?![\w%/]|[.,-]\d|\s?%)", re.I)
_PERCENT = re.compile(r"\(?\s*\d{1,2}(?:[.,]\d{1,2})?\s*%\s*\)?")
_ITBIS = r"[i1l|j]\W?[t7]\W?[b86e]\W?[i1l|j]\W?[s5$]"
_LABELS = {   # (patrón, fuerza)
    "total": [(r"total\s+a\s+pagar|neto\s+a\s+pagar|monto\s+a\s+pagar|(?:monto|importe|valor|gran)\s+total|total\s+(?:general|factura(?:do)?|neto|rd|dop|final)", 3),
              (r"(?<![a-z])t[o0]ta[l1i](?![a-z])", 2)],
    "itbis": [(rf"(?:total|monto|valor)\s+(?:de\s+)?{_ITBIS}", 3), (rf"(?<![a-z]){_ITBIS}(?![a-z])", 2), (r"(?<![a-z])(?:impuestos?|tax|iva)(?![a-z])", 1)],
    "subtotal": [(r"sub\s*[-.]?\s*t[o0]ta[l1i]", 3), (r"(?:total|monto|valor|subtotal)\s+gravado|base\s+imponible|valor\s+neto|total\s+sin\s+impuesto|total\s+bruto|gravado", 2)],
    "exempt": [(r"(?:total|monto|valor|subtotal|importe)?\s*(?:no\s+gravad[oa]|exent[oa]s?)", 3)],
    "discount": [(r"(?:total\s+)?(?:descuentos?|desc\.)", 2)],
    "tip": [(r"propina(?:\s+legal)?|10\s*%\s*(?:de\s+)?(?:ley|servicio)|(?:ley|servicio)\s+10\s*%|servicio\s+legal", 3)],
    "other_taxes": [(r"(?:total\s+)?(?:i\.?s\.?c\.?(?![a-z])|selectivo|otros\s+impuestos|c\.?d\.?t\.?(?![a-z]))", 2)],
    "itbis_withheld": [(rf"(?:{_ITBIS}\s+retenido|retenci?o?n?\s+(?:de\s+)?{_ITBIS})", 3)],
    "isr_withheld": [(r"(?:i\.?s\.?r\.?|renta)\s+retenid[oa]|retenci?o?n?\s+(?:de\s+)?(?:i\.?s\.?r|renta)", 3)],
}
_NOT_TOTAL = re.compile(rf"sub|{_ITBIS}|gravad|exent|descuent|propina|articul|items|cantidad|unidad|product|pieza|retenid|retenci|ahorr|punto|bruto|sin\s+impuesto|selectivo|impuesto|lineas|recibid|"
                        r"balance|pendiente|anterior")
_NOT_ITBIS = re.compile(rf"gravad|exent|sin\s+{_ITBIS}|reteni|retenc|sub\s*-?\s*total|total\s+con|mas\s+{_ITBIS}|\+\s*{_ITBIS}|(?:%|porcentaje)\s+{_ITBIS}\s*$|incluye|incluido")


def amounts_in(line: str) -> list[tuple[Decimal, str]]:
    clean = _PERCENT.sub(lambda m: " " * len(m.group(0)), line)
    out = []
    for m in AMOUNT_RE.finditer(clean):
        value = parse_amount(m.group(1))
        if value is not None:
            out.append((value, m.group(1)))
    return out


@dataclass
class Cand:
    value: Decimal
    strength: int
    source: str


def _kinds(folded: str) -> list[tuple[str, int, int]]:
    """Qué etiquetas de montos hay en una línea: [(tipo, fuerza, fin de la etiqueta)]."""
    out = []
    for kind, patterns in _LABELS.items():
        if kind == "total" and _NOT_TOTAL.search(folded):
            continue
        if kind == "itbis" and _NOT_ITBIS.search(folded):
            continue
        for pattern, strength in patterns:
            m = re.search(pattern, folded)
            if m:
                out.append((kind, strength, m.end()))
                break
    kinds = {k for k, _, _ in out}
    if "exempt" in kinds:
        out = [o for o in out if o[0] not in ("subtotal",)] if "gravado" not in re.sub(r"no\s+gravad", "", folded) else out
    return out


def find_amounts(lines: list[str]) -> dict[str, list[Cand]]:
    """Candidatos por tipo de monto. Si la línea solo trae la etiqueta, busca el importe en la(s) siguiente(s)."""
    found: dict[str, list[Cand]] = {k: [] for k in _LABELS}
    values = [amounts_in(line) for line in lines]
    only_amount = [bool(v) and sum(c.isalpha() for c in re.sub(r"(?i)rd|dop", "", line)) <= 1 for line, v in zip(lines, values)]
    labels = [_kinds(_fold(line)) for line in lines]

    def add(kind: str, strength: int, value: Decimal, source: str) -> None:
        if value > 0:
            found[kind].append(Cand(value, strength, source.strip()[:120]))

    for i, kinds in enumerate(labels):
        if not kinds or (values[i] and not only_amount[i]):
            for kind, strength, end in kinds:
                tail = amounts_in(lines[i][end:]) or (values[i] if len(kinds) == 1 else [])
                if tail:      # la columna de la derecha es el importe; antes puede venir la base o la tasa
                    raw = tail[-1][1]
                    exact = bool(re.search(r"[.,]\s?\S{2}$", raw))
                    add(kind, strength if exact else max(strength - 1, 1), tail[-1][0], lines[i])
    # Columnas separadas: N etiquetas seguidas y luego N importes seguidos (o etiqueta e importe alternados)
    i = 0
    while i < len(lines):
        if labels[i] and not values[i]:
            j = i
            while j < len(lines) and labels[j] and not values[j]:
                j += 1
            k = j
            while k < len(lines) and only_amount[k] and k - j < j - i:
                k += 1
            if k - j == j - i:
                for a, b in zip(range(i, j), range(j, k)):
                    for kind, strength, _ in labels[a][:1]:
                        add(kind, max(strength - (0 if j - i == 1 else 1), 1), values[b][-1][0], f"{lines[a]} {lines[b]}")
            i = max(k, i + 1)
        else:
            i += 1
    return found


def _unique(cands: list[Cand], limit: int = 6) -> list[Cand]:
    best: dict[Decimal, Cand] = {}
    for c in cands:
        if c.value not in best or c.strength > best[c.value].strength:
            best[c.value] = c
    return sorted(best.values(), key=lambda c: (-c.strength, -c.value))[:limit]


def _itbis_candidates(cands: list[Cand]) -> list[Cand]:
    """Si la factura separa 18 % y 16 % en líneas distintas, la suma también es candidata."""
    rated = {}
    for c in cands:
        m = re.search(r"(18|16)\s*%", c.source)
        if m:
            rated.setdefault(m.group(1), c)
    out = list(cands)
    if len(rated) == 2:
        out.append(Cand(sum(c.value for c in rated.values()), 3, " + ".join(c.source for c in rated.values())[:120]))
    return _unique(out)


def _loose_amounts(lines: list[str]) -> list[Cand]:
    seen = {v: line for line in lines for v, raw in amounts_in(line) if re.search(r"[.,]\s?\d{2}$", raw)}
    return [Cand(v, 0, seen[v]) for v in sorted(seen, reverse=True)[:5] if v > 0]


def reconcile(lines: list[str], known_total: Decimal | None = None) -> tuple[dict[str, Field_], bool]:
    """Elige subtotal, ITBIS, propina y total que cuadran entre sí. Devuelve los campos y si cuadraron."""
    c = find_amounts(lines)
    level = {3: "high", 2: "high", 1: "medium", 0: "low"}
    fields = {k: Field_() for k in ("subtotal", "exempt", "discount", "itbis", "tip", "other_taxes", "total", "itbis_withheld", "isr_withheld")}
    for kind in ("discount", "tip", "other_taxes", "exempt", "itbis_withheld", "isr_withheld"):
        if best := next(iter(_unique(c[kind])), None):
            fields[kind] = Field_(best.value, "medium" if best.strength < 3 else "high", best.source)
    zero = Decimal("0.00")
    tip, other, discount, exempt = (fields[k].value or zero for k in ("tip", "other_taxes", "discount", "exempt"))

    totals = [Cand(known_total, 9, "Código QR de la DGII")] if known_total else _unique(c["total"]) + _loose_amounts(lines)
    itbis = _itbis_candidates(c["itbis"])
    subs = _unique(c["subtotal"])
    # Subtotales derivados: gravado + exento, y con el descuento ya restado
    subs += [Cand(s.value + exempt, s.strength, f"{s.source} + exento") for s in subs[:4] if exempt and re.search(r"gravad|imponible", _fold(s.source))]
    subs += [Cand(s.value - discount, s.strength, f"{s.source} − descuento") for s in subs[:4] if discount and s.value > discount]
    # «Gravado 18 %» y «Gravado 16 %» por separado: la base es la suma de ambas (más lo exento)
    by_rate = {m.group(1): x for x in c["subtotal"] if (m := re.search(r"gravado\D*(18|16)\s*%", _fold(x.source)))}
    if len(by_rate) == 2:
        subs.append(Cand(sum(x.value for x in by_rate.values()) + exempt, 3, " + ".join(x.source for x in by_rate.values())[:120]))
    if not subs and exempt:
        subs = [Cand(exempt, 2, fields["exempt"].source or "")]

    best = None
    for s, i, t in product(subs, [*itbis, None], totals):
        tax = i.value if i else zero
        if tax > s.value * Decimal("0.19") + 1:
            continue
        if not i and itbis and not (exempt and exempt == s.value):
            continue      # hay ITBIS en el papel: una combinación que lo ignora no explica la factura
        if t.strength == 0 and (not i or t.value <= s.value):
            continue      # un número sin etiqueta solo vale como total si explica también el ITBIS
        for tip_, other_ in {(tip, other), (tip, zero), (zero, zero)}:
            gap = abs(s.value + tax + tip_ + other_ - t.value)
            if gap > Decimal("0.05") and gap > min(TOLERANCE, t.value * Decimal("0.001")):
                continue
            points = 2 * s.strength + (2 * i.strength if i else 0) + 3 * t.strength - (0 if gap <= CENT else 1) + (1 if (tip_, other_) == (tip, other) else 0)
            if best is None or points > best[0]:
                best = (points, s, i, t, tip_, other_)
    if best:
        _, s, i, t, tip_, other_ = best
        fields["subtotal"], fields["total"] = Field_(s.value, "high", s.source), Field_(t.value, "high" if t.strength else "medium", t.source)
        fields["itbis"] = Field_(i.value, "high", i.source) if i else Field_()
        if not tip_:
            fields["tip"] = Field_()
        if not other_:
            fields["other_taxes"] = Field_()
        return fields, True

    # Sin combinación exacta: lo mejor de cada etiqueta y lo que falte se calcula (marcado como tal)
    if labelled := [t for t in totals if t.strength]:
        fields["total"] = Field_(labelled[0].value, level[min(labelled[0].strength, 3)], labelled[0].source)
    if itbis:
        fields["itbis"] = Field_(itbis[0].value, "high" if itbis[0].strength == 3 else "medium", itbis[0].source)
    if subs:
        fields["subtotal"] = Field_(subs[0].value, level[subs[0].strength], subs[0].source)
    total, tax, sub = (fields[k].value for k in ("total", "itbis", "subtotal"))
    extras = tip + other
    if total and tax and sub:      # el subtotal leído es imposible, pero total − ITBIS da justo la base de un 18 % o 16 %
        base = total - tax - extras
        if base > 0 and (sub > total + TOLERANCE or any(abs(base * r - tax) <= CENT * 5 for r in (Decimal("0.18"), Decimal("0.16")))):
            fields["subtotal"] = Field_(base, "medium", "Calculado: total − ITBIS − propina")
            return fields, False
    if total is None and sub is not None:
        fields["total"] = Field_(sub + (tax or zero) + extras, "low", "Calculado: subtotal + ITBIS + propina")
    elif sub is None and total is not None:
        if total - (tax or zero) - extras > 0:
            fields["subtotal"] = Field_(total - (tax or zero) - extras, "medium" if tax else "low", "Calculado: total − ITBIS − propina")
    elif tax is None and total is not None:
        gap = total - sub - extras
        if gap > 0 and any(abs(gap - (sub - exempt) * r) <= TOLERANCE for r in (Decimal("0.18"), Decimal("0.16"))):
            fields["itbis"] = Field_(gap, "medium", "Calculado: total − subtotal")
            return fields, True
    return fields, False


def split_exempt(fields: dict[str, Field_]) -> None:
    """Con parte exenta sin etiquetar, el ITBIS dice cuánto estaba gravado: base = ITBIS ÷ 18 %."""
    sub, tax = fields["subtotal"].value, fields["itbis"].value
    if not sub or not tax or fields["exempt"].value:
        return
    rate = tax / sub
    if any(abs(sub * r - tax) <= max(TOLERANCE, sub * Decimal("0.001")) for r in (Decimal("0.18"), Decimal("0.16"))):
        return
    taxed = (tax / Decimal("0.18")).quantize(CENT)
    if rate < Decimal("0.16") and sub - taxed > TOLERANCE:
        fields["exempt"] = Field_(sub - taxed, "low", "Calculado: subtotal − (ITBIS ÷ 18 %)")


# ---------------------------------------------------------------- nombre, forma de pago
_NOISE = re.compile(r"factura|\brnc\b|\bncf\b|fecha|\btel|valid|comprobante|caja|cajero|hora|ticket|pagina|original|copia|www|@|http|\bcalle|\bav\b|\bave|avenida|\bc/|esq\b|"
                    r"santo domingo|santiago de|republica|orden|pedido|condicion|vendedor|cliente|bienvenid|gracias|direccion|sucursal|electronic|consumo|credito fiscal|autorizad")
_COMPANY = re.compile(r"\b(?:s\.?\s?r\.?\s?l|s\.?\s?a\.?\s?s|e\.?\s?i\.?\s?r\.?\s?l|s\.?\s?a|c\s?por\s?a|cxa|inc|corp|ltd)\b\.?")


def _clean_name(raw: str) -> str:
    value = re.split(r"(?i)\s{3,}|\s+(?:rnc|ncf|fecha|tel[eé]?f?o?n?o?s?\b|c[eé]dula|direcci[oó]n)\b", raw.strip(" .:-*|_=~\"'"))[0]
    return re.sub(r"\s+", " ", value).strip(" .:-*|_=~\"'")[:200] if value else ""


def _is_name(value: str) -> bool:
    letters = sum(ch.isalpha() for ch in value)
    return letters >= 4 and letters >= len(value) * 0.6


def find_name(lines: list[str], buyer: bool) -> Field_:
    folded = [_fold(line) for line in lines]
    label = (r"(?:razon\s+social|nombre)?\s*(?:del?\s+)?(?:cliente|comprador|receptor|facturar?\s+a|vendido\s+a|senor(?:es)?|sr\(a?e?s?\))" if buyer
             else r"(?:razon\s+social|nombre)\s*(?:comercial|(?:del?\s+)?(?:emisor|proveedor))|^\s*razon\s+social")
    for i, line in enumerate(folded):
        m = re.search(rf"{label}\s*[:.]?\s*", line)
        if m and (buyer or not _BUYER.search(line)):
            for value in (_clean_name(lines[i][m.end():]), _clean_name(lines[i + 1]) if i + 1 < len(lines) and not lines[i][m.end():].strip() else ""):
                if _is_name(value) and not re.match(r"(?i)(?:rnc|final|contado)", value):
                    return Field_(value, "medium", lines[i].strip()[:120])
    if buyer:
        return Field_()
    top = [(line, f) for line, f in zip(lines[:12], folded[:12])]
    for line, f in top:      # una línea con SRL, S.A.… es casi siempre el emisor
        value = _clean_name(line)
        if _COMPANY.search(f) and _is_name(value) and not _BUYER.search(f):
            return Field_(value, "medium", line.strip()[:120])
    for line, f in top:
        value = _clean_name(line)
        if _is_name(value) and not _NOISE.search(f):
            return Field_(value, "low", line.strip()[:120])
    return Field_()


def find_payment(text: str) -> Field_:
    folded = re.sub(r"(?:nota|comprobante|factura)\s+de\s+credito|credito\s+fiscal|valida?\s+para\s+credito", " ", _fold(text))
    for pattern, code in ((r"(?:condicion(?:es)?|forma|tipo|terminos?|modo)[^\n]{0,25}credito(?!\s*/)|(?:venta|pago)\s+a\s+credito|credito\s+a?\s*\d{1,3}\s+dias|\b\d{1,3}\s+dias\s+(?:de\s+)?credito", "04"),
                          (r"tarjeta|visa|master\s?card|amex|\bt\.?\s?credito|\bt\.?\s?debito", "03"),
                          (r"transferencia|cheque|deposito", "02"), (r"efectivo|contado|devuelta|cambio\s*:?\s*(?:rd)?\$?\s*\d", "01")):
        m = re.search(pattern, folded)
        if m:
            return Field_(code, "medium", " ".join(m.group(0).split())[:120])
    return Field_()


# ---------------------------------------------------------------- una lectura y su combinación
def _read(text: str, client_rnc: str | None, today: date | None, qr: dict) -> Reading:
    text = _fix_numbers(text)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    r = Reading()
    r.direction, rnc = pick_party(find_ids(text), client_rnc)
    if qr.get("issuer"):
        r.direction = "sale" if qr["issuer"] == client_rnc else "purchase"
        exact = qr.get("buyer") if r.direction == "sale" else qr["issuer"]
        rnc = Field_(exact, "high", "Código QR de la DGII") if exact else (rnc if r.direction == "sale" else Field_())
    r.fields["rnc"] = rnc
    r.fields["ncf"], r.fields["modified_ncf"], r.ncfs = find_ncfs(text)
    r.fields["date"] = find_date(text, today)
    amounts, r.balanced = reconcile(lines, qr.get("total"))
    r.fields.update(amounts)
    r.fields["payment_method"] = find_payment(text)
    r.fields["name"] = find_name(lines, buyer=r.direction == "sale")
    for key in ("ncf", "date", "total"):
        if qr.get(key):
            r.fields[key] = Field_(qr[key], "high", "Código QR de la DGII")
    if qr.get("ncf"):
        r.ncfs = {qr["ncf"]}
    rows, total, tax = find_items(lines), amounts["total"].value, amounts["itbis"].value
    if not r.balanced and rows and total and tax and abs(sum(i.amount for i in rows) - total) <= CENT * 5 and split_included(rows, total - tax, tax):
        # Un dígito del subtotal se leyó mal, pero los artículos confirman por su cuenta el total y el ITBIS
        amounts["subtotal"], r.balanced = Field_(total - tax, "high", "Confirmado con los artículos: total − ITBIS"), True
        r.fields.update(amounts)
    r.items, exempt = fit_items(rows, subtotal=amounts["subtotal"].value, total=total, tax=tax)
    if exempt and amounts["exempt"].value is None:
        r.fields["exempt"] = Field_(exempt, "medium", "Calculado: artículos sin ITBIS")
    total = r.fields["total"]
    if not r.balanced and total.value and r.fields["itbis"].value is None and r.items and abs(sum(i.amount for i in r.items) - total.value) <= CENT * 5:
        # Sin ITBIS en el papel y los artículos suman el total (combustible, productos exentos…): todo cuadra
        r.fields["subtotal"], r.balanced = Field_(total.value, "medium", "Calculado: los artículos suman el total"), True
    split_exempt(r.fields)
    return r


AMOUNT_KEYS = ("subtotal", "exempt", "discount", "itbis", "tip", "other_taxes", "total", "itbis_withheld", "isr_withheld")


def _combine(readings: list[Reading]) -> Reading:
    """Los montos van juntos (los de la lectura más coherente); los demás datos se votan por separado."""
    best = max(readings, key=lambda r: r.score)
    if len(readings) == 1:
        return best
    out = Reading(dict(best.fields), best.items, best.direction, best.balanced, set().union(*(r.ncfs for r in readings if r.ncfs)) if best.ncfs else set())
    for key in best.fields:
        options = [r.fields[key] for r in readings if r.fields[key].value is not None and (key != "rnc" or r.direction == best.direction)]
        if not options:
            continue
        votes = Counter(str(f.value) for f in options)
        if key in AMOUNT_KEYS:
            chosen = out.fields[key] if out.fields[key].value is not None or best.balanced else max(options, key=lambda f: LEVELS.index(f.confidence))
            if chosen.value is None:
                continue
        else:
            chosen = max(options, key=lambda f: (LEVELS.index(f.confidence), votes[str(f.value)]))
        level = LEVELS.index(chosen.confidence)
        if votes[str(chosen.value)] > 1 and level < 3 and "Calculado" not in (chosen.source or ""):
            level += 1
        elif key in ("ncf", "rnc") and len(votes) > 1 and votes[str(chosen.value)] == 1 and level == 3 and "QR" not in (chosen.source or ""):
            rival = max(LEVELS.index(f.confidence) for f in options if f.value != chosen.value)
            level = 2 if rival == 3 else 3      # dos lecturas «seguras» distintas: que lo revise la persona
        out.fields[key] = Field_(chosen.value, LEVELS[level], chosen.source)
    goal = out.fields["subtotal"].value

    def worth(items: list) -> tuple:
        fits = goal is not None and abs(sum((i.amount for i in items), Decimal(0)) - goal) <= max(TOLERANCE, goal * Decimal("0.005"))
        return (fits, sum(i.checked for i in items), len(items) if fits else 0, sum(len(i.description) for i in items))
    out.items = max((r.items for r in readings), key=worth)
    confirmed = Counter(n for r in readings for n in r.ncfs)
    out.ncfs = {n for n, count in confirmed.items() if count > 1}
    return out


def extract(text: str, *, client_rnc: str | None = None, lookup=None, today: date | None = None,
            alternates: list[str] | None = None, qr: list[str] | None = None) -> dict:
    """`lookup(rnc) -> nombre | None` consulta el directorio. `alternates`: otras lecturas de las MISMAS páginas."""
    today = today or date.today()
    code = parse_qr(qr or [], today)
    texts = [_norm(t or "")[:MAX_TEXT] for t in [text, *(alternates or [])]]
    result = _combine([_read(t, client_rnc, today, code) for t in texts if t.strip()] or [_read("", client_rnc, today, code)])
    f, warnings = result.fields, []

    if f["rnc"].value and lookup and (known := lookup(f["rnc"].value)):
        f["name"] = Field_(known, "high", "Directorio de contribuyentes")
        if f["rnc"].confidence == "low":      # no cumple el dígito verificador, pero está en el directorio: es real
            f["rnc"] = Field_(f["rnc"].value, "high", f["rnc"].source)

    sub, itbis, total = (f[k].value for k in ("subtotal", "itbis", "total"))
    extras = (f["tip"].value or 0) + (f["other_taxes"].value or 0)
    if sub is not None and itbis is not None and total is not None and abs(sub + itbis + extras - total) > TOLERANCE:
        warnings.append("Subtotal + ITBIS no coincide con el total: revisa los montos.")
    if itbis and sub and itbis / sub > Decimal("0.19"):
        warnings.append("El ITBIS supera el 18 % del subtotal: revisa los montos.")
    elif itbis and f["exempt"].value and "Calculado" in (f["exempt"].source or ""):
        warnings.append("Una parte parece exenta de ITBIS: revisa el monto exento calculado.")
    if total is None and (f["ncf"].value or f["rnc"].value):
        warnings.append("No se encontró el total.")
    if not f["ncf"].value:
        warnings.append("No se encontró el NCF.")
    if not f["rnc"].value and not (result.direction == "sale" and (f["ncf"].value or "")[:3] in ("B02", "E32")):
        warnings.append("No se encontró un RNC o cédula válido " + ("del comprador." if result.direction == "sale" else "del emisor."))
    if len(result.ncfs) > 1:
        warnings.append(f"Hay {len(result.ncfs)} comprobantes distintos en estas páginas: escanéalos por separado.")
    if f["date"].value and f["date"].value > today:
        warnings.append("La fecha leída está en el futuro: revísala.")

    ncf = f["ncf"].value or ""
    kind = "credit_note" if ncf[:3] in ("B04", "E34") else ("minor_expense" if ncf[:3] in ("B13", "E43") else "invoice")
    if kind != "credit_note" and ncf[:3] not in ("B03", "E33"):
        f["modified_ncf"] = Field_()
    return {"fields": {k: v.as_dict() for k, v in f.items()}, "items": [i.as_dict() for i in result.items], "warnings": warnings,
            "document_kind": kind, "direction": result.direction, "balanced": result.balanced, "from_qr": bool(code), "characters": len(texts[0])}
