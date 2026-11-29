from decimal import Decimal

import pytest

from stockroom.errors import UnknownRegion
from stockroom.money import Money
from stockroom import tax


@pytest.mark.parametrize("region,expected", [
    ("US-CA", "0.0725"), ("us-ca", "0.0725"), (" us_ny ", "0.04"), ("gb", "0.20"), ("CA-QC", "0.14975"),
])
def test_rate_lookup_normalizes(region, expected):
    assert tax.rate_for(region) == Decimal(expected)


def test_unknown_region():
    with pytest.raises(UnknownRegion):
        tax.rate_for("MARS")


@pytest.mark.parametrize("amount,region,expected", [
    ("100.00", "US-CA", "7.25"), ("19.99", "US-TX", "1.25"), ("10.00", "CA-QC", "1.50"),
    ("50.00", "US-OR", "0.00"), ("33.33", "de", "6.33"),
])
def test_tax_on(amount, region, expected):
    assert tax.tax_on(Money(amount), region) == Money(expected)


@pytest.mark.parametrize("region,category,exempt", [
    ("US-NY", "grocery", True), ("us-ny", "grocery", True), ("US-TX", "grocery", False),
    ("GB", "books", True), ("gb", "toys", False),
])
def test_exemptions(region, category, exempt):
    assert tax.is_exempt(region, category) is exempt
    expected = Money.zero() if exempt else tax.tax_on(Money("10"), region)
    assert tax.tax_on(Money("10"), region, category) == expected
