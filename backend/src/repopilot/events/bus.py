"""Task event fan-out for live streaming.

Events are persisted in PostgreSQL first (the source of truth for replay); the bus only
notifies live subscribers. ``subscribe`` registers immediately, so a caller can subscribe,
replay the backlog from the database, then consume live events without a gap. The in-memory
bus serves a single API process; the Redis bus lets several API replicas share one stream.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import defaultdict
from typing import Any, Protocol

import redis.asyncio as redis


class Subscription(Protocol):
    def __aiter__(self) -> Subscription: ...

    async def __anext__(self) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...


class EventBus(Protocol):
    async def publish(self, channel: str, event: dict[str, Any]) -> None: ...

    async def subscribe(self, channel: str) -> Subscription: ...

    async def aclose(self) -> None: ...


class _QueueSubscription:
    def __init__(self, bus: InMemoryEventBus, channel: str, maxsize: int) -> None:
        self._bus = bus
        self._channel = channel
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize)

    def __aiter__(self) -> _QueueSubscription:
        return self

    async def __anext__(self) -> dict[str, Any]:
        return await self.queue.get()

    async def aclose(self) -> None:
        self._bus._detach(self._channel, self)


class InMemoryEventBus:
    def __init__(self, max_queue: int = 1000) -> None:
        self._subscribers: dict[str, set[_QueueSubscription]] = defaultdict(set)
        self._max_queue = max_queue

    async def publish(self, channel: str, event: dict[str, Any]) -> None:
        for subscription in list(self._subscribers.get(channel, ())):
            with contextlib.suppress(asyncio.QueueFull):
                subscription.queue.put_nowait(event)

    async def subscribe(self, channel: str) -> _QueueSubscription:
        subscription = _QueueSubscription(self, channel, self._max_queue)
        self._subscribers[channel].add(subscription)
        return subscription

    def _detach(self, channel: str, subscription: _QueueSubscription) -> None:
        subscribers = self._subscribers.get(channel)
        if subscribers is not None:
            subscribers.discard(subscription)
            if not subscribers:
                del self._subscribers[channel]

    def subscriber_count(self, channel: str) -> int:
        return len(self._subscribers.get(channel, ()))

    async def aclose(self) -> None:
        self._subscribers.clear()


class _RedisSubscription:
    def __init__(self, pubsub: Any) -> None:
        self._pubsub = pubsub

    def __aiter__(self) -> _RedisSubscription:
        return self

    async def __anext__(self) -> dict[str, Any]:
        while True:
            message = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=None)
            if message and message.get("type") == "message":
                return json.loads(message["data"])  # type: ignore[no-any-return]

    async def aclose(self) -> None:
        await self._pubsub.unsubscribe()
        await self._pubsub.aclose()


class RedisEventBus:
    def __init__(self, url: str) -> None:
        self._redis = redis.from_url(url, decode_responses=True)

    async def publish(self, channel: str, event: dict[str, Any]) -> None:
        await self._redis.publish(f"repopilot:{channel}", json.dumps(event, default=str))

    async def subscribe(self, channel: str) -> _RedisSubscription:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(f"repopilot:{channel}")
        return _RedisSubscription(pubsub)

    async def aclose(self) -> None:
        await self._redis.aclose()
