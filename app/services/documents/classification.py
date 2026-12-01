"""Clasificación por REGLAS configurables (palabras del nombre y/o extensión). No hay OCR ni IA:
el resultado es siempre una SUGERENCIA que el administrador confirma."""
import unicodedata

DEFAULT_RULES = [
    {"category": "facturas", "keywords": ["factura", "invoice", "ncf"], "extensions": []},
    {"category": "comprobantes", "keywords": ["comprobante", "recibo", "voucher"], "extensions": []},
    {"category": "contratos", "keywords": ["contrato", "acuerdo"], "extensions": []},
    {"category": "estados-bancarios", "keywords": ["estado de cuenta", "extracto", "banco", "bancario"], "extensions": []},
    {"category": "reportes", "keywords": ["reporte", "informe", "balance"], "extensions": []},
    {"category": "cotizaciones", "keywords": ["cotizacion", "presupuesto", "proforma"], "extensions": []},
    {"category": "documentos-legales", "keywords": ["legal", "acta", "registro mercantil", "poder"], "extensions": []},
]


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def suggest_category(filename: str, extension: str, rules: list[dict]) -> str | None:
    """Devuelve el slug de la primera regla que coincide, o None."""
    name = _plain(filename)
    for rule in rules:
        keywords = [_plain(k) for k in rule.get("keywords", []) if k]
        extensions = [e.lower().lstrip(".") for e in rule.get("extensions", []) if e]
        keyword_ok = any(k in name for k in keywords) if keywords else True
        extension_ok = extension in extensions if extensions else True
        if (keywords or extensions) and keyword_ok and extension_ok:
            return rule.get("category")
    return None


def validate_rules(rules) -> list[dict]:
    """Normaliza reglas recibidas del usuario; lanza ValueError si la forma no es válida."""
    if not isinstance(rules, list) or len(rules) > 50:
        raise ValueError("Las reglas deben ser una lista de hasta 50 elementos.")
    out = []
    for r in rules:
        category = str(r.get("category", "")).strip()
        keywords = [str(k).strip() for k in r.get("keywords", []) if str(k).strip()]
        extensions = [str(e).strip().lower().lstrip(".") for e in r.get("extensions", []) if str(e).strip()]
        if not category or not (keywords or extensions) or len(keywords) > 20 or len(extensions) > 10:
            raise ValueError("Cada regla necesita una categoría y al menos una palabra o extensión.")
        out.append({"category": category, "keywords": keywords, "extensions": extensions})
    return out
