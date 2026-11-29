"""A tiny synchronous publish/subscribe bus."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class Event:
    name: str
    data: dict = field(default_factory=dict)


class EventBus:
    def __init__(self):
        self._handlers: dict[str, list[Callable[[Event], None]]] = defaultdict(list)
        self.history: list[Event] = []

    def subscribe(self, name: str, handler: Callable[[Event], None]) -> None:
        self._handlers[name].append(handler)

    def publish(self, name: str, **data) -> Event:
        event = Event(name, dict(data))
        self.history.append(event)
        for pattern, handlers in list(self._handlers.items()):
            if pattern == name or pattern == "*" or (pattern.endswith(".*") and name.startswith(pattern[:-1])):
                for handler in list(handlers):
                    handler(event)
        return event

    def names(self) -> list[str]:
        return [event.name for event in self.history]


class _NullBus(EventBus):
    def publish(self, name: str, **data) -> Event:
        return Event(name, dict(data))


NULL_BUS = _NullBus()
