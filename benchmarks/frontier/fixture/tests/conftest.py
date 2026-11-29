from decimal import Decimal

import pytest

from stockroom.catalog import Catalog, Product
from stockroom.events import EventBus
from stockroom.inventory import Inventory, Warehouse
from stockroom.money import Money


@pytest.fixture
def catalog():
    return Catalog([
        Product("TOY-0001", "Wooden train", Money("24.99"), "toys", 800, tags=frozenset({"wood"})),
        Product("TOY-0002", "Puzzle 500pc", Money("12.50"), "toys", 450),
        Product("GRO-0100", "Coffee beans 1kg", Money("18.00"), "grocery", 1000),
        Product("BOK-0042", "Field guide", Money("31.75"), "books", 600, tags=frozenset({"paper"})),
        Product("HOM-0007", "Desk lamp", Money("45.00"), "home", 1500),
        Product("HOM-0008", "Gift card", Money("25.00"), "home", 5, taxable=False),
    ])


@pytest.fixture
def bus():
    return EventBus()


@pytest.fixture
def inventory(bus):
    inv = Inventory([Warehouse("WEST", "US-CA", 10), Warehouse("EAST", "US-NY", 20),
                     Warehouse("NORTH", "CA-ON", 30)], bus=bus)
    inv.warehouses["WEST"].receive("TOY-0001", 5)
    inv.warehouses["EAST"].receive("TOY-0001", 10)
    inv.warehouses["EAST"].receive("GRO-0100", 40)
    inv.warehouses["NORTH"].receive("BOK-0042", 8)
    inv.warehouses["WEST"].receive("HOM-0007", 3)
    return inv


def d(text):
    return Decimal(text)
