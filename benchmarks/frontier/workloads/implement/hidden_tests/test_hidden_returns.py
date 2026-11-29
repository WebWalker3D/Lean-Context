"""Hidden acceptance checks for the returns feature workload."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import re

import pytest

from stockroom.catalog import Catalog, Product
from stockroom.errors import OrderError
from stockroom.events import EventBus
from stockroom.inventory import Inventory, Warehouse
from stockroom.money import Money
from stockroom.orders import Order
from stockroom.pricing import CategoryPercentOff
from stockroom import errors, reports, returns, storage
from stockroom.cli import main

T0 = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)


def catalog():
    return Catalog([Product("TOY-0001", "Train", Money("24.99"), "toys", 800),
                    Product("BOK-0042", "Guide", Money("31.75"), "books", 600),
                    Product("HOM-0007", "Lamp", Money("45.00"), "home", 1500)])


def delivered(bus=None, rules=()):
    c = catalog()
    order = Order("C1", "US-CA") if bus is None else Order("C1", "US-CA", bus=bus)
    order.add_line(c, "TOY-0001", 4)
    order.add_line(c, "BOK-0042", 1)
    order.price(c, rules)
    for state in ("placed", "paid", "allocated", "shipped", "delivered"):
        order.transition(state)
    order.history = [(s, T0) for s, _ in order.history]
    return order


def test_constants_and_error():
    assert returns.RETURN_WINDOW_DAYS == 30
    assert returns.RESTOCKING_FEE == {"standard": Decimal("0.15"), "silver": Decimal("0.10"),
                                      "gold": Decimal("0.05"), "platinum": Decimal("0")}
    assert issubclass(errors.ReturnError, OrderError)


def test_partial_return_amounts_and_status():
    bus = EventBus()
    order = delivered(bus, rules=[CategoryPercentOff("t", "toys", Decimal("10"))])
    rma = returns.authorize_return(order, {"toy-0001": 1}, "gold", now=T0 + timedelta(days=3))
    assert re.fullmatch(r"RMA-\d{6}", rma.rma_id)
    assert rma.order_id == order.order_id and rma.status == "authorized"
    assert rma.created_at.tzinfo is not None
    # line: 4 x 24.99 = 99.96, discount 10.00, tax 6.52 -> paid 96.48; one unit = 24.12
    (line,) = rma.lines
    assert (line.sku, line.quantity) == ("TOY-0001", 1)
    assert line.restocking_fee == Money("1.21")
    assert line.refund == Money("22.91")
    assert rma.refund_total == Money("22.91")
    assert order.status == "partially_returned"
    assert order.returned == {"TOY-0001": 1}
    assert "return.authorized" in bus.names()


def test_full_return_and_platinum():
    order = delivered()
    rma1 = returns.authorize_return(order, {"TOY-0001": 4}, "platinum", now=T0)
    assert rma1.lines[0].restocking_fee == Money("0")
    assert rma1.refund_total == Money("107.21")
    assert order.status == "partially_returned"
    rma2 = returns.authorize_return(order, {"BOK-0042": 1}, "standard", now=T0 + timedelta(days=30))
    assert rma2.lines[0].restocking_fee == Money("5.11")
    assert rma2.refund_total == Money("28.94")
    assert order.status == "returned"
    assert rma1.rma_id != rma2.rma_id


@pytest.mark.parametrize("items,tier,now", [
    ({"TOY-0001": 5}, "standard", T0),
    ({"TOY-0001": 0}, "standard", T0),
    ({"HOM-0007": 1}, "standard", T0),
    ({"TOY-0001": 1}, "diamond", T0),
    ({"TOY-0001": 1}, "standard", T0 + timedelta(days=30, seconds=1)),
])
def test_rejections(items, tier, now):
    order = delivered()
    with pytest.raises(errors.ReturnError):
        returns.authorize_return(order, items, tier, now=now)
    assert order.status == "delivered" and not order.returned


def test_cannot_exceed_remaining_or_return_undelivered():
    order = delivered()
    returns.authorize_return(order, {"TOY-0001": 3}, "silver", now=T0)
    with pytest.raises(errors.ReturnError):
        returns.authorize_return(order, {"TOY-0001": 2}, "silver", now=T0)
    pending = Order("C1", "US-CA")
    pending.add_line(catalog(), "TOY-0001", 1)
    pending.price(catalog())
    pending.place()
    with pytest.raises(errors.ReturnError):
        returns.authorize_return(pending, {"TOY-0001": 1}, "silver", now=T0)


def test_receive_restocks_except_damaged():
    bus = EventBus()
    inventory = Inventory([Warehouse("WEST", "US-CA")], bus=bus)
    order = delivered()
    rma = returns.authorize_return(order, {"TOY-0001": 2, "BOK-0042": 1}, "gold", now=T0)
    returns.receive_return(rma, inventory, "WEST", damaged={"BOK-0042"})
    west = inventory.warehouses["WEST"]
    assert west.level("TOY-0001").on_hand == 2
    assert west.level("BOK-0042").on_hand == 0
    assert rma.status == "received"
    assert "return.damaged" in bus.names() and "return.received" in bus.names()
    damaged = [e for e in bus.history if e.name == "return.damaged"][0]
    assert damaged.data["sku"] == "BOK-0042" and damaged.data["quantity"] == 1
    with pytest.raises(errors.ReturnError):
        returns.receive_return(rma, inventory, "WEST")


def test_returns_summary():
    order = delivered()
    a = returns.authorize_return(order, {"TOY-0001": 1}, "standard", now=T0)
    b = returns.authorize_return(order, {"TOY-0001": 1, "BOK-0042": 1}, "gold", now=T0)
    summary = reports.returns_summary([a, b])
    assert summary["count"] == 2 and summary["units"] == 3
    assert summary["refunds"] == a.refund_total + b.refund_total
    fees = sum((l.restocking_fee for r in (a, b) for l in r.lines), Money.zero())
    assert summary["fees"] == fees
    empty = reports.returns_summary([])
    assert empty["count"] == 0 and empty["refunds"] == Money.zero() and empty["fees"] == Money.zero()


def test_storage_round_trip_and_legacy(tmp_path):
    order = delivered()
    rma = returns.authorize_return(order, {"TOY-0001": 2}, "silver", now=T0)
    s = storage.Store(tmp_path / "s.json")
    s.catalog = catalog()
    s.orders[order.order_id] = order
    s.returns[rma.rma_id] = rma
    s.save()
    raw = json.loads((tmp_path / "s.json").read_text())
    assert "returns" in raw
    loaded = storage.Store.load(tmp_path / "s.json")
    assert loaded.orders[order.order_id].returned == {"TOY-0001": 2}
    assert loaded.orders[order.order_id].status == "partially_returned"
    again = loaded.returns[rma.rma_id]
    assert again.refund_total == rma.refund_total and again.order_id == order.order_id
    del raw["returns"]
    for o in raw["orders"]:
        o.pop("returned", None)
    (tmp_path / "legacy.json").write_text(json.dumps(raw))
    legacy = storage.Store.load(tmp_path / "legacy.json")
    assert legacy.returns == {} and legacy.orders[order.order_id].returned == {}


def test_cli_return(tmp_path, capsys):
    order = delivered()
    order.history = [(s, datetime.now(timezone.utc)) for s, _ in order.history]
    s = storage.Store(tmp_path / "s.json")
    s.catalog = catalog()
    s.orders[order.order_id] = order
    s.save()
    args = ["--store", str(tmp_path / "s.json"), "return", order.order_id, "TOY-0001:1", "--tier", "platinum"]
    assert main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert re.fullmatch(r"RMA-\d{6}", out["rma_id"])
    assert out["refund_total"] == "26.80"
    assert out["status"] == "partially_returned"
    reloaded = storage.Store.load(tmp_path / "s.json")
    assert out["rma_id"] in reloaded.returns
    assert main(["--store", str(tmp_path / "s.json"), "return", order.order_id, "TOY-0001:9"]) == 2
