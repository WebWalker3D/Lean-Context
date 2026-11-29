"""Customer records and loyalty tiers."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .errors import ValidationError
from .money import Money

TIERS = ("standard", "silver", "gold", "platinum")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class Customer:
    customer_id: str
    name: str
    email: str
    region: str
    tier: str = "standard"
    lifetime_spend: Money = Money.zero()

    def __post_init__(self):
        if not _EMAIL.match(self.email):
            raise ValidationError(f"Invalid email: {self.email!r}")
        if self.tier not in TIERS:
            raise ValidationError(f"Unknown tier: {self.tier!r}")

    def record_purchase(self, amount: Money) -> None:
        self.lifetime_spend = self.lifetime_spend + amount
        self.tier = tier_for_spend(self.lifetime_spend)


def tier_for_spend(spend: Money) -> str:
    value = spend.to_decimal()
    if value >= 10000:
        return "platinum"
    if value >= 2500:
        return "gold"
    if value >= 500:
        return "silver"
    return "standard"


class CustomerDirectory:
    def __init__(self, customers=()):
        self._by_id: dict[str, Customer] = {}
        for customer in customers:
            self.add(customer)

    def add(self, customer: Customer) -> None:
        if customer.customer_id in self._by_id:
            raise ValidationError(f"Duplicate customer {customer.customer_id}")
        self._by_id[customer.customer_id] = customer

    def get(self, customer_id: str) -> Customer:
        try:
            return self._by_id[customer_id]
        except KeyError:
            raise ValidationError(f"Unknown customer {customer_id}") from None

    def in_tier(self, tier: str) -> list[Customer]:
        return sorted((c for c in self._by_id.values() if c.tier == tier), key=lambda c: c.customer_id)

    def __len__(self) -> int:
        return len(self._by_id)
