"""Runs task state machines as background asyncio tasks with bounded concurrency."""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from repopilot.db.models import APPROVAL_STATUSES, TERMINAL_STATUSES, Task
from repopilot.logs import get_logger
from repopilot.orchestrator.engine import TaskEngine

log = get_logger(__name__)


class TaskRunner:
    def __init__(self, engine: TaskEngine, max_concurrent: int = 2) -> None:
        self.engine = engine
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._running: dict[uuid.UUID, asyncio.Task[None]] = {}

    def schedule(self, task_id: uuid.UUID) -> bool:
        """Start (or resume) a task. Returns False if it is already running."""
        existing = self._running.get(task_id)
        if existing is not None and not existing.done():
            return False
        self._running[task_id] = asyncio.create_task(self._run(task_id), name=f"task-{task_id}")
        return True

    def is_running(self, task_id: uuid.UUID) -> bool:
        job = self._running.get(task_id)
        return job is not None and not job.done()

    async def _run(self, task_id: uuid.UUID) -> None:
        async with self._semaphore:
            try:
                await self.engine.run(task_id)
            except asyncio.CancelledError:
                log.info("task_run_cancelled", task_id=str(task_id))
                raise
            except Exception:
                log.exception("task_run_crashed", task_id=str(task_id))
            finally:
                self._running.pop(task_id, None)

    async def cancel(self, task_id: uuid.UUID) -> None:
        await self.engine.cancel(task_id)
        job = self._running.get(task_id)
        if job is not None:
            job.cancel()

    async def resume_unfinished(self) -> int:
        """After a restart, resume every task that was mid-flight."""
        async with self.engine.deps.db.sessionmaker() as session:
            result = await session.execute(
                select(Task.id).where(Task.status.not_in([*TERMINAL_STATUSES, *APPROVAL_STATUSES]))
            )
            ids = list(result.scalars())
        for task_id in ids:
            self.schedule(task_id)
        if ids:
            log.info("tasks_resumed", count=len(ids))
        return len(ids)

    async def shutdown(self, timeout: float = 10.0) -> None:
        jobs = [job for job in self._running.values() if not job.done()]
        for job in jobs:
            job.cancel()
        if jobs:
            await asyncio.wait(jobs, timeout=timeout)
