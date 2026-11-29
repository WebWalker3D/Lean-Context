"""Sales and inventory reports."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .catalog import Catalog
from .inventory import Inventory
from .orders import Order


@dataclass
class SalesSummary:
    orders: int
    units: int
    revenue: float
    by_category: dict[str, float]
    average_order: float


def sales_summary(orders: list[Order], catalog: Catalog) -> SalesSummary:
    """Summarize delivered and shipped orders. Revenue excludes tax."""
    counted = [o for o in orders if o.status in ("shipped", "delivered")]
    revenue = 0.0
    units = 0
    by_category: dict[str, float] = defaultdict(float)
    for order in counted:
        for line in order.lines:
            net = (line.subtotal - line.discount).amount
            revenue += net
            units += line.quantity
            product = catalog.lookup(line.sku)
            category = product.category if product is not None else "unknown"
            by_category[category] += net
        if order.coupon_discount is not None:
            revenue -= order.coupon_discount.amount
    average = revenue / len(counted) if counted else 0.0
    return SalesSummary(len(counted), units, round(revenue, 2), dict(by_category), round(average, 2))


def inventory_valuation(inventory: Inventory, catalog: Catalog) -> dict[str, float]:
    values: dict[str, float] = defaultdict(float)
    for warehouse in inventory.warehouses.values():
        for sku, level in warehouse.levels.items():
            product = catalog.lookup(sku)
            if product is None:
                continue
            values[warehouse.code] += product.price.amount * level.on_hand
    return {code: round(value, 2) for code, value in sorted(values.items())}


def top_products(orders: list[Order], limit: int = 5) -> list[tuple[str, int]]:
    counts: dict[str, int] = defaultdict(int)
    for order in orders:
        if order.status == "cancelled":
            continue
        for line in order.lines:
            counts[line.sku] += line.quantity
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
