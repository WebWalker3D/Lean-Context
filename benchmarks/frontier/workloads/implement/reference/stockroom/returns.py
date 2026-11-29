"""Customer returns (RMAs): authorization, refunds and restocking."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import itertools

from .errors import ReturnError, ValidationError
from .inventory import Inventory
from .money import Money, total
from .orders import Order

RETURN_WINDOW_DAYS = 30
RESTOCKING_FEE = {"standard": Decimal("0.15"), "silver": Decimal("0.10"),
                  "gold": Decimal("0.05"), "platinum": Decimal("0")}
_ids = itertools.count(1)


@dataclass
class ReturnLine:
    sku: str
    quantity: int
    refund: Money
    restocking_fee: Money


@dataclass
class ReturnAuthorization:
    rma_id: str
    order_id: str
    lines: list[ReturnLine]
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "authorized"

    @property
    def refund_total(self) -> Money:
        currency = self.lines[0].refund.currency if self.lines else "USD"
        return total((line.refund for line in self.lines), currency)


def _delivered_at(order: Order) -> datetime:
    for state, when in reversed(order.history):
        if state == "delivered":
            return when
    raise ReturnError(f"Order {order.order_id} has no delivery record")


def authorize_return(order: Order, items: dict, tier: str, *, now: datetime | None = None) -> ReturnAuthorization:
    if order.status not in ("delivered", "partially_returned"):
        raise ReturnError(f"Order {order.order_id} is {order.status}, not delivered")
    if tier not in RESTOCKING_FEE:
        raise ReturnError(f"Unknown tier {tier!r}")
    now = now or datetime.now(timezone.utc)
    if now - _delivered_at(order) > timedelta(days=RETURN_WINDOW_DAYS):
        raise ReturnError("Return window has closed")
    if not items:
        raise ReturnError("Nothing to return")
    by_sku = {line.sku: line for line in order.lines}
    requested: dict[str, int] = {}
    for raw, quantity in items.items():
        sku = raw.strip().upper()
        line = by_sku.get(sku)
        if line is None:
            raise ReturnError(f"{sku} is not on order {order.order_id}")
        requested[sku] = requested.get(sku, 0) + quantity
    lines = []
    for sku, quantity in requested.items():
        line = by_sku[sku]
        remaining = line.quantity - order.returned.get(sku, 0)
        if quantity <= 0 or quantity > remaining:
            raise ReturnError(f"Cannot return {quantity} of {sku}; {remaining} returnable")
        if line.tax is None or line.discount is None:
            raise ReturnError("Order has not been priced")
        paid = line.subtotal - line.discount + line.tax
        gross = Money(paid.to_decimal() * quantity / line.quantity, paid.currency)
        fee = gross * RESTOCKING_FEE[tier]
        lines.append(ReturnLine(sku, quantity, gross - fee, fee))
    for line in lines:
        order.returned[line.sku] = order.returned.get(line.sku, 0) + line.quantity
    everything = all(order.returned.get(l.sku, 0) >= l.quantity for l in order.lines)
    order.transition("returned" if everything else "partially_returned")
    rma = ReturnAuthorization(f"RMA-{next(_ids):06d}", order.order_id, lines)
    order.bus.publish("return.authorized", rma_id=rma.rma_id, order_id=order.order_id)
    return rma


def receive_return(rma: ReturnAuthorization, inventory: Inventory, warehouse_code: str,
                   *, damaged=frozenset()) -> None:
    if rma.status != "authorized":
        raise ReturnError(f"{rma.rma_id} was already {rma.status}")
    try:
        warehouse = inventory.warehouses[warehouse_code]
    except KeyError:
        raise ValidationError(f"Unknown warehouse {warehouse_code}") from None
    damaged = {sku.upper() for sku in damaged}
    for line in rma.lines:
        if line.sku in damaged:
            inventory.bus.publish("return.damaged", rma_id=rma.rma_id, sku=line.sku, quantity=line.quantity)
        else:
            warehouse.receive(line.sku, line.quantity)
    rma.status = "received"
    inventory.bus.publish("return.received", rma_id=rma.rma_id, warehouse=warehouse_code)
