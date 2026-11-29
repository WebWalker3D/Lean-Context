"""Regional sales tax rates."""
from __future__ import annotations

from decimal import Decimal

from .errors import UnknownRegion
from .money import Money

RATES = {
    "US-CA": Decimal("0.0725"),
    "US-NY": Decimal("0.04"),
    "US-TX": Decimal("0.0625"),
    "US-OR": Decimal("0"),
    "CA-ON": Decimal("0.13"),
    "CA-QC": Decimal("0.14975"),
    "GB": Decimal("0.20"),
    "DE": Decimal("0.19"),
}

EXEMPT_CATEGORIES = {"US-NY": {"grocery"}, "US-CA": {"grocery"}, "GB": {"books"}}


def normalize_region(region: str) -> str:
    return region.strip().upper().replace("_", "-")


def rate_for(region: str) -> Decimal:
    key = normalize_region(region)
    try:
        return RATES[key]
    except KeyError:
        raise UnknownRegion(key) from None


def is_exempt(region: str, category: str) -> bool:
    return category in EXEMPT_CATEGORIES.get(normalize_region(region), set())


def tax_on(amount: Money, region: str, category: str = "general") -> Money:
    if is_exempt(region, category):
        return Money.zero(amount.currency)
    return amount * rate_for(region)
