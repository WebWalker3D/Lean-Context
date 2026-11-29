"""JSON persistence for catalogs, inventory and orders."""
from __future__ import annotations

from datetime import datetime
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
from .returns import ReturnAuthorization, ReturnLine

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
    return value


def order_to_json(order: Order) -> dict:
    return {
        "order_id": order.order_id, "customer_id": order.customer_id, "region": order.region,
        "status": order.status, "created_at": timestamp_to_json(order.created_at),
        "coupon_discount": money_to_json(order.coupon_discount),
        "history": [[state, timestamp_to_json(when)] for state, when in order.history],
        "returned": dict(sorted(order.returned.items())),
        "lines": [{"sku": l.sku, "quantity": l.quantity, "unit_price": money_to_json(l.unit_price),
                   "discount": money_to_json(l.discount), "tax": money_to_json(l.tax)} for l in order.lines],
    }


def order_from_json(data: dict) -> Order:
    order = Order(data["customer_id"], data["region"], order_id=data["order_id"], status=data["status"],
                  created_at=timestamp_from_json(data["created_at"]))
    order.coupon_discount = money_from_json(data.get("coupon_discount"))
    order.history = [(state, timestamp_from_json(when)) for state, when in data.get("history", [])]
    order.returned = {sku: int(qty) for sku, qty in data.get("returned", {}).items()}
    order.lines = [OrderLine(l["sku"], l["quantity"], money_from_json(l["unit_price"]),
                             money_from_json(l.get("discount")), money_from_json(l.get("tax")))
                   for l in data["lines"]]
    return order


def return_to_json(rma: ReturnAuthorization) -> dict:
    return {"rma_id": rma.rma_id, "order_id": rma.order_id, "status": rma.status,
            "created_at": timestamp_to_json(rma.created_at),
            "lines": [{"sku": l.sku, "quantity": l.quantity, "refund": money_to_json(l.refund),
                       "restocking_fee": money_to_json(l.restocking_fee)} for l in rma.lines]}


def return_from_json(data: dict) -> ReturnAuthorization:
    lines = [ReturnLine(l["sku"], l["quantity"], money_from_json(l["refund"]), money_from_json(l["restocking_fee"]))
             for l in data["lines"]]
    return ReturnAuthorization(data["rma_id"], data["order_id"], lines,
                               timestamp_from_json(data["created_at"]), data["status"])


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
        self.returns: dict[str, ReturnAuthorization] = {}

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
        store.returns = {r["rma_id"]: return_from_json(r) for r in data.get("returns", [])}
        return store

    def to_json(self) -> dict:
        return {"version": FORMAT_VERSION,
                "products": [product_to_json(p) for p in self.catalog],
                "warehouses": inventory_to_json(self.inventory),
                "orders": [order_to_json(o) for _, o in sorted(self.orders.items())],
                "returns": [return_to_json(r) for _, r in sorted(self.returns.items())]}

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
