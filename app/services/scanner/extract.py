"""Lectura de facturas dominicanas a partir del texto que reconoce el OCR (el OCR corre en el navegador).

No inventa nada: devuelve cada dato con su «confianza» y el fragmento de texto de donde salió, para que la persona lo
revise antes de guardar. Reconoce:
- NCF (B + 2 + 8 dígitos) y e-CF (E + 2 + 10), corrigiendo confusiones típicas del OCR (O→0, I/l→1, S→5…).
- RNC (9 dígitos) y cédula (11), validando su dígito verificador; descarta el RNC del cliente activo (el comprador).
- Fecha (dd/mm/aaaa, dd-mm-aa, aaaa-mm-dd, «15 de marzo de 2026»).
- Subtotal, ITBIS, total y propina legal, en formato 1,234.56 o 1.234,56.
- Nombre del emisor: el del directorio de contribuyentes si conocemos el RNC; si no, la primera línea con letras.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

MAX_TEXT = 100_000

MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "S": "5", "s": "5",
                            "B": "8", "Z": "2", "G": "6"})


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


# ---------------------------------------------------------------- utilidades
def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace(" ", " ")


def _fold(text: str) -> str:
    raw = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return raw.lower()


def parse_amount(raw: str) -> Decimal | None:
    """«1,234.56» / «1.234,56» / «RD$ 1 234.56» / «1234» → Decimal con 2 decimales."""
    s = re.sub(r"[^\d.,-]", "", raw.replace(" ", ""))
    if not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = f"{head.replace(',', '')}.{tail}" if len(tail) == 2 else s.replace(",", "")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3):
        s = s.replace(".", "")
    try:
        value = Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return value if Decimal("0") <= value < Decimal("100000000000") else None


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
class Extraction:
    fields: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- campos
_NCF_RE = re.compile(r"(?<![A-Z0-9])([BE])\s*([0-9OIlSDQ|]{2})\s*([0-9OIlSDQBZG|][0-9OIlSDQBZG|\s-]{7,13})")


def find_ncf(text: str) -> Field_:
    best = Field_()
    for m in _NCF_RE.finditer(text.upper().replace("NCF:", "NCF ")):
        series, kind, seq = m.group(1), m.group(2).translate(_DIGIT_FIX), re.sub(r"[\s-]", "", m.group(3)).translate(_DIGIT_FIX)
        length = 8 if series == "B" else 10
        if len(seq) < length or not (kind + seq[:length]).isdigit():
            continue
        ncf = series + kind + seq[:length]
        context = text[max(0, m.start() - 30):m.start()].upper()
        confidence = "high" if ("NCF" in context or "COMPROBANTE" in context or "E-NCF" in context) else "medium"
        if best.value is None or (confidence == "high" and best.confidence != "high"):
            best = Field_(ncf, confidence, m.group(0).strip())
    return best


# 9 u 11 dígitos con guiones o espacios sueltos entre ellos (1-01-54137-7, 001-1234567-8, 101541377…)
_ID_RE = re.compile(r"(?<![\d-])(\d(?:[ -]?\d){8,10})(?![\d])")


def find_ids(text: str, exclude: set[str]) -> list[Field_]:
    """RNC y cédulas válidos, en orden de aparición; los que siguen a «RNC»/«Cédula» van primero."""
    found: list[Field_] = []
    seen = set()
    for m in _ID_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(1))
        if digits in seen or digits in exclude:
            continue
        ok = valid_rnc(digits) if len(digits) == 9 else valid_cedula(digits) if len(digits) == 11 else False
        context = _fold(text[max(0, m.start() - 25):m.start()])
        labelled = "rnc" in context or "cedula" in context or "ced." in context
        if not ok and not labelled:
            continue      # un número suelto que no pasa el dígito verificador no es un RNC
        seen.add(digits)
        # Algunos RNC reales (p. ej. series 30…) no siguen el dígito verificador: junto a «RNC» se aceptan con
        # confianza baja para que la persona los revise.
        found.append(Field_(digits, ("high" if labelled else "medium") if ok else "low", m.group(1)))
    found.sort(key=lambda f: {"high": 0, "medium": 1}.get(f.confidence, 2))
    return found


_DATE_NUM = re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})(?!\d)|(?<!\d)(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})(?!\d)")
_DATE_TXT = re.compile(r"(\d{1,2})\s+de\s+([a-z]+)\s+(?:de|del)\s+(\d{4})")


def find_date(text: str, today: date | None = None) -> Field_:
    today = today or date.today()
    candidates: list[tuple[int, date, str]] = []
    for m in _DATE_NUM.finditer(text):
        try:
            if m.group(4):
                d = date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
            else:
                year = int(m.group(3))
                year += 2000 if year < 100 else 0
                d = date(year, int(m.group(2)), int(m.group(1)))      # formato dominicano: día/mes/año
        except ValueError:
            continue
        context = _fold(text[max(0, m.start() - 30):m.start()])
        score = 2 if ("fecha" in context and "venc" not in context) else (0 if "venc" in context else 1)
        candidates.append((score, d, m.group(0)))
    for m in _DATE_TXT.finditer(_fold(text)):
        month = MONTHS.get(m.group(2))
        if month:
            try:
                candidates.append((2, date(int(m.group(3)), month, int(m.group(1))), m.group(0)))
            except ValueError:
                pass
    candidates = [c for c in candidates if date(2000, 1, 1) <= c[1] <= date(today.year + 1, 12, 31)]
    if not candidates:
        return Field_()
    score, d, raw = max(candidates, key=lambda c: c[0])
    return Field_(d, "high" if score == 2 else "medium", raw)


_AMOUNT = r"(?:RD\$|\$|DOP)?\s*(-?\d[\d.,\s]*\d|\d)"
LABELS = {
    "total": [r"total\s+a\s+pagar", r"monto\s+total", r"total\s+general", r"gran\s+total", r"(?<!sub)(?<!sub\s)total(?!\s*itbis)"],
    "itbis": [r"itbis\s*(?:\(?\s*18\s*%\s*\)?|18%)?", r"i\.t\.b\.i\.s\.?", r"impuesto"],
    "subtotal": [r"sub\s*-?\s*total", r"monto\s+gravado", r"base\s+imponible", r"valor\s+neto"],
    "tip": [r"propina\s+legal", r"10\s*%\s*(?:de\s+)?(?:ley|servicio)", r"servicio\s+10\s*%"],
}


def find_amount(lines: list[str], kind: str) -> Field_:
    best = Field_()
    for line in lines:
        folded = _fold(line)
        for i, label in enumerate(LABELS[kind]):
            m = re.search(label + r"[^\d\n]{0,25}" + _AMOUNT, folded)
            if not m:
                continue
            raw = m.group(m.lastindex)
            value = parse_amount(raw)
            if value is None or value == 0 and kind != "tip":
                continue
            confidence = "high" if i == 0 else "medium"
            # Para el total se prefiere el valor más alto de las etiquetas más fuertes (el «total a pagar»)
            if (best.value is None or confidence == "high" and best.confidence != "high"
                    or kind == "total" and confidence == best.confidence and value > best.value):
                best = Field_(value, confidence, line.strip()[:120])
    return best


def find_name(lines: list[str]) -> Field_:
    for line in lines[:8]:
        clean = line.strip(" .:-*|")
        letters = sum(c.isalpha() for c in clean)
        if letters >= 4 and letters >= len(clean) * 0.6 and not re.search(r"(?i)factura|rnc|ncf|fecha|tel|valida|comprobante", clean):
            return Field_(clean[:200], "low", clean[:120])
    return Field_()


def extract(text: str, *, client_rnc: str | None = None, lookup=None, today: date | None = None) -> dict:
    """`lookup(rnc) -> nombre | None` consulta el directorio de contribuyentes."""
    text = _norm(text or "")[:MAX_TEXT]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    out = Extraction()
    ids = find_ids(text, {client_rnc} if client_rnc else set())
    rnc = ids[0] if ids else Field_()
    out.fields["rnc"] = rnc
    out.fields["ncf"] = find_ncf(text)
    out.fields["date"] = find_date(text, today)
    for kind in ("subtotal", "itbis", "total", "tip"):
        out.fields[kind] = find_amount(lines, kind)

    name = Field_()
    if rnc.value and lookup:
        known = lookup(rnc.value)
        if known:
            name = Field_(known, "high", "Directorio de contribuyentes")
    out.fields["name"] = name if name.value else find_name(lines)

    sub, itbis, total, tip = (out.fields[k].value for k in ("subtotal", "itbis", "total", "tip"))
    if total is None and sub is not None:
        out.fields["total"] = Field_(sub + (itbis or 0) + (tip or 0), "low", "Calculado: subtotal + ITBIS + propina")
        total = out.fields["total"].value
    if sub is None and total is not None:
        out.fields["subtotal"] = Field_(total - (itbis or 0) - (tip or 0), "low", "Calculado: total − ITBIS − propina")
        sub = out.fields["subtotal"].value
    if sub is not None and itbis is not None and total is not None:
        if abs(sub + itbis + (tip or 0) - total) > Decimal("1.00"):
            out.warnings.append("Subtotal + ITBIS no coincide con el total: revisa los montos.")
    if itbis and sub and not (Decimal("0.10") <= itbis / sub <= Decimal("0.19")):
        out.warnings.append("El ITBIS no es el 16 % o 18 % del subtotal: revisa si hay partes exentas.")
    if not out.fields["ncf"].value:
        out.warnings.append("No se encontró el NCF.")
    if not rnc.value:
        out.warnings.append("No se encontró un RNC o cédula válido del emisor.")

    note = out.fields["ncf"].value or ""
    kind = "credit_note" if note[:3] in ("B04", "E34") else ("minor_expense" if note[:3] in ("B13", "E43") else "invoice")
    return {"fields": {k: v.as_dict() for k, v in out.fields.items()}, "warnings": out.warnings, "document_kind": kind,
            "characters": len(text)}
