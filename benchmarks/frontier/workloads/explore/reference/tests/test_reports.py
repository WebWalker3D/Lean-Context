from decimal import Decimal as D
from decimal import Decimal

from stockroom.orders import Order
from stockroom.pricing import CategoryPercentOff
from stockroom.reports import inventory_valuation, sales_summary, top_products


def shipped(catalog, region, *lines, rules=()):
    order = Order("C1", region)
    for sku, qty in lines:
        order.add_line(catalog, sku, qty)
    order.price(catalog, rules)
    order.status = "shipped"
    return order


def test_sales_summary(catalog):
    orders = [shipped(catalog, "US-CA", ("TOY-0001", 2), rules=[CategoryPercentOff("t", "toys", Decimal("10"))]),
              shipped(catalog, "US-NY", ("GRO-0100", 1), ("BOK-0042", 1))]
    draft = Order("C2", "US-CA")
    draft.add_line(catalog, "HOM-0007", 1)
    summary = sales_summary(orders + [draft], catalog)
    assert summary.orders == 2
    assert summary.units == 4
    assert summary.revenue == D("94.73")
    assert summary.by_category == {"toys": D("44.98"), "grocery": D("18.00"), "books": D("31.75")}
    assert summary.average_order == D("47.37")


def test_sales_summary_empty(catalog):
    s = sales_summary([], catalog)
    assert (s.orders, s.revenue, s.average_order) == (0, D("0.00"), D("0.00"))


def test_inventory_valuation(catalog, inventory):
    assert inventory_valuation(inventory, catalog) == {"EAST": D("969.90"), "NORTH": D("254.00"), "WEST": D("259.95")}


def test_top_products(catalog):
    a = shipped(catalog, "US-CA", ("TOY-0001", 2), ("BOK-0042", 5))
    b = shipped(catalog, "US-CA", ("TOY-0001", 1))
    c = shipped(catalog, "US-CA", ("HOM-0007", 9))
    c.status = "cancelled"
    assert top_products([a, b, c]) == [("BOK-0042", 5), ("TOY-0001", 3)]
    assert top_products([a, b], limit=1) == [("BOK-0042", 5)]
