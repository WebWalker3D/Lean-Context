import pytest

from stockroom.errors import InsufficientStock, OrderError
from stockroom.fulfillment import allocate, plan_allocation, ship, shipping_weight
from stockroom.orders import Order


def paid_order(catalog, *lines, region="US-CA"):
    order = Order("C1", region)
    for sku, qty in lines:
        order.add_line(catalog, sku, qty)
    order.place()
    order.mark_paid()
    return order


def test_plan_prefers_local_then_priority(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 3), region="US-NY")
    assert plan_allocation(order, inventory).picks == [("EAST", "TOY-0001", 3)]


def test_split_across_warehouses(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 12))
    plan = plan_allocation(order, inventory)
    assert plan.picks == [("WEST", "TOY-0001", 5), ("EAST", "TOY-0001", 7)]
    assert plan.quantity("TOY-0001") == 12
    assert plan.warehouses() == ["EAST", "WEST"]


def test_no_split_uses_single_warehouse(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 8))
    assert plan_allocation(order, inventory, allow_split=False).picks == [("EAST", "TOY-0001", 8)]


def test_exact_stock_allocates(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 15))
    plan = allocate(order, inventory)
    assert plan.quantity("TOY-0001") == 15
    assert inventory.total_available("TOY-0001") == 0
    assert order.status == "allocated"


def test_insufficient_stock(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 16))
    with pytest.raises(InsufficientStock):
        allocate(order, inventory)
    assert inventory.total_available("TOY-0001") == 15
    assert order.status == "paid"


def test_allocate_requires_paid(catalog, inventory):
    order = Order("C1", "US-CA")
    order.add_line(catalog, "TOY-0001", 1)
    with pytest.raises(OrderError):
        allocate(order, inventory)


def test_ship(catalog, inventory, bus):
    order = paid_order(catalog, ("TOY-0001", 6), ("HOM-0007", 3))
    plan = allocate(order, inventory)
    ship(order, plan, inventory)
    assert order.status == "shipped"
    assert inventory.warehouses["WEST"].level("HOM-0007").on_hand == 0
    assert inventory.warehouses["EAST"].level("TOY-0001").on_hand == 9
    assert bus.names().count("stock.shipped") == 3


def test_ship_requires_allocation(catalog, inventory):
    order = paid_order(catalog, ("TOY-0001", 1))
    with pytest.raises(OrderError):
        ship(order, plan_allocation(order, inventory), inventory)


def test_shipping_weight(catalog):
    order = Order("C1", "US-CA")
    order.add_line(catalog, "TOY-0001", 2)
    order.add_line(catalog, "HOM-0007", 1)
    assert shipping_weight(order, catalog) == 3100
