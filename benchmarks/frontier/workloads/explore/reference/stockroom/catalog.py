"""Product catalog with SKU validation and category lookup."""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from .errors import UnknownSKU, ValidationError
from .money import Money

SKU_PATTERN = re.compile(r"^[A-Z]{3}-\d{4}(?:-[A-Z0-9]{1,4})?$")


def normalize_sku(raw: str) -> str:
    sku = raw.strip().upper()
    if not SKU_PATTERN.match(sku):
        raise ValidationError(f"Invalid SKU: {raw!r}")
    return sku


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    price: Money
    category: str = "general"
    weight_grams: int = 0
    taxable: bool = True
    tags: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self):
        object.__setattr__(self, "sku", normalize_sku(self.sku))
        if not self.name.strip():
            raise ValidationError("Product name is required")
        if self.price.value < 0:
            raise ValidationError("Product price cannot be negative")
        if self.weight_grams < 0:
            raise ValidationError("Product weight cannot be negative")


class Catalog:
    def __init__(self, products=()):
        self._products: dict[str, Product] = {}
        for product in products:
            self.add(product)

    def add(self, product: Product) -> None:
        if product.sku in self._products:
            raise ValidationError(f"Duplicate SKU: {product.sku}")
        self._products[product.sku] = product

    def replace(self, product: Product) -> None:
        self._products[product.sku] = product

    def get(self, sku: str) -> Product | None:
        """Return the product for ``sku``, or ``None`` when it is not listed."""
        try:
            key = normalize_sku(sku)
        except ValidationError:
            return None
        return self._products.get(key)

    def lookup(self, sku: str) -> Product:
        """Return the product for ``sku``; raise :class:`UnknownSKU` otherwise."""
        product = self.get(sku)
        if product is None:
            raise UnknownSKU(sku)
        return product

    def __contains__(self, sku: str) -> bool:
        return self.get(sku) is not None

    def __len__(self) -> int:
        return len(self._products)

    def __iter__(self):
        return iter(sorted(self._products.values(), key=lambda p: p.sku))

    def in_category(self, category: str) -> list[Product]:
        return [p for p in self if p.category == category]

    def with_tag(self, tag: str) -> list[Product]:
        return [p for p in self if tag in p.tags]

    def search(self, text: str) -> list[Product]:
        needle = text.casefold()
        return [p for p in self if needle in p.name.casefold() or needle in p.sku.casefold()]
