"""Fechas del dashboard: período anterior comparable y cubetas (meses o años)."""
import calendar
from datetime import date, timedelta

MAX_MONTHLY_BUCKETS = 36


def last_day_of_month(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    index = d.year * 12 + (d.month - 1) + n
    year, month = divmod(index, 12)
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1]))


def previous_period(date_from: date | None, date_to: date | None) -> tuple[date, date] | None:
    """Período inmediatamente anterior y comparable. Si el período son meses calendario completos
    (p. ej. un mes o un año), el anterior también lo es; si no, se usa la misma cantidad de días."""
    if not (date_from and date_to):
        return None
    prev_to = date_from - timedelta(days=1)
    if date_from.day == 1 and date_to == last_day_of_month(date_to):
        months = (date_to.year - date_from.year) * 12 + date_to.month - date_from.month + 1
        return add_months(date_from, -months), prev_to
    days = (date_to - date_from).days + 1
    return prev_to - timedelta(days=days - 1), prev_to


def buckets(date_from: date, date_to: date) -> tuple[str, list[dict]]:
    """Cubetas contiguas que cubren [date_from, date_to]. Mensuales; anuales si pasan de 36 meses."""
    months = (date_to.year - date_from.year) * 12 + date_to.month - date_from.month + 1
    granularity = "month" if months <= MAX_MONTHLY_BUCKETS else "year"
    out, cursor = [], date_from
    while cursor <= date_to:
        if granularity == "month":
            key, end = f"{cursor.year}-{cursor.month:02d}", last_day_of_month(cursor)
        else:
            key, end = str(cursor.year), date(cursor.year, 12, 31)
        out.append({"key": key, "from": cursor, "to": min(end, date_to)})
        cursor = end + timedelta(days=1)
    return granularity, out


def bucket_key(d: date, granularity: str) -> str:
    return f"{d.year}-{d.month:02d}" if granularity == "month" else str(d.year)
