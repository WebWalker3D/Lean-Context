"""JSON persistence for catalogs, inventory and orders."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile

from .catalog import Catalog, Product
from .errors import ValidationError
from .inventory import Inventory, StockLevel, Warehouse
from .money import Money
from .orders import Order, OrderLine

FORMAT_VERSION = 2


def money_to_json(value: Money | None):
    if value is None:
        return None
    return {"amount": value.amount, "currency": value.currency}


def money_from_json(data) -> Money | None:
    if data is None:
        return None
    return Money(Decimal(str(data["amount"])), data["currency"])


def product_to_json(product: Product) -> dict:
    return {"sku": product.sku, "name": product.name, "price": money_to_json(product.price),
            "category": product.category, "weight_grams": product.weight_grams,
            "taxable": product.taxable, "tags": sorted(product.tags)}


def product_from_json(data: dict) -> Product:
    return Product(data["sku"], data["name"], money_from_json(data["price"]), data.get("category", "general"),
                   data.get("weight_grams", 0), data.get("taxable", True), frozenset(data.get("tags", ())))


def timestamp_to_json(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValidationError("Timestamps must be timezone-aware")
    return value.isoformat()


def timestamp_from_json(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValidationError("Stored timestamp lacks a timezone")
    return value.astimezone(timezone.utc)


def order_to_json(order: Order) -> dict:
    return {
        "order_id": order.order_id, "customer_id": order.customer_id, "region": order.region,
        "status": order.status, "created_at": timestamp_to_json(order.created_at),
        "coupon_discount": money_to_json(order.coupon_discount),
        "history": [[state, timestamp_to_json(when)] for state, when in order.history],
        "lines": [{"sku": l.sku, "quantity": l.quantity, "unit_price": money_to_json(l.unit_price),
                   "discount": money_to_json(l.discount), "tax": money_to_json(l.tax)} for l in order.lines],
    }


def order_from_json(data: dict) -> Order:
    order = Order(data["customer_id"], data["region"], order_id=data["order_id"], status=data["status"],
                  created_at=timestamp_from_json(data["created_at"]))
    order.coupon_discount = money_from_json(data.get("coupon_discount"))
    order.history = [(state, timestamp_from_json(when)) for state, when in data.get("history", [])]
    order.lines = [OrderLine(l["sku"], l["quantity"], money_from_json(l["unit_price"]),
                             money_from_json(l.get("discount")), money_from_json(l.get("tax")))
                   for l in data["lines"]]
    return order


def inventory_to_json(inventory: Inventory) -> list[dict]:
    return [{"code": w.code, "region": w.region, "priority": w.priority,
             "levels": {sku: [lv.on_hand, lv.reserved] for sku, lv in sorted(w.levels.items())}}
            for w in inventory.warehouses.values()]


def inventory_from_json(rows: list[dict]) -> Inventory:
    inventory = Inventory()
    for row in rows:
        warehouse = Warehouse(row["code"], row["region"], row.get("priority", 100))
        warehouse.levels = {sku: StockLevel(*pair) for sku, pair in row["levels"].items()}
        inventory.add_warehouse(warehouse)
    return inventory


class Store:
    """A single JSON document holding the whole stockroom state."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.catalog = Catalog()
        self.inventory = Inventory()
        self.orders: dict[str, Order] = {}

    @classmethod
    def load(cls, path: Path) -> "Store":
        store = cls(path)
        if not store.path.exists():
            return store
        data = json.loads(store.path.read_text(encoding="utf-8"))
        if data.get("version") != FORMAT_VERSION:
            raise ValidationError(f"Unsupported store version {data.get('version')!r}")
        store.catalog = Catalog(product_from_json(p) for p in data["products"])
        store.inventory = inventory_from_json(data["warehouses"])
        store.orders = {o["order_id"]: order_from_json(o) for o in data["orders"]}
        return store

    def to_json(self) -> dict:
        return {"version": FORMAT_VERSION,
                "products": [product_to_json(p) for p in self.catalog],
                "warehouses": inventory_to_json(self.inventory),
                "orders": [order_to_json(o) for _, o in sorted(self.orders.items())]}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_json(), indent=2, sort_keys=True).encode("utf-8")
        fd, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".stockroom-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
