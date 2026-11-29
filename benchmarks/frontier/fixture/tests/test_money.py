from decimal import Decimal

import pytest

from stockroom.errors import CurrencyMismatch, ValidationError
from stockroom.money import Money, quantize, total


@pytest.mark.parametrize("raw,expected", [
    ("1.005", "1.01"), ("1.015", "1.02"), ("2.675", "2.68"), ("0.125", "0.13"),
    ("10", "10.00"), ("-1.005", "-1.01"), ("99.995", "100.00"),
])
def test_half_up_rounding(raw, expected):
    assert Money(raw).to_decimal() == Decimal(expected)


@pytest.mark.parametrize("raw,expected", [("100.5", "101"), ("100.4", "100"), ("0.5", "1")])
def test_zero_decimal_currency(raw, expected):
    assert Money(raw, "JPY").to_decimal() == Decimal(expected)


def test_quantize_direct():
    assert quantize(Decimal("3.14159"), "EUR") == Decimal("3.14")


def test_unsupported_currency():
    with pytest.raises(ValidationError):
        Money("1", "XYZ")


def test_arithmetic():
    assert Money("1.10") + Money("2.20") == Money("3.30")
    assert Money("5") - Money("0.01") == Money("4.99")
    assert Money("19.99") * 3 == Money("59.97")
    assert 2 * Money("0.50") == Money("1.00")
    assert -Money("2") == Money("-2")


def test_multiplying_by_fraction_rounds_half_up():
    assert Money("10.00") * Decimal("0.0725") == Money("0.73")
    assert Money("0.10") * Decimal("0.25") == Money("0.03")


def test_currency_mismatch():
    with pytest.raises(CurrencyMismatch):
        Money("1", "USD") + Money("1", "EUR")
    with pytest.raises(CurrencyMismatch):
        Money("1", "USD") < Money("2", "GBP")


def test_money_times_money_rejected():
    with pytest.raises(TypeError):
        Money("1") * Money("2")


def test_comparisons():
    assert Money("1") < Money("2") <= Money("2") < Money("3")
    assert Money("3") > Money("2") >= Money("2")


@pytest.mark.parametrize("text,expected", [("$1,234.50", "1234.50"), (" 7 ", "7.00"), ("0.004", "0.00")])
def test_parse(text, expected):
    assert Money.parse(text).to_decimal() == Decimal(expected)


@pytest.mark.parametrize("amount,ratios,expected", [
    ("100.00", [1, 1, 1], ["33.34", "33.33", "33.33"]),
    ("0.05", [1, 1], ["0.03", "0.02"]),
    ("10.00", [3, 1], ["7.50", "2.50"]),
    ("1.00", [0, 1], ["0.00", "1.00"]),
])
def test_allocate(amount, ratios, expected):
    parts = Money(amount).allocate(ratios)
    assert [p.to_decimal() for p in parts] == [Decimal(e) for e in expected]
    assert total(parts) == Money(amount)


def test_allocate_rejects_bad_ratios():
    with pytest.raises(ValidationError):
        Money("1").allocate([])
    with pytest.raises(ValidationError):
        Money("1").allocate([0, 0])


@pytest.mark.parametrize("money,text", [
    (Money("1234.5"), "$1,234.50"), (Money("-3"), "-$3.00"), (Money("1000", "JPY"), "¥1,000"),
    (Money("2.5", "EUR"), "€2.50"), (Money("9.99", "GBP"), "£9.99"),
])
def test_format(money, text):
    assert money.format() == text
    assert str(money) == text


def test_total_and_zero():
    assert total([]) == Money.zero()
    assert total([Money("1"), Money("2.5")]) == Money("3.50")
    assert Money.zero("EUR").is_zero()
