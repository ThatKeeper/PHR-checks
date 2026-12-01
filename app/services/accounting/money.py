"""Aritmética monetaria: Decimal siempre, redondeo comercial a centavos (ROUND_HALF_UP)."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def q2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def D(value) -> Decimal:
    """Convierte resultados de la base (None, float en SQLite, Decimal) a Decimal con 2 decimales."""
    return ZERO if value is None else q2(Decimal(str(value)))


def scalar_sum(db: Session, column, *where) -> Decimal:
    return D(db.scalar(select(func.sum(column)).where(*where)))


def date_filters(column, date_from: date | None, date_to: date | None) -> list:
    clauses = []
    if date_from:
        clauses.append(column >= date_from)
    if date_to:
        clauses.append(column <= date_to)
    return clauses
