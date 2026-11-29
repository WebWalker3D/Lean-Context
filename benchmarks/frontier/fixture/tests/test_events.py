from stockroom.events import EventBus, NULL_BUS


def test_publish_and_wildcards():
    bus = EventBus()
    seen = []
    bus.subscribe("order.placed", lambda e: seen.append(("exact", e.name)))
    bus.subscribe("order.*", lambda e: seen.append(("prefix", e.name)))
    bus.subscribe("*", lambda e: seen.append(("all", e.name)))
    bus.publish("order.placed", order_id="X")
    bus.publish("stock.received")
    assert seen == [("exact", "order.placed"), ("prefix", "order.placed"), ("all", "order.placed"),
                    ("all", "stock.received")]
    assert bus.names() == ["order.placed", "stock.received"]


def test_null_bus_keeps_no_history():
    NULL_BUS.publish("anything", x=1)
    assert NULL_BUS.history == []
