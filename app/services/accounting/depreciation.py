"""Depreciación contable en línea recta, por meses completos transcurridos.

Reglas (documentadas porque son una decisión de política, no una norma fiscal):
- Base depreciable = costo − valor residual. Vida útil convertida a meses (mínimo 1).
- Meses transcurridos = meses COMPLETOS desde la fecha de adquisición hasta la fecha de corte. Si la
  fecha de corte es el último día de su mes, el mes cuenta completo aunque su día sea menor que el de adquisición.
- Acumulada = base × meses / meses totales (se redondea una sola vez: sin arrastrar errores mensuales).
- NO es la depreciación fiscal por categorías de la DGII.
"""
import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.services.accounting.money import q2


def months_elapsed(start: date, as_of: date) -> int:
    if as_of < start:
        return 0
    months = (as_of.year - start.year) * 12 + as_of.month - start.month
    last_day = calendar.monthrange(as_of.year, as_of.month)[1]
    if as_of.day < start.day and as_of.day != last_day:
        months -= 1
    return max(months, 0)


def total_months(useful_life_years: Decimal) -> int:
    return max(1, int((Decimal(useful_life_years) * 12).to_integral_value(ROUND_HALF_UP)))


def depreciation(*, cost: Decimal, residual: Decimal, useful_life_years: Decimal, start: date, as_of: date) -> dict:
    cost, residual = Decimal(cost), Decimal(residual)
    life = total_months(useful_life_years)
    depreciable = cost - residual
    months = min(months_elapsed(start, as_of), life)
    accumulated = q2(depreciable * months / life)
    return {
        "depreciable_base": q2(depreciable),
        "monthly_depreciation": q2(depreciable / life),
        "total_months": life,
        "months_elapsed": months,
        "accumulated_depreciation": accumulated,
        "book_value": q2(cost - accumulated),
        "fully_depreciated": months >= life,
    }


def accumulated_at(asset, as_of: date) -> Decimal:
    return depreciation(
        cost=asset.cost, residual=asset.residual_value, useful_life_years=asset.useful_life_years,
        start=asset.acquisition_date, as_of=as_of,
    )["accumulated_depreciation"]


def period_depreciation(asset, date_from: date | None, date_to: date) -> Decimal:
    end = accumulated_at(asset, date_to)
    start = accumulated_at(asset, date_from - timedelta(days=1)) if date_from else Decimal("0.00")
    return q2(end - start)
