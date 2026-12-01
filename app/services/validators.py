"""Validaciones y normalizaciones compartidas. Reglas mínimas, sin inventar reglas fiscales."""
import re

from app.core.errors import ValidationFailed

_NCF_RE = re.compile(r"^[A-Z0-9]{11,19}$")


def normalize_rnc(raw: str, field: str = "rnc") -> str:
    """Deja solo dígitos. Acepta 9 dígitos (RNC) u 11 (cédula). No verifica dígito de control."""
    value = re.sub(r"[\s\-]", "", raw or "")
    if not value.isdigit() or len(value) not in (9, 11):
        raise ValidationFailed(field, "Debe tener 9 dígitos (RNC) u 11 (cédula), solo números.")
    return value


def normalize_ncf(raw: str | None, field: str = "ncf") -> str | None:
    if raw is None or not raw.strip():
        return None
    value = re.sub(r"[\s\-]", "", raw).upper()
    if not _NCF_RE.match(value):
        raise ValidationFailed(field, "El NCF debe tener entre 11 y 19 letras o números.")
    return value


def blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None
