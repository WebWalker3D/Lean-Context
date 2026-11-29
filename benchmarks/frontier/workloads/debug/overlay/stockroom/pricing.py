"""Price rules and the order pricing pipeline.

Pipeline order: line subtotals -> rule discounts (best single rule per line)
-> order-level coupon -> tax per line on the discounted amount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .catalog import Product
from .errors import ValidationError
from .money import Money, total
from . import tax


@dataclass(frozen=True)
class PriceRule:
    """Base rule. Subclasses return the discount for one line."""
    name: str

    def discount(self, product: Product, quantity: int) -> Money:
        raise NotImplementedError


@dataclass(frozen=True)
class CategoryPercentOff(PriceRule):
    category: str = "general"
    percent: Decimal = Decimal(0)

    def discount(self, product, quantity):
        if product.category != self.category:
            return Money.zero(product.price.currency)
        return product.price * quantity * (Decimal(self.percent) / 100)


@dataclass(frozen=True)
class BuyXGetY(PriceRule):
    sku: str = ""
    buy: int = 1
    free: int = 1

    def discount(self, product, quantity):
        if product.sku != self.sku:
            return Money.zero(product.price.currency)
        group = self.buy + self.free
        return product.price * ((quantity // self.buy) * self.free)


@dataclass(frozen=True)
class BulkTier(PriceRule):
    """Percent off when the line quantity reaches a threshold."""
    threshold: int = 10
    percent: Decimal = Decimal(0)
    tags: frozenset[str] = field(default_factory=frozenset)

    def discount(self, product, quantity):
        if quantity < self.threshold or (self.tags and not self.tags & product.tags):
            return Money.zero(product.price.currency)
        return product.price * quantity * (Decimal(self.percent) / 100)


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: Decimal = Decimal(0)
    minimum: Money = Money.zero()

    def applies_to(self, subtotal: Money) -> bool:
        return subtotal >= self.minimum


@dataclass
class PricedLine:
    sku: str
    quantity: int
    unit_price: Money
    subtotal: Money
    discount: Money
    rule: str | None
    tax: Money = None

    @property
    def net(self) -> Money:
        return self.subtotal - self.discount


@dataclass
class Quote:
    lines: list[PricedLine]
    coupon_discount: Money
    currency: str

    @property
    def subtotal(self) -> Money:
        return total((line.subtotal for line in self.lines), self.currency)

    @property
    def discounts(self) -> Money:
        return total((line.discount for line in self.lines), self.currency) + self.coupon_discount

    @property
    def tax(self) -> Money:
        return total((line.tax for line in self.lines), self.currency)

    @property
    def grand_total(self) -> Money:
        return self.subtotal - self.discounts + self.tax


def best_discount(product: Product, quantity: int, rules) -> tuple[Money, str | None]:
    best, name = Money.zero(product.price.currency), None
    for rule in rules:
        amount = rule.discount(product, quantity)
        if amount > best:
            best, name = amount, rule.name
    line_total = product.price * quantity
    return (line_total, name) if best > line_total else (best, name)


def quote(items, region: str, rules=(), coupon: Coupon | None = None) -> Quote:
    """Price ``items`` (an iterable of ``(Product, quantity)``) for a region."""
    items = list(items)
    if not items:
        raise ValidationError("Cannot quote an empty order")
    currency = items[0][0].price.currency
    lines = []
    for product, quantity in items:
        if quantity <= 0:
            raise ValidationError(f"Quantity for {product.sku} must be positive")
        subtotal = product.price * quantity
        discount, rule = best_discount(product, quantity, rules)
        lines.append(PricedLine(product.sku, quantity, product.price, subtotal, discount, rule))
    net = total((line.net for line in lines), currency)
    coupon_discount = Money.zero(currency)
    if coupon is not None and coupon.applies_to(net):
        coupon_discount = net * (Decimal(coupon.percent) / 100)
    # Spread the coupon across lines so each line is taxed on what was paid.
    shares = coupon_discount.allocate([max(int(line.net.value * 100), 0) for line in lines]) \
        if not coupon_discount.is_zero() else [Money.zero(currency)] * len(lines)
    by_sku = {product.sku: product for product, _ in items}
    for line, share in zip(lines, shares):
        product = by_sku[line.sku]
        taxable = (line.net - share) if product.taxable else Money.zero(currency)
        line.tax = tax.tax_on(taxable, region, product.category)
    return Quote(lines, coupon_discount, currency)
