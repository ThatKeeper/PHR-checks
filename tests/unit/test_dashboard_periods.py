from datetime import date

from app.services.dashboard.periods import add_months, bucket_key, buckets, last_day_of_month, previous_period


def test_add_months_clamps_day():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 15), -2) == date(2025, 11, 15)
    assert add_months(date(2026, 12, 1), 1) == date(2027, 1, 1)


def test_previous_period_for_calendar_months_and_years():
    assert previous_period(date(2026, 3, 1), date(2026, 3, 31)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert previous_period(date(2026, 1, 1), date(2026, 12, 31)) == (date(2025, 1, 1), date(2025, 12, 31))
    assert previous_period(date(2026, 1, 1), date(2026, 3, 31)) == (date(2025, 10, 1), date(2025, 12, 31))
    assert previous_period(date(2026, 2, 1), date(2026, 2, 28)) == (date(2026, 1, 1), date(2026, 1, 31))


def test_previous_period_for_arbitrary_ranges_uses_same_number_of_days():
    assert previous_period(date(2026, 3, 10), date(2026, 3, 19)) == (date(2026, 2, 28), date(2026, 3, 9))
    assert previous_period(None, date(2026, 3, 1)) is None
    assert previous_period(date(2026, 3, 1), None) is None


def test_monthly_buckets_are_contiguous_and_clipped():
    gran, cells = buckets(date(2026, 1, 15), date(2026, 3, 10))
    assert gran == "month" and [c["key"] for c in cells] == ["2026-01", "2026-02", "2026-03"]
    assert cells[0]["from"] == date(2026, 1, 15) and cells[0]["to"] == date(2026, 1, 31)
    assert cells[1]["from"] == date(2026, 2, 1) and cells[1]["to"] == date(2026, 2, 28)
    assert cells[2]["to"] == date(2026, 3, 10)


def test_yearly_buckets_when_range_exceeds_36_months():
    gran, cells = buckets(date(2020, 1, 1), date(2026, 6, 30))
    assert gran == "year" and [c["key"] for c in cells] == [str(y) for y in range(2020, 2027)]
    assert cells[-1]["to"] == date(2026, 6, 30)
    assert bucket_key(date(2024, 5, 6), "year") == "2024" and bucket_key(date(2024, 5, 6), "month") == "2024-05"
    assert last_day_of_month(date(2024, 2, 10)) == date(2024, 2, 29)
