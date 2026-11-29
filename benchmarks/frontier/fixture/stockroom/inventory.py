"""Warehouse stock levels and reservations."""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import InsufficientStock, ValidationError
from .events import EventBus, NULL_BUS


@dataclass
class StockLevel:
    on_hand: int = 0
    reserved: int = 0

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved


@dataclass
class Warehouse:
    code: str
    region: str
    priority: int = 100
    levels: dict[str, StockLevel] = field(default_factory=dict)
    bus: EventBus = field(default=NULL_BUS, repr=False, compare=False)

    def level(self, sku: str) -> StockLevel:
        return self.levels.setdefault(sku, StockLevel())

    def available(self, sku: str) -> int:
        return self.level(sku).available

    def receive(self, sku: str, quantity: int) -> None:
        if quantity <= 0:
            raise ValidationError("Received quantity must be positive")
        self.level(sku).on_hand += quantity
        self.bus.publish("stock.received", warehouse=self.code, sku=sku, quantity=quantity)

    def can_reserve(self, sku: str, quantity: int) -> bool:
        return self.available(sku) >= quantity

    def reserve(self, sku: str, quantity: int) -> None:
        if quantity <= 0:
            raise ValidationError("Reserved quantity must be positive")
        if not self.can_reserve(sku, quantity):
            raise InsufficientStock(sku, quantity, self.available(sku))
        self.level(sku).reserved += quantity
        self.bus.publish("stock.reserved", warehouse=self.code, sku=sku, quantity=quantity)

    def release(self, sku: str, quantity: int) -> None:
        level = self.level(sku)
        if quantity <= 0 or quantity > level.reserved:
            raise ValidationError("Released quantity must be positive and reserved")
        level.reserved -= quantity
        self.bus.publish("stock.released", warehouse=self.code, sku=sku, quantity=quantity)

    def ship(self, sku: str, quantity: int) -> None:
        """Remove reserved stock that physically leaves the warehouse."""
        level = self.level(sku)
        if quantity <= 0 or quantity > level.reserved:
            raise ValidationError("Shipped quantity must be positive and reserved")
        level.reserved -= quantity
        level.on_hand -= quantity
        self.bus.publish("stock.shipped", warehouse=self.code, sku=sku, quantity=quantity)

    def adjust(self, sku: str, delta: int, reason: str) -> None:
        level = self.level(sku)
        if level.on_hand + delta < level.reserved:
            raise ValidationError("Adjustment would leave reserved stock unbacked")
        level.on_hand += delta
        self.bus.publish("stock.adjusted", warehouse=self.code, sku=sku, delta=delta, reason=reason)


class Inventory:
    def __init__(self, warehouses=(), bus: EventBus = NULL_BUS):
        self.bus = bus
        self.warehouses: dict[str, Warehouse] = {}
        for warehouse in warehouses:
            self.add_warehouse(warehouse)

    def add_warehouse(self, warehouse: Warehouse) -> None:
        if warehouse.code in self.warehouses:
            raise ValidationError(f"Duplicate warehouse {warehouse.code}")
        warehouse.bus = self.bus
        self.warehouses[warehouse.code] = warehouse

    def total_available(self, sku: str) -> int:
        return sum(w.available(sku) for w in self.warehouses.values())

    def by_priority(self, region: str | None = None) -> list[Warehouse]:
        ordered = sorted(self.warehouses.values(), key=lambda w: (w.priority, w.code))
        if region is None:
            return ordered
        local = [w for w in ordered if w.region == region]
        return local + [w for w in ordered if w.region != region]

    def low_stock(self, threshold: int) -> list[tuple[str, str, int]]:
        rows = []
        for warehouse in self.warehouses.values():
            for sku, level in warehouse.levels.items():
                if level.available <= threshold:
                    rows.append((warehouse.code, sku, level.available))
        return sorted(rows)
