"""Domain exceptions."""


class StockroomError(Exception):
    """Base class for all domain errors."""


class ValidationError(StockroomError, ValueError):
    pass


class CurrencyMismatch(StockroomError):
    pass


class InsufficientStock(StockroomError):
    def __init__(self, sku: str, requested: int, available: int):
        super().__init__(f"{sku}: requested {requested}, available {available}")
        self.sku = sku
        self.requested = requested
        self.available = available


class OrderError(StockroomError):
    pass


class InvalidTransition(OrderError):
    def __init__(self, current: str, target: str):
        super().__init__(f"Cannot move order from {current!r} to {target!r}")
        self.current = current
        self.target = target


class UnknownSKU(StockroomError, KeyError):
    def __init__(self, sku: str):
        super().__init__(f"Unknown SKU {sku!r}")
        self.sku = sku

    def __str__(self) -> str:
        return self.args[0]


class UnknownRegion(StockroomError, KeyError):
    pass
