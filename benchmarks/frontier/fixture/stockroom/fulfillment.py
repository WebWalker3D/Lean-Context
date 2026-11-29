"""Allocate order lines to warehouses and ship them."""
from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import Catalog
from .errors import InsufficientStock, OrderError
from .inventory import Inventory
from .orders import Order


@dataclass
class Allocation:
    order_id: str
    picks: list[tuple[str, str, int]] = field(default_factory=list)  # warehouse, sku, qty

    def quantity(self, sku: str) -> int:
        return sum(q for _, s, q in self.picks if s == sku)

    def warehouses(self) -> list[str]:
        return sorted({w for w, _, _ in self.picks})


def plan_allocation(order: Order, inventory: Inventory, *, allow_split: bool = True) -> Allocation:
    """Choose warehouses for every line without mutating stock."""
    plan = Allocation(order.order_id)
    ranked = inventory.by_priority(order.region)
    for line in order.lines:
        remaining = line.quantity
        if not allow_split:
            for warehouse in ranked:
                if warehouse.can_reserve(line.sku, remaining):
                    plan.picks.append((warehouse.code, line.sku, remaining))
                    remaining = 0
                    break
        else:
            for warehouse in ranked:
                take = min(remaining, warehouse.available(line.sku))
                if take > 0:
                    plan.picks.append((warehouse.code, line.sku, take))
                    remaining -= take
                if remaining == 0:
                    break
        if remaining:
            raise InsufficientStock(line.sku, line.quantity, line.quantity - remaining)
    return plan


def allocate(order: Order, inventory: Inventory, *, allow_split: bool = True) -> Allocation:
    if order.status != "paid":
        raise OrderError("Only paid orders can be allocated")
    plan = plan_allocation(order, inventory, allow_split=allow_split)
    done = []
    try:
        for code, sku, quantity in plan.picks:
            inventory.warehouses[code].reserve(sku, quantity)
            done.append((code, sku, quantity))
    except Exception:
        for code, sku, quantity in reversed(done):
            inventory.warehouses[code].release(sku, quantity)
        raise
    order.transition("allocated")
    return plan


def ship(order: Order, allocation: Allocation, inventory: Inventory) -> None:
    if order.status != "allocated":
        raise OrderError("Only allocated orders can ship")
    for code, sku, quantity in allocation.picks:
        inventory.warehouses[code].ship(sku, quantity)
    order.transition("shipped")


def shipping_weight(order: Order, catalog: Catalog) -> int:
    grams = 0
    for line in order.lines:
        product = catalog.lookup(line.sku)
        if product is None:
            continue
        grams += product.weight_grams * line.quantity
    return grams
