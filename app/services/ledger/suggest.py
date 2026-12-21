"""Entiende un gasto escrito como texto libre: «Combustible del camión 2,500 con tarjeta ayer».

Son reglas transparentes (sin servicios externos): detecta el importe, la fecha y la forma de pago, y sugiere la cuenta
y el tipo de gasto del 606. La persona siempre lo revisa en el formulario antes de guardar.
"""
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal

from app.services.scanner.amounts import parse_amount

# (palabras, cuenta del catálogo, tipo de bienes y servicios del 606). Gana la primera regla que coincida.
RULES = [
    (r"multa|recargo|sancion|mora dgii|no deducible|donacion|regalo personal", "7.1.04", "02"),
    (r"interes|comision(?:es)? banc|cargo banc|sobregiro|0[.,]15|diferencia cambiaria|prestamo", "7.1.03", "07"),
    (r"harina|leche|azucar|aceite|levadura|condimento|materia prima|insumo|ingrediente", "5.1.01", "09"),
    (r"empaque|envase|etiqueta|funda|caja[s]? de carton|film", "5.1.02", "09"),
    (r"(?:nomina|sueldo|salario|horas? extra|jornal).*(?:planta|produccion|linea)", "5.1.03", "01"),
    (r"mantenimiento de (?:maquin|equipo|horno|caldera)|repuesto|fumigacion|sanea|gas industrial|laboratorio|control de calidad", "5.1.04", "02"),
    (r"flete|transporte|combustible|gasolina|gasoil|diesel|peaje|delivery|envio|publicidad|promocion|degustacion|comision(?:es)? de venta|marketing", "7.1.01", "02"),
    (r"nomina|sueldo|salario|regalia|vacaciones|bonificacion|tss|infotep|prestaciones", "7.1.02", "01"),
    (r"alquiler|renta de|arrendamiento", "7.1.02", "03"),
    (r"seguro|poliza", "7.1.02", "11"),
    (r"representacion|almuerzo|cena|restaurante|comida", "7.1.02", "05"),
    (r"luz|electric|edeeste|edesur|edenorte|agua|caasd|internet|telefono|claro|altice|honorario|abogad|contab|papeleria|"
     r"material(?:es)? de oficina|limpieza|suscripcion|software|reparacion|servicio", "7.1.02", "02"),
]
METHODS = [(r"tarjeta|visa|mastercard", "03"), (r"transferencia|cheque|deposito|banco", "02"), (r"a credito|fiado|por pagar", "04"), (r"efectivo|caja chica|cash", "01")]
_NUMBER = re.compile(r"(?:rd\$|\$|dop)?\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{1,2})?)\s*(mil\b|k\b)?(?:\s*(?:pesos|dop))?", re.I)
_DATE = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?(?!\d)")


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def classify(text: str) -> dict:
    folded = fold(text)
    for pattern, code, purchase_class in RULES:
        if re.search(rf"\b(?:{pattern})", folded):
            return {"account_code": code, "purchase_class": purchase_class}
    return {"account_code": None, "purchase_class": None}


def _date(text: str, today: date) -> tuple[date | None, str]:
    for pattern, days in ((r"\b(?:antier|anteayer)\b", 2), (r"\bayer\b", 1), (r"\bhoy\b", 0)):
        if re.search(pattern, fold(text)):
            return today - timedelta(days=days), re.sub(pattern, " ", text, flags=re.I)
    m = _DATE.search(text)
    if m:
        year = int(m.group(3) or today.year)
        try:
            found = date(year + 2000 if year < 100 else year, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None, text
        if not m.group(3) and found > today:      # «28/12» escrito en enero es del año pasado
            found = found.replace(year=found.year - 1)
        return found, text[:m.start()] + " " + text[m.end():]
    return None, text


def parse_expense(text: str, today: date) -> dict:
    """{concept, amount, date, payment_method, account_code, purchase_class}; lo que no se detecta va en None."""
    raw = " ".join(text.split())
    when, rest = _date(raw, today)
    amount, span = None, None
    candidates = list(_NUMBER.finditer(rest))
    if candidates:
        # Con «RD$»/«pesos»/separador de miles es más probable que sea el importe; si no, el último número
        def weight(m):
            return (bool(re.search(r"\$|dop|pesos", m.group(0), re.I)), bool(re.search(r"[.,]\d", m.group(1)) or m.group(2)), m.start())
        best = max(candidates, key=weight)
        value = parse_amount(best.group(1))
        if value is not None and value > 0:
            amount = value * 1000 if best.group(2) else value
            span = best.span()
    if span:
        rest = rest[:span[0]] + " " + rest[span[1]:]
    method = None
    for pattern, code in METHODS:
        m = re.search(rf"\b(?:(?:con|en|por|pagad[oa](?: con| en| por)?)\s+)?(?:{pattern})\b", fold(rest))
        if m and len(fold(rest)) == len(rest):
            method, rest = code, rest[:m.start()] + " " + rest[m.end():]
            break
        if m:
            method = code
            break
    concept = re.sub(r"\s+", " ", rest).strip(" .,;:-")
    concept = re.sub(r"(?i)\s+(?:por|de|en|con|a|el|del)$", "", concept)
    return {"concept": (concept[:1].upper() + concept[1:])[:300] or None, "amount": amount.quantize(Decimal("0.01")) if amount is not None else None,
            "date": when, "payment_method": method, **classify(raw)}
