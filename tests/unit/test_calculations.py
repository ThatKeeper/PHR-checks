from datetime import date
from decimal import Decimal as D

import pytest

from app.core.errors import ValidationFailed
from app.services.accounting.depreciation import depreciation, months_elapsed, period_depreciation, total_months
from app.services.transactions import derive_amounts
from app.services.validators import normalize_ncf, normalize_rnc

RATE18 = D("18.00")


def _derive(**kw):
    base = dict(taxable=D("1000.00"), treatment="rate", rate=None, manual_itbis=None, exempt=D("0"), default_rate=RATE18)
    base.update(kw)
    return derive_amounts(**base)


def test_itbis_default_rate():
    assert _derive() == {"itbis_rate": RATE18, "itbis_amount": D("180.00"), "total_amount": D("1180.00")}


def test_itbis_explicit_rate_overrides_default():
    r = _derive(rate=D("16"))
    assert r["itbis_amount"] == D("160.00") and r["itbis_rate"] == D("16")


def test_itbis_rounds_half_up_to_cents():
    assert _derive(taxable=D("10.05"))["itbis_amount"] == D("1.81")  # 1.809
    assert _derive(taxable=D("0.25"), rate=D("10"))["itbis_amount"] == D("0.03")  # 0.025 → 0.03


def test_exempt_and_manual_treatments():
    assert _derive(treatment="exempt") == {"itbis_rate": None, "itbis_amount": D("0.00"), "total_amount": D("1000.00")}
    m = _derive(treatment="manual", manual_itbis=D("95.50"), exempt=D("20"))
    assert m["itbis_amount"] == D("95.50") and m["total_amount"] == D("1115.50") and m["itbis_rate"] is None
    with pytest.raises(ValidationFailed):
        _derive(treatment="manual")


def test_negative_base_for_credit_notes():
    assert _derive(taxable=D("-500.00"))["total_amount"] == D("-590.00")


# ---------------------------------------------------------------- depreciación
def test_months_elapsed_rules():
    assert months_elapsed(date(2026, 1, 15), date(2026, 2, 14)) == 0
    assert months_elapsed(date(2026, 1, 15), date(2026, 2, 15)) == 1
    assert months_elapsed(date(2026, 1, 31), date(2026, 2, 28)) == 1  # último día del mes cuenta completo
    assert months_elapsed(date(2026, 3, 10), date(2026, 1, 1)) == 0  # antes de adquirirse
    assert months_elapsed(date(2025, 1, 1), date(2026, 1, 1)) == 12


def test_straight_line_depreciation():
    kw = dict(cost=D("36000.00"), residual=D("0"), useful_life_years=D("3"), start=date(2026, 1, 1))
    assert total_months(D("3")) == 36 and total_months(D("2.5")) == 30
    d = depreciation(**kw, as_of=date(2026, 12, 31))
    assert d["monthly_depreciation"] == D("1000.00") and d["months_elapsed"] == 11
    assert d["accumulated_depreciation"] == D("11000.00") and d["book_value"] == D("25000.00")
    done = depreciation(**kw, as_of=date(2035, 1, 1))
    assert done["accumulated_depreciation"] == D("36000.00") and done["book_value"] == D("0.00") and done["fully_depreciated"]
    assert depreciation(**kw, as_of=date(2025, 12, 31))["accumulated_depreciation"] == D("0.00")


def test_residual_value_is_never_depreciated():
    d = depreciation(cost=D("10000"), residual=D("1000"), useful_life_years=D("1"), start=date(2026, 1, 1), as_of=date(2030, 1, 1))
    assert d["accumulated_depreciation"] == D("9000.00") and d["book_value"] == D("1000.00")


def test_accumulated_is_rounded_once_not_per_month():
    d = depreciation(cost=D("1000"), residual=D("0"), useful_life_years=D("1"), start=date(2026, 1, 1), as_of=date(2026, 12, 1))
    assert d["accumulated_depreciation"] == D("916.67")  # 1000 × 11/12


def test_period_depreciation_is_difference_of_accumulated():
    class A:
        cost, residual_value, useful_life_years, acquisition_date = D("12000"), D("0"), D("1"), date(2026, 1, 1)

    assert period_depreciation(A, date(2026, 4, 1), date(2026, 6, 30)) == D("3000.00")  # al 30-jun: 5 meses; al 31-mar: 2 meses


# ---------------------------------------------------------------- validadores
def test_rnc_normalization():
    assert normalize_rnc("1-01-01010-1") == "101010101"
    assert normalize_rnc("001 1234567 8") == "00112345678"
    for bad in ("12345", "ABC123456", "1234567890", ""):
        with pytest.raises(ValidationFailed):
            normalize_rnc(bad)


def test_ncf_normalization():
    assert normalize_ncf("b0100000001") == "B0100000001"
    assert normalize_ncf("  ") is None and normalize_ncf(None) is None
    with pytest.raises(ValidationFailed):
        normalize_ncf("B01")
