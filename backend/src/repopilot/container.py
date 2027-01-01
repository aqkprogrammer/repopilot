"""Process-wide service container, built once in the FastAPI lifespan."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

from repopilot.config import Settings
from repopilot.db.session import Database
from repopilot.events.bus import EventBus, InMemoryEventBus, RedisEventBus
from repopilot.github.client import GitHubClient
from repopilot.ingestion.indexer import RepositoryIndexer
from repopilot.llm.base import EmbeddingProvider, LLMProvider
from repopilot.llm.factory import build_embeddings, build_llm
from repopilot.logs import get_logger
from repopilot.orchestrator.engine import Dependencies, TaskEngine
from repopilot.orchestrator.runner import TaskRunner
from repopilot.sandbox.runner import Sandbox, build_sandbox

log = get_logger(__name__)


@dataclass
class Container:
    settings: Settings
    db: Database
    bus: EventBus
    llm: LLMProvider | None
    embeddings: EmbeddingProvider | None
    sandbox: Sandbox | None
    github: GitHubClient
    indexer: RepositoryIndexer
    engine: TaskEngine
    runner: TaskRunner
    _jobs: set[asyncio.Task[Any]] = field(default_factory=set)

    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> None:
        """Fire-and-forget background job that is tracked for graceful shutdown."""
        job = asyncio.create_task(self._guard(coro, name), name=name)
        self._jobs.add(job)
        job.add_done_callback(self._jobs.discard)

    @staticmethod
    async def _guard(coro: Coroutine[Any, Any, Any], name: str) -> None:
        try:
            await coro
        except Exception:
            log.exception("background_job_failed", job=name)

    async def aclose(self) -> None:
        await self.runner.shutdown()
        for job in list(self._jobs):
            job.cancel()
        if self._jobs:
            await asyncio.wait(self._jobs, timeout=10)
        for closable in (self.llm, self.embeddings, self.github, self.bus):
            if closable is not None:
                await closable.aclose()
        await self.db.dispose()


def build_container(
    settings: Settings,
    *,
    llm: LLMProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
    sandbox: Sandbox | None = None,
    github: GitHubClient | None = None,
    use_defaults: bool = True,
) -> Container:
    """Wire services from settings. Tests pass explicit doubles with ``use_defaults=False``."""
    db = Database(settings.database_url)
    bus: EventBus = RedisEventBus(settings.redis_url) if settings.redis_url else InMemoryEventBus()
    if use_defaults:
        llm = llm or build_llm(settings)
        embeddings = embeddings or build_embeddings(settings)
        sandbox = sandbox or build_sandbox(settings)
    github = github or GitHubClient(
        api_url=settings.github_api_url,
        token=settings.github_token.get_secret_value() if settings.github_token else None,
    )
    engine = TaskEngine(
        Dependencies(
            db=db,
            settings=settings,
            bus=bus,
            llm=llm,
            embeddings=embeddings,
            sandbox=sandbox,
            github=github,
        )
    )
    return Container(
        settings=settings,
        db=db,
        bus=bus,
        llm=llm,
        embeddings=embeddings,
        sandbox=sandbox,
        github=github,
        indexer=RepositoryIndexer(db, settings, embeddings),
        engine=engine,
        runner=TaskRunner(engine),
    )
