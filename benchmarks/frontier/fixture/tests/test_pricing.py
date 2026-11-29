from decimal import Decimal

import pytest

from stockroom.errors import ValidationError
from stockroom.money import Money
from stockroom.pricing import BulkTier, BuyXGetY, CategoryPercentOff, Coupon, best_discount, quote


def items(catalog, *pairs):
    return [(catalog.lookup(sku), qty) for sku, qty in pairs]


def test_simple_quote(catalog):
    q = quote(items(catalog, ("TOY-0001", 2)), "US-CA")
    assert q.subtotal == Money("49.98")
    assert q.discounts == Money("0")
    assert q.tax == Money("3.62")
    assert q.grand_total == Money("53.60")


@pytest.mark.parametrize("percent,qty,expected", [("10", 1, "2.50"), ("15", 3, "11.25"), ("33", 1, "8.25")])
def test_category_percent(catalog, percent, qty, expected):
    rule = CategoryPercentOff("toy sale", "toys", Decimal(percent))
    discount, name = best_discount(catalog.lookup("TOY-0001"), qty, [rule])
    assert discount == Money(expected)
    assert name == "toy sale"


def test_category_rule_ignores_other_categories(catalog):
    rule = CategoryPercentOff("toy sale", "toys", Decimal("10"))
    assert best_discount(catalog.lookup("BOK-0042"), 1, [rule]) == (Money("0"), None)


@pytest.mark.parametrize("qty,free_units", [(1, 0), (2, 0), (3, 1), (5, 1), (6, 2), (7, 2)])
def test_buy_two_get_one(catalog, qty, free_units):
    rule = BuyXGetY("3 for 2", "TOY-0002", buy=2, free=1)
    discount, _ = best_discount(catalog.lookup("TOY-0002"), qty, [rule])
    assert discount == Money("12.50") * free_units


@pytest.mark.parametrize("qty,expected", [(9, "0.00"), (10, "18.00"), (20, "36.00")])
def test_bulk_tier(catalog, qty, expected):
    rule = BulkTier("bulk", threshold=10, percent=Decimal("10"))
    assert best_discount(catalog.lookup("GRO-0100"), qty, [rule])[0] == Money(expected)


def test_bulk_tier_tag_filter(catalog):
    rule = BulkTier("wood bulk", threshold=2, percent=Decimal("50"), tags=frozenset({"wood"}))
    assert best_discount(catalog.lookup("TOY-0001"), 2, [rule])[0] == Money("24.99")
    assert best_discount(catalog.lookup("TOY-0002"), 2, [rule])[0] == Money("0")


def test_best_single_rule_wins(catalog):
    rules = [CategoryPercentOff("a", "toys", Decimal("10")), BuyXGetY("b", "TOY-0002", 1, 1)]
    discount, name = best_discount(catalog.lookup("TOY-0002"), 2, rules)
    assert (discount, name) == (Money("12.50"), "b")


def test_discount_never_exceeds_line(catalog):
    rule = CategoryPercentOff("free+", "toys", Decimal("150"))
    assert best_discount(catalog.lookup("TOY-0002"), 2, [rule])[0] == Money("25.00")


def test_tax_on_discounted_amount(catalog):
    rule = CategoryPercentOff("home", "home", Decimal("20"))
    q = quote(items(catalog, ("HOM-0007", 1)), "US-TX", [rule])
    assert q.lines[0].net == Money("36.00")
    assert q.tax == Money("2.25")


def test_exempt_and_untaxable_lines(catalog):
    q = quote(items(catalog, ("GRO-0100", 1), ("HOM-0008", 2), ("TOY-0002", 1)), "US-NY")
    assert [line.tax for line in q.lines] == [Money("0"), Money("0"), Money("0.50")]


def test_coupon_spread_across_lines(catalog):
    coupon = Coupon("SAVE10", Decimal("10"), Money("50"))
    q = quote(items(catalog, ("TOY-0001", 1), ("HOM-0007", 1)), "US-CA", coupon=coupon)
    assert q.coupon_discount == Money("7.00")
    assert q.tax == Money("4.57")
    assert q.grand_total == Money("67.56")


def test_coupon_minimum_not_met(catalog):
    coupon = Coupon("SAVE10", Decimal("10"), Money("100"))
    q = quote(items(catalog, ("TOY-0001", 1)), "US-CA", coupon=coupon)
    assert q.coupon_discount == Money("0")


def test_quote_validation(catalog):
    with pytest.raises(ValidationError):
        quote([], "US-CA")
    with pytest.raises(ValidationError):
        quote(items(catalog, ("TOY-0001", 0)), "US-CA")


@pytest.mark.parametrize("region,expected_tax", [
    ("US-CA", "3.26"), ("us-tx", "2.81"), ("CA-ON", "5.85"), ("gb", "9.00"), ("US-OR", "0.00"),
])
def test_regional_quotes(catalog, region, expected_tax):
    q = quote(items(catalog, ("HOM-0007", 1)), region)
    assert q.tax == Money(expected_tax)
