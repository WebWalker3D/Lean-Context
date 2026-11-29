from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from stockroom.errors import ReturnError
from stockroom.money import Money
from stockroom.orders import Order
from stockroom import returns

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def delivered(catalog):
    order = Order("C1", "US-TX")
    order.add_line(catalog, "TOY-0002", 2)
    order.price(catalog)
    for state in ("placed", "paid", "allocated", "shipped", "delivered"):
        order.transition(state)
    order.history = [(s, T0) for s, _ in order.history]
    return order


def test_fee_table():
    assert returns.RESTOCKING_FEE["gold"] == Decimal("0.05")


def test_partial_then_full(catalog):
    order = delivered(catalog)
    rma = returns.authorize_return(order, {"TOY-0002": 1}, "standard", now=T0)
    assert rma.lines[0].restocking_fee + rma.lines[0].refund == Money("13.28")
    assert order.status == "partially_returned"
    returns.authorize_return(order, {"TOY-0002": 1}, "standard", now=T0)
    assert order.status == "returned"


def test_window(catalog):
    with pytest.raises(ReturnError):
        returns.authorize_return(delivered(catalog), {"TOY-0002": 1}, "gold", now=T0 + timedelta(days=31))


def test_too_many(catalog):
    with pytest.raises(ReturnError):
        returns.authorize_return(delivered(catalog), {"TOY-0002": 3}, "gold", now=T0)


def test_receive(catalog, inventory):
    rma = returns.authorize_return(delivered(catalog), {"TOY-0002": 2}, "gold", now=T0)
    returns.receive_return(rma, inventory, "WEST")
    assert inventory.warehouses["WEST"].level("TOY-0002").on_hand == 2
    with pytest.raises(ReturnError):
        returns.receive_return(rma, inventory, "WEST")
