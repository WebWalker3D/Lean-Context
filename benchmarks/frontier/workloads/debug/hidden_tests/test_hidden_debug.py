"""Hidden regression checks for the debugging workload (not visible to agents)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from stockroom.catalog import Product
from stockroom.inventory import Warehouse
from stockroom.money import Money
from stockroom.orders import Order
from stockroom.pricing import BuyXGetY, best_discount
from stockroom import storage, tax


def test_rounding_is_half_up_everywhere():
    assert Money("2.345").to_decimal() == Decimal("2.35")
    assert Money("7.777").to_decimal() == Decimal("7.78")
    assert tax.tax_on(Money("3.30"), "US-CA") == Money("0.24")
    assert Money("12.5", "JPY").to_decimal() == Decimal("13")


def test_reserve_entire_stock_in_fresh_warehouse():
    w = Warehouse("X", "GB")
    w.receive("ABC-0001", 2)
    w.reserve("ABC-0001", 2)
    assert w.available("ABC-0001") == 0


def test_cancel_paid_and_allocated_orders():
    for state in ("paid", "allocated"):
        order = Order("C", "GB")
        order.status = state
        order.cancel()
        assert order.status == "cancelled"
    order = Order("C", "GB")
    order.status = "shipped"
    try:
        order.cancel()
    except Exception:
        pass
    assert order.status == "shipped"


def test_exemption_region_normalization():
    assert tax.is_exempt(" gb ", "books")
    assert tax.is_exempt("us_ca", "grocery")
    assert not tax.is_exempt("de", "books")


def test_timestamp_offset_preserved():
    when = datetime(2026, 7, 4, 9, 15, tzinfo=timezone(timedelta(hours=9, minutes=30)))
    assert storage.timestamp_from_json(storage.timestamp_to_json(when)).utcoffset() == timedelta(hours=9, minutes=30)


def test_buy_three_get_one():
    product = Product("ABC-0002", "Socks", Money("4.00"))
    rule = BuyXGetY("4 for 3", "ABC-0002", buy=3, free=1)
    assert best_discount(product, 8, [rule])[0] == Money("8.00")
    assert best_discount(product, 7, [rule])[0] == Money("4.00")
    assert best_discount(product, 3, [rule])[0] == Money("0")
