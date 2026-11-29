"""Sales and inventory reports."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .catalog import Catalog
from .inventory import Inventory
from .money import quantize
from .orders import Order


@dataclass
class SalesSummary:
    orders: int
    units: int
    revenue: Decimal
    by_category: dict[str, Decimal]
    average_order: Decimal


def sales_summary(orders: list[Order], catalog: Catalog) -> SalesSummary:
    """Summarize delivered and shipped orders. Revenue excludes tax."""
    counted = [o for o in orders if o.status in ("shipped", "delivered")]
    revenue = Decimal(0)
    units = 0
    by_category: dict[str, Decimal] = defaultdict(Decimal)
    for order in counted:
        for line in order.lines:
            net = (line.subtotal - line.discount).to_decimal()
            revenue += net
            units += line.quantity
            product = catalog.get(line.sku)
            category = product.category if product is not None else "unknown"
            by_category[category] += net
        if order.coupon_discount is not None:
            revenue -= order.coupon_discount.to_decimal()
    average = revenue / len(counted) if counted else Decimal(0)
    return SalesSummary(len(counted), units, quantize(revenue, "USD"),
                        {k: quantize(v, "USD") for k, v in by_category.items()}, quantize(average, "USD"))


def inventory_valuation(inventory: Inventory, catalog: Catalog) -> dict[str, Decimal]:
    values: dict[str, Decimal] = defaultdict(Decimal)
    for warehouse in inventory.warehouses.values():
        for sku, level in warehouse.levels.items():
            product = catalog.get(sku)
            if product is None:
                continue
            values[warehouse.code] += product.price.to_decimal() * level.on_hand
    return {code: quantize(value, "USD") for code, value in sorted(values.items())}


def top_products(orders: list[Order], limit: int = 5) -> list[tuple[str, int]]:
    counts: dict[str, int] = defaultdict(int)
    for order in orders:
        if order.status == "cancelled":
            continue
        for line in order.lines:
            counts[line.sku] += line.quantity
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
