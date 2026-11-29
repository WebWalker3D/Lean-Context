import pytest

from stockroom.catalog import Catalog, Product, normalize_sku
from stockroom.errors import ValidationError
from stockroom.money import Money


@pytest.mark.parametrize("raw,expected", [
    ("toy-0001", "TOY-0001"), (" ABC-1234 ", "ABC-1234"), ("abc-1234-xl", "ABC-1234-XL"),
])
def test_normalize_valid(raw, expected):
    assert normalize_sku(raw) == expected


@pytest.mark.parametrize("raw", ["AB-1234", "ABCD-1234", "ABC-123", "ABC-1234-TOOLONG", "", "ABC 1234"])
def test_normalize_invalid(raw):
    with pytest.raises(ValidationError):
        normalize_sku(raw)


def test_product_validation():
    with pytest.raises(ValidationError):
        Product("ABC-0001", " ", Money("1"))
    with pytest.raises(ValidationError):
        Product("ABC-0001", "Thing", Money("-1"))
    with pytest.raises(ValidationError):
        Product("ABC-0001", "Thing", Money("1"), weight_grams=-5)


def test_lookup_normalizes(catalog):
    assert catalog.lookup("toy-0001").name == "Wooden train"
    assert "toy-0002" in catalog
    assert "ZZZ-9999" not in catalog


def test_lookup_missing_raises(catalog):
    from stockroom.errors import UnknownSKU
    with pytest.raises(UnknownSKU):
        catalog.lookup("ZZZ-9999")
    with pytest.raises(UnknownSKU):
        catalog.lookup("not a sku")
    assert catalog.get("ZZZ-9999") is None


def test_duplicate_rejected(catalog):
    with pytest.raises(ValidationError):
        catalog.add(Product("TOY-0001", "Again", Money("1")))


def test_replace(catalog):
    catalog.replace(Product("TOY-0001", "Train v2", Money("29.99"), "toys"))
    assert catalog.lookup("TOY-0001").price == Money("29.99")
    assert len(catalog) == 6


def test_iteration_sorted(catalog):
    assert [p.sku for p in catalog] == sorted(p.sku for p in catalog)


def test_category_tag_search(catalog):
    assert [p.sku for p in catalog.in_category("toys")] == ["TOY-0001", "TOY-0002"]
    assert [p.sku for p in catalog.with_tag("paper")] == ["BOK-0042"]
    assert [p.sku for p in catalog.search("LAMP")] == ["HOM-0007"]
    assert [p.sku for p in catalog.search("gro-")] == ["GRO-0100"]


def test_empty_catalog():
    assert len(Catalog()) == 0
    assert list(Catalog()) == []
