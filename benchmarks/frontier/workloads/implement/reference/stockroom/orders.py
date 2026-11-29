"""Orders, order lines and the order lifecycle state machine."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import itertools

from .catalog import Catalog
from .errors import InvalidTransition, OrderError, ValidationError
from .events import EventBus, NULL_BUS
from .money import Money, total
from . import pricing

TRANSITIONS = {
    "draft": {"placed", "cancelled"},
    "placed": {"paid", "cancelled"},
    "paid": {"allocated", "cancelled"},
    "allocated": {"shipped", "cancelled"},
    "shipped": {"delivered"},
    "delivered": {"partially_returned", "returned"},
    "partially_returned": {"partially_returned", "returned"},
    "returned": set(),
    "cancelled": set(),
}

_ids = itertools.count(1)


def next_order_id() -> str:
    return f"ORD-{next(_ids):06d}"


@dataclass
class OrderLine:
    sku: str
    quantity: int
    unit_price: Money
    discount: Money = None
    tax: Money = None

    @property
    def subtotal(self) -> Money:
        return self.unit_price * self.quantity


@dataclass
class Order:
    customer_id: str
    region: str
    order_id: str = field(default_factory=next_order_id)
    status: str = "draft"
    lines: list[OrderLine] = field(default_factory=list)
    coupon_discount: Money = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    history: list[tuple[str, datetime]] = field(default_factory=list)
    returned: dict[str, int] = field(default_factory=dict)
    bus: EventBus = field(default=NULL_BUS, repr=False, compare=False)

    @property
    def currency(self) -> str:
        return self.lines[0].unit_price.currency if self.lines else "USD"

    def add_line(self, catalog: Catalog, sku: str, quantity: int) -> OrderLine:
        if self.status != "draft":
            raise OrderError("Lines can only be changed while the order is a draft")
        if quantity <= 0:
            raise ValidationError("Quantity must be positive")
        product = catalog.lookup(sku)
        if product is None:
            raise OrderError(f"Unknown SKU {sku!r}")
        for line in self.lines:
            if line.sku == product.sku:
                line.quantity += quantity
                return line
        line = OrderLine(product.sku, quantity, product.price)
        self.lines.append(line)
        return line

    def remove_line(self, sku: str) -> None:
        if self.status != "draft":
            raise OrderError("Lines can only be changed while the order is a draft")
        before = len(self.lines)
        self.lines = [line for line in self.lines if line.sku != sku.upper()]
        if len(self.lines) == before:
            raise OrderError(f"No line for {sku}")

    def price(self, catalog: Catalog, rules=(), coupon=None) -> pricing.Quote:
        items = []
        for line in self.lines:
            product = catalog.lookup(line.sku)
            if product is None:
                raise OrderError(f"Unknown SKU {line.sku!r}")
            items.append((product, line.quantity))
        result = pricing.quote(items, self.region, rules, coupon)
        for line, priced in zip(self.lines, result.lines):
            line.discount = priced.discount
            line.tax = priced.tax
        self.coupon_discount = result.coupon_discount
        return result

    @property
    def total_due(self) -> Money:
        if any(line.tax is None for line in self.lines):
            raise OrderError("Order has not been priced")
        subtotal = total((l.subtotal for l in self.lines), self.currency)
        discounts = total((l.discount for l in self.lines), self.currency) + self.coupon_discount
        return subtotal - discounts + total((l.tax for l in self.lines), self.currency)

    def transition(self, target: str) -> None:
        if target not in TRANSITIONS.get(self.status, set()):
            raise InvalidTransition(self.status, target)
        if target == "placed" and not self.lines:
            raise OrderError("Cannot place an empty order")
        previous, self.status = self.status, target
        self.history.append((target, datetime.now(timezone.utc)))
        self.bus.publish(f"order.{target}", order_id=self.order_id, previous=previous)

    def place(self):
        self.transition("placed")

    def mark_paid(self):
        self.transition("paid")

    def cancel(self):
        self.transition("cancelled")

    @property
    def is_open(self) -> bool:
        return self.status not in ("delivered", "cancelled", "partially_returned", "returned")
