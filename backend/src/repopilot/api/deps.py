"""FastAPI dependencies: container access, DB sessions, auth and rate limiting."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from repopilot.container import Container
from repopilot.errors import AppError, RateLimitedError


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


def get_container(request: Request) -> Container:
    return request.app.state.container  # type: ignore[no-any-return]


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_session(container: ContainerDep) -> AsyncIterator[AsyncSession]:
    async with container.db.sessionmaker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def require_api_key(
    container: ContainerDep, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected = container.settings.api_key
    if expected is None:
        return
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode(), expected.get_secret_value().encode()):
        raise UnauthorizedError("Missing or invalid API key")


class SlidingWindowLimiter:
    """Per-client sliding window. In-process by design; put a shared limiter at the gateway
    when running several replicas."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            raise RateLimitedError(f"Rate limit of {limit} requests per minute exceeded")
        hits.append(now)


limiter = SlidingWindowLimiter()


async def rate_limited(request: Request, container: ContainerDep) -> None:
    client = request.client.host if request.client else "unknown"
    limiter.check(f"{client}:{request.url.path}", container.settings.rate_limit_per_minute)
