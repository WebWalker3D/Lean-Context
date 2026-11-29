from decimal import Decimal

import pytest

from stockroom.errors import InvalidTransition, OrderError, ValidationError
from stockroom.money import Money
from stockroom.orders import Order, TRANSITIONS
from stockroom.pricing import CategoryPercentOff, Coupon


def make_order(catalog, bus=None, region="US-CA"):
    order = Order("C1", region) if bus is None else Order("C1", region, bus=bus)
    order.add_line(catalog, "TOY-0001", 2)
    order.add_line(catalog, "BOK-0042", 1)
    return order


def test_order_ids_unique():
    assert Order("a", "US-CA").order_id != Order("a", "US-CA").order_id


def test_add_line_merges_same_sku(catalog):
    order = make_order(catalog)
    order.add_line(catalog, "toy-0001", 1)
    assert [(l.sku, l.quantity) for l in order.lines] == [("TOY-0001", 3), ("BOK-0042", 1)]


def test_add_unknown_sku(catalog):
    order = Order("C1", "US-CA")
    with pytest.raises(OrderError):
        order.add_line(catalog, "ZZZ-0000", 1)


def test_add_line_validation(catalog):
    order = Order("C1", "US-CA")
    with pytest.raises(ValidationError):
        order.add_line(catalog, "TOY-0001", 0)


def test_remove_line(catalog):
    order = make_order(catalog)
    order.remove_line("bok-0042")
    assert [l.sku for l in order.lines] == ["TOY-0001"]
    with pytest.raises(OrderError):
        order.remove_line("BOK-0042")


def test_price_sets_line_amounts(catalog):
    order = make_order(catalog)
    q = order.price(catalog, [CategoryPercentOff("toys", "toys", Decimal("10"))])
    assert order.lines[0].discount == Money("5.00")
    assert order.total_due == q.grand_total
    assert order.total_due == Money("82.29")


def test_total_due_requires_pricing(catalog):
    with pytest.raises(OrderError):
        make_order(catalog).total_due


def test_coupon_recorded(catalog):
    order = make_order(catalog)
    order.price(catalog, coupon=Coupon("TEN", Decimal("10")))
    assert order.coupon_discount == Money("8.17")


HAPPY_PATH = ["placed", "paid", "allocated", "shipped", "delivered"]


def test_full_lifecycle(catalog, bus):
    order = make_order(catalog, bus)
    for state in HAPPY_PATH:
        order.transition(state)
    assert order.status == "delivered"
    assert [s for s, _ in order.history] == HAPPY_PATH
    assert bus.names() == [f"order.{s}" for s in HAPPY_PATH]
    assert not order.is_open


@pytest.mark.parametrize("start,target", [
    ("draft", "paid"), ("draft", "shipped"), ("placed", "allocated"), ("paid", "shipped"),
    ("shipped", "cancelled"), ("delivered", "cancelled"), ("cancelled", "placed"),
])
def test_invalid_transitions(catalog, start, target):
    order = make_order(catalog)
    order.status = start
    with pytest.raises(InvalidTransition):
        order.transition(target)


@pytest.mark.parametrize("start", ["draft", "placed", "paid", "allocated"])
def test_cancel_allowed_before_shipping(catalog, start):
    order = make_order(catalog)
    order.status = start
    order.cancel()
    assert order.status == "cancelled"


def test_transition_table_is_closed():
    for targets in TRANSITIONS.values():
        assert targets <= set(TRANSITIONS)


def test_empty_order_cannot_be_placed():
    with pytest.raises(OrderError):
        Order("C1", "US-CA").place()


def test_lines_frozen_after_draft(catalog):
    order = make_order(catalog)
    order.place()
    with pytest.raises(OrderError):
        order.add_line(catalog, "TOY-0002", 1)
