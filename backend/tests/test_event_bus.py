import asyncio

from repopilot.events.bus import InMemoryEventBus


async def test_subscription_registers_before_first_read() -> None:
    bus = InMemoryEventBus()
    subscription = await bus.subscribe("task:1")
    await bus.publish("task:1", {"id": 1})  # published before anyone awaits the iterator
    await bus.publish("task:2", {"id": 99})
    assert await asyncio.wait_for(anext(subscription), 1) == {"id": 1}
    await subscription.aclose()
    assert bus.subscriber_count("task:1") == 0


async def test_fan_out_to_multiple_subscribers() -> None:
    bus = InMemoryEventBus()
    first, second = await bus.subscribe("c"), await bus.subscribe("c")
    await bus.publish("c", {"id": 7})
    assert (await anext(first))["id"] == (await anext(second))["id"] == 7
