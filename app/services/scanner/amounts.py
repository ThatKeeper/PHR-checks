"""Importes tal como aparecen en las facturas (con los errores típicos del OCR)."""
import re
from decimal import Decimal, InvalidOperation

MAX = Decimal("100000000000")
_CONFUSED = str.maketrans({"O": "0", "o": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "S": "5", "s": "5", "B": "8", "Z": "2"})


def parse_amount(raw: str) -> Decimal | None:
    """«1,234.56» / «1.234,56» / «RD$ 1 234.56» / «1234» / «2,36O.0O» → Decimal con 2 decimales."""
    text = re.sub(r"(?i)rd\s*\$|dop|us\s*\$|\$", " ", raw).strip()
    text = re.sub(r"[.,\s-]+$", "", text)
    if re.search(r"\d", text) and re.fullmatch(r"[\dOoQIl|SsBZ.,\s-]+", text):
        text = text.translate(_CONFUSED)
    s = re.sub(r"[^\d.,-]", "", text)
    if not re.search(r"\d", s):
        return None
    negative, s = s.startswith("-"), s.strip("-.,").replace("-", "")
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = f"{head.replace(',', '')}.{tail}" if len(tail) == 2 else s.replace(",", "")
    elif s.count(".") > 1:     # 1.234.567 (miles) o 1.234.56 (el OCR leyó la coma de miles como punto)
        head, _, tail = s.rpartition(".")
        s = f"{head.replace('.', '')}.{tail}" if len(tail) == 2 else s.replace(".", "")
    elif s.count(".") == 1 and len(s.rpartition(".")[2]) == 3:
        s = s.replace(".", "")
    try:
        value = Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return value if not negative and Decimal(0) <= value < MAX else None
