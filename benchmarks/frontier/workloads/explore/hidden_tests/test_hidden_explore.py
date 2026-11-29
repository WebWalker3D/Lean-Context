"""Hidden acceptance checks for the API-retirement workload."""
from decimal import Decimal
import json

import pytest

from stockroom.catalog import Catalog, Product
from stockroom.errors import OrderError, StockroomError
from stockroom.inventory import Inventory, Warehouse
from stockroom.money import Money
from stockroom.orders import Order
from stockroom.pricing import CategoryPercentOff
from stockroom import errors, fulfillment, reports, storage
from stockroom.cli import main


def cat():
    return Catalog([Product("TOY-0001", "Train", Money("24.99"), "toys", 800),
                    Product("GRO-0100", "Coffee", Money("18.00"), "grocery", 1000),
                    Product("BOK-0042", "Guide", Money("31.75"), "books", 600)])


def test_amount_removed():
    assert not hasattr(Money("1.00"), "amount")


def test_unknown_sku_error_type():
    UnknownSKU = errors.UnknownSKU
    assert issubclass(UnknownSKU, StockroomError) and issubclass(UnknownSKU, KeyError)
    c = cat()
    for bad in ("ZZZ-9999", "not a sku"):
        with pytest.raises(UnknownSKU) as info:
            c.lookup(bad)
        assert hasattr(info.value, "sku")
    assert c.get("ZZZ-9999") is None
    assert c.get("toy-0001").sku == "TOY-0001"
    assert c.lookup("toy-0001").name == "Train"
    assert "TOY-0001" in c and "ZZZ-9999" not in c and "junk" not in c


def test_order_callers_chain_unknown_sku():
    c = cat()
    order = Order("C", "US-CA")
    with pytest.raises(OrderError) as info:
        order.add_line(c, "ZZZ-0000", 1)
    assert isinstance(info.value.__cause__, errors.UnknownSKU)
    order.add_line(c, "TOY-0001", 1)
    c2 = Catalog([Product("GRO-0100", "Coffee", Money("18.00"), "grocery")])
    with pytest.raises(OrderError) as info:
        order.price(c2)
    assert isinstance(info.value.__cause__, errors.UnknownSKU)


def test_shipping_weight_skips_unknown():
    c = cat()
    order = Order("C", "US-CA")
    order.add_line(c, "TOY-0001", 2)
    smaller = Catalog([Product("GRO-0100", "Coffee", Money("18.00"), "grocery", 1000)])
    assert fulfillment.shipping_weight(order, smaller) == 0
    assert fulfillment.shipping_weight(order, c) == 1600


def shipped(c, region, *lines, rules=()):
    order = Order("C1", region)
    for sku, qty in lines:
        order.add_line(c, sku, qty)
    order.price(c, rules)
    order.status = "shipped"
    return order


def test_sales_summary_decimal():
    c = cat()
    orders = [shipped(c, "US-CA", ("TOY-0001", 2), rules=[CategoryPercentOff("t", "toys", Decimal("10"))]),
              shipped(c, "US-NY", ("GRO-0100", 1), ("BOK-0042", 1))]
    s = reports.sales_summary(orders, c)
    assert s.revenue == Decimal("94.73") and isinstance(s.revenue, Decimal)
    assert s.average_order == Decimal("47.37") and isinstance(s.average_order, Decimal)
    assert s.by_category == {"toys": Decimal("44.98"), "grocery": Decimal("18.00"), "books": Decimal("31.75")}
    assert all(isinstance(v, Decimal) for v in s.by_category.values())


def test_sales_summary_labels_unknown():
    c = cat()
    order = shipped(c, "US-CA", ("TOY-0001", 1))
    s = reports.sales_summary([order], Catalog())
    assert s.by_category == {"unknown": Decimal("24.99")}


def test_inventory_valuation_decimal():
    c = cat()
    inv = Inventory([Warehouse("A", "US-CA")])
    inv.warehouses["A"].receive("TOY-0001", 3)
    inv.warehouses["A"].receive("ZZZ-0001", 3)
    values = reports.inventory_valuation(inv, c)
    assert values == {"A": Decimal("74.97")} and isinstance(values["A"], Decimal)


def test_storage_strings_and_legacy_numbers(tmp_path):
    assert storage.money_to_json(Money("19.99")) == {"amount": "19.99", "currency": "USD"}
    assert storage.money_from_json({"amount": 19.99, "currency": "USD"}) == Money("19.99")
    assert storage.money_from_json({"amount": "0.10", "currency": "EUR"}) == Money("0.10", "EUR")
    s = storage.Store(tmp_path / "s.json")
    s.catalog = cat()
    s.save()
    raw = json.loads((tmp_path / "s.json").read_text())
    assert raw["version"] == storage.FORMAT_VERSION
    assert all(isinstance(p["price"]["amount"], str) for p in raw["products"])
    for p in raw["products"]:
        p["price"]["amount"] = float(p["price"]["amount"])
    (tmp_path / "s.json").write_text(json.dumps(raw))
    assert storage.Store.load(tmp_path / "s.json").catalog.lookup("BOK-0042").price == Money("31.75")


def test_cli_json_strings(tmp_path, capsys):
    store = ["--store", str(tmp_path / "x.json")]
    assert main(store + ["add-product", "TOY-0001", "Train", "24.99", "--category", "toys"]) == 0
    assert main(store + ["add-product", "BOK-0042", "Guide", "31.75"]) == 0
    capsys.readouterr()
    assert main(store + ["quote", "--region", "US-CA", "--json", "TOY-0001:2", "BOK-0042"]) == 0
    assert json.loads(capsys.readouterr().out) == {"subtotal": "81.73", "discounts": "0.00", "tax": "5.92", "total": "87.65"}
    assert main(store + ["list"]) == 0
    assert "TOY-0001\tTrain\t24.99\ttoys" in capsys.readouterr().out
    assert main(store + ["receive", "W", "ZZZ-0000", "1"]) == 2
    assert "Unknown SKU" in capsys.readouterr().err
    assert main(store + ["quote", "--region", "US-CA", "ZZZ-0000"]) == 2
    assert main(store + ["sales"]) == 0
    sales = json.loads(capsys.readouterr().out)
    assert sales["revenue"] == "0.00" and sales["average_order"] == "0.00"
