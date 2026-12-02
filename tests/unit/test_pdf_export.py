from datetime import date, datetime, timezone
from decimal import Decimal as D
from io import BytesIO

from pypdf import PdfReader

from app.services.exports.pdf import fmt_date, fmt_money, fmt_qty, pdf_safe, quotation_pdf, statements_pdf


def _line(key, label, amount, formula, kind="derived"):
    return {"key": key, "label": label, "amount": D(amount), "formula": formula, "kind": kind}


def _data(balanced=True):
    income = {"lines": [_line("revenue", "Ingresos por ventas", "1000.00", "Σ ventas del período", "recorded"),
                        _line("profit_before_tax", "Utilidad antes de impuesto", "600.00", "Ingresos − Compras − Gastos")],
              "notes": ["No incluye ISR."]}
    balance = {"as_of": date(2026, 12, 31), "assets": [_line("cash", "Efectivo", "600.00", "Σ entradas − Σ salidas", "recorded")],
               "total_assets": D("600.00"), "liabilities": [], "total_liabilities": D("0"),
               "equity": [_line("e", "Resultado", "600.00", "x")], "total_equity": D("600.00"),
               "difference": D("0.00") if balanced else D("-25.50"), "balanced": balanced, "notes": ["El balance NO se fuerza a cuadrar."]}
    return {"generated_at": datetime(2026, 12, 1, 16, 5, tzinfo=timezone.utc), "period": {"date_from": None, "date_to": date(2026, 12, 31)},
            "income_statement": income, "balance_sheet": balance}


def _text(pdf: bytes) -> str:
    return " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


def test_statements_pdf_is_a_valid_pdf_with_key_data():
    pdf = statements_pdf({"legal_name": "Ñandú SRL", "rnc": "101010101"}, _data())
    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    for expected in ("Estados financieros", "Ñandú SRL", "101010101", "RD$ 1,000.00", "RD$ 600.00", "31/12/2026", "El balance cuadra", "01/12/2026 12:05"):
        assert expected in text
    assert "Página 1 de" in text


def test_statements_pdf_shows_imbalance_instead_of_hiding_it():
    text = _text(statements_pdf({"legal_name": "X", "rnc": "1"}, _data(balanced=False)))
    assert "Descuadre de -RD$ 25.50" in text and "El balance cuadra" not in text


def test_markup_in_user_data_is_not_interpreted():
    evil = '<b>SRL</b> <img src="/etc/passwd"/> <font color="red">x</font>'
    text = _text(statements_pdf({"legal_name": evil, "rnc": "1"}, _data()))
    assert "<b>SRL</b>" in text and '<img src="/etc/passwd"/>' in text   # literal, no interpretado


def test_quotation_pdf_totals_and_items():
    q = {"quotation_number": "COT-001", "issue_date": "2026-03-01", "valid_until": None, "status": "borrador", "subtotal": "3000.00",
         "tax_amount": "540.00", "total": "3540.00", "notes": "Pago a 30 días", "items": [
             {"description": "Servicio ≥ mensual", "quantity": "1.500", "unit_price": "2000.00", "line_total": "3000.00"}]}
    text = _text(quotation_pdf({"legal_name": "Cliente SRL", "rnc": "131313131"}, q))
    for expected in ("Cotización COT-001", "RD$ 3,540.00", "RD$ 540.00", "01/03/2026", "Pago a 30 días", "provisional"):
        assert expected in text
    assert "1.5" in text


def test_quotation_without_items_still_renders():
    q = {"quotation_number": "C", "issue_date": "2026-03-01", "status": "x", "subtotal": "0", "tax_amount": "0", "total": "0", "items": []}
    assert quotation_pdf({"legal_name": "A", "rnc": "1"}, q).startswith(b"%PDF")


def test_formatting_helpers():
    assert fmt_money(D("-1234.565")) == "-RD$ 1,234.57" and fmt_money(None) == "RD$ 0.00"
    assert fmt_qty("10.000") == "10" and fmt_qty("0.250") == "0.25"
    assert fmt_date("2026-02-03") == "03/02/2026" and fmt_date(None) == "-"
    assert pdf_safe("Σ − ≥ ñ é \x00") .startswith("Suma de  - >= ñ é")
    assert "\x00" not in pdf_safe("a\x00b") and pdf_safe("日本") == "??"
