from datetime import datetime, timezone, timedelta
import json

import pytest

from stockroom.errors import ValidationError
from stockroom.money import Money
from stockroom.orders import Order
from stockroom import storage


def test_money_round_trip():
    for m in (Money("19.99"), Money("0.10", "EUR"), Money("1500", "JPY"), None):
        assert storage.money_from_json(storage.money_to_json(m)) == m


def test_timestamp_round_trip_keeps_offset():
    when = datetime(2026, 3, 1, 12, 30, tzinfo=timezone(timedelta(hours=-5)))
    restored = storage.timestamp_from_json(storage.timestamp_to_json(when))
    assert restored == when
    assert restored.utcoffset() == timedelta(hours=-5)


def test_naive_timestamps_rejected():
    with pytest.raises(ValidationError):
        storage.timestamp_to_json(datetime(2026, 1, 1))
    with pytest.raises(ValidationError):
        storage.timestamp_from_json("2026-01-01T00:00:00")


def test_store_round_trip(tmp_path, catalog, inventory):
    store = storage.Store(tmp_path / "s.json")
    store.catalog = catalog
    store.inventory = inventory
    order = Order("C1", "US-CA")
    order.add_line(catalog, "TOY-0001", 2)
    order.price(catalog)
    order.place()
    store.orders[order.order_id] = order
    store.save()
    loaded = storage.Store.load(tmp_path / "s.json")
    assert [p.sku for p in loaded.catalog] == [p.sku for p in catalog]
    assert loaded.inventory.total_available("TOY-0001") == 15
    restored = loaded.orders[order.order_id]
    assert restored.status == "placed"
    assert restored.lines[0].tax == Money("3.62")
    assert restored.created_at == order.created_at
    assert [s for s, _ in restored.history] == ["placed"]


def test_missing_store_is_empty(tmp_path):
    store = storage.Store.load(tmp_path / "absent.json")
    assert len(store.catalog) == 0 and store.orders == {}


def test_version_mismatch(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"version": 1}))
    with pytest.raises(ValidationError):
        storage.Store.load(path)
