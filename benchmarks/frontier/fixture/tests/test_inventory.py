import pytest

from stockroom.errors import InsufficientStock, ValidationError
from stockroom.inventory import Inventory, StockLevel, Warehouse


def test_stock_level_available():
    assert StockLevel(10, 3).available == 7


def test_receive_and_reserve(inventory, bus):
    west = inventory.warehouses["WEST"]
    west.reserve("TOY-0001", 2)
    assert west.available("TOY-0001") == 3
    assert "stock.reserved" in bus.names()


def test_reserve_exact_available(inventory):
    east = inventory.warehouses["EAST"]
    east.reserve("TOY-0001", 10)
    assert east.available("TOY-0001") == 0


@pytest.mark.parametrize("quantity", [1, 4, 5])
def test_can_reserve_up_to_available(inventory, quantity):
    assert inventory.warehouses["WEST"].can_reserve("TOY-0001", quantity)


def test_cannot_reserve_more_than_available(inventory):
    west = inventory.warehouses["WEST"]
    assert not west.can_reserve("TOY-0001", 6)
    with pytest.raises(InsufficientStock) as info:
        west.reserve("TOY-0001", 6)
    assert (info.value.requested, info.value.available) == (6, 5)


@pytest.mark.parametrize("quantity", [0, -1])
def test_invalid_quantities(inventory, quantity):
    west = inventory.warehouses["WEST"]
    with pytest.raises(ValidationError):
        west.receive("TOY-0001", quantity)
    with pytest.raises(ValidationError):
        west.reserve("TOY-0001", quantity)


def test_release_and_ship(inventory):
    east = inventory.warehouses["EAST"]
    east.reserve("GRO-0100", 10)
    east.release("GRO-0100", 4)
    assert east.level("GRO-0100").reserved == 6
    east.ship("GRO-0100", 6)
    level = east.level("GRO-0100")
    assert (level.on_hand, level.reserved) == (34, 0)


def test_release_more_than_reserved(inventory):
    with pytest.raises(ValidationError):
        inventory.warehouses["EAST"].release("GRO-0100", 1)


def test_ship_requires_reservation(inventory):
    with pytest.raises(ValidationError):
        inventory.warehouses["EAST"].ship("GRO-0100", 1)


def test_adjust(inventory):
    west = inventory.warehouses["WEST"]
    west.reserve("HOM-0007", 2)
    west.adjust("HOM-0007", -1, "damaged")
    assert west.level("HOM-0007").on_hand == 2
    with pytest.raises(ValidationError):
        west.adjust("HOM-0007", -1, "lost")


def test_totals_and_priority(inventory):
    assert inventory.total_available("TOY-0001") == 15
    assert [w.code for w in inventory.by_priority()] == ["WEST", "EAST", "NORTH"]
    assert [w.code for w in inventory.by_priority("CA-ON")] == ["NORTH", "WEST", "EAST"]


def test_low_stock(inventory):
    assert inventory.low_stock(5) == [("WEST", "HOM-0007", 3), ("WEST", "TOY-0001", 5)]


def test_duplicate_warehouse():
    inv = Inventory([Warehouse("A", "US-CA")])
    with pytest.raises(ValidationError):
        inv.add_warehouse(Warehouse("A", "US-NY"))
