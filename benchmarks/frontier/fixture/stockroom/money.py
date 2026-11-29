"""Exact decimal money values with explicit currencies."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from .errors import CurrencyMismatch, ValidationError

_MINOR_UNITS = {"USD": 2, "EUR": 2, "GBP": 2, "CAD": 2, "JPY": 0}


def minor_units(currency: str) -> int:
    try:
        return _MINOR_UNITS[currency]
    except KeyError:
        raise ValidationError(f"Unsupported currency: {currency!r}") from None


def quantize(value: Decimal, currency: str) -> Decimal:
    """Round to the currency's minor unit using commercial (half-up) rounding."""
    exponent = Decimal(1).scaleb(-minor_units(currency))
    return value.quantize(exponent, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, order=False)
class Money:
    value: Decimal
    currency: str = "USD"

    def __post_init__(self):
        if not isinstance(self.value, Decimal):
            try:
                object.__setattr__(self, "value", Decimal(str(self.value)))
            except InvalidOperation:
                raise ValidationError(f"Invalid money value: {self.value!r}") from None
        minor_units(self.currency)
        object.__setattr__(self, "value", quantize(self.value, self.currency))

    @classmethod
    def zero(cls, currency: str = "USD") -> "Money":
        return cls(Decimal(0), currency)

    @classmethod
    def parse(cls, text: str, currency: str = "USD") -> "Money":
        cleaned = text.strip().replace(",", "")
        if cleaned.startswith("$"):
            cleaned = cleaned[1:]
        return cls(Decimal(cleaned), currency)

    @property
    def amount(self) -> float:
        """Deprecated float view; loses precision. Prefer :meth:`to_decimal`."""
        return float(self.value)

    def to_decimal(self) -> Decimal:
        return self.value

    def _check(self, other: "Money") -> None:
        if not isinstance(other, Money):
            raise TypeError(f"Expected Money, got {type(other).__name__}")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"{self.currency} != {other.currency}")

    def __add__(self, other: "Money") -> "Money":
        self._check(other)
        return Money(self.value + other.value, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        self._check(other)
        return Money(self.value - other.value, self.currency)

    def __mul__(self, factor) -> "Money":
        if isinstance(factor, Money):
            raise TypeError("Cannot multiply money by money")
        return Money(self.value * Decimal(str(factor)), self.currency)

    __rmul__ = __mul__

    def __neg__(self) -> "Money":
        return Money(-self.value, self.currency)

    def __lt__(self, other: "Money") -> bool:
        self._check(other)
        return self.value < other.value

    def __le__(self, other: "Money") -> bool:
        self._check(other)
        return self.value <= other.value

    def __gt__(self, other: "Money") -> bool:
        self._check(other)
        return self.value > other.value

    def __ge__(self, other: "Money") -> bool:
        self._check(other)
        return self.value >= other.value

    def is_zero(self) -> bool:
        return self.value == 0

    def allocate(self, ratios: list[int]) -> list["Money"]:
        """Split into parts proportional to ratios without losing minor units."""
        if not ratios or any(r < 0 for r in ratios) or sum(ratios) == 0:
            raise ValidationError("Allocation ratios must be non-negative and not all zero")
        unit = Decimal(1).scaleb(-minor_units(self.currency))
        total_units = int(self.value / unit)
        weight = sum(ratios)
        shares = [total_units * r // weight for r in ratios]
        remainder = total_units - sum(shares)
        for index in range(remainder):
            shares[index % len(shares)] += 1
        return [Money(unit * share, self.currency) for share in shares]

    def format(self) -> str:
        symbol = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CA$", "JPY": "¥"}[self.currency]
        sign = "-" if self.value < 0 else ""
        places = minor_units(self.currency)
        return f"{sign}{symbol}{abs(self.value):,.{places}f}"

    def __str__(self) -> str:
        return self.format()


def total(values, currency: str = "USD") -> Money:
    result = Money.zero(currency)
    for value in values:
        result = result + value
    return result
