"""Tasks: create, inspect, stream, approve and cancel."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from repopilot.api.deps import ContainerDep, SessionDep, rate_limited
from repopilot.api.schemas import ApprovalRequest, TaskCreate, TaskEventOut, TaskOut, TaskSummary
from repopilot.db.models import (
    TERMINAL_STATUSES,
    IndexStatus,
    Repository,
    Task,
    TaskEvent,
    TaskStatus,
)
from repopilot.errors import ConflictError, NotFoundError, ValidationFailedError
from repopilot.orchestrator.engine import event_payload

router = APIRouter(prefix="/tasks", tags=["tasks"])


async def _get_task(session: SessionDep, task_id: uuid.UUID) -> Task:
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    return task


def _out(task: Task, container: ContainerDep) -> TaskOut:
    out = TaskOut.model_validate(task)
    out.running = container.runner.is_running(task.id)
    return out


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TaskOut,
    dependencies=[Depends(rate_limited)],
)
async def create_task(body: TaskCreate, session: SessionDep, container: ContainerDep) -> TaskOut:
    repo = await session.get(Repository, body.repository_id)
    if repo is None:
        raise NotFoundError("Repository not found")
    if repo.status != IndexStatus.READY:
        raise ConflictError(f"Repository index is {repo.status.value}; wait until it is ready")

    title, description = body.title, body.description
    if body.issue_number is not None:
        if not (repo.github_owner and repo.github_repo):
            raise ValidationFailedError("issue_number requires a GitHub repository")
        issue = await container.github.get_issue(
            repo.github_owner, repo.github_repo, body.issue_number
        )
        title = title or issue.title
        comments = "\n\n".join(f"Comment:\n{c}" for c in issue.comments)
        description = (
            description or ""
        ) + f"\n\nGitHub issue #{issue.number} ({issue.url}):\n{issue.body}\n\n{comments}"
    assert title and description
    task = Task(
        repository_id=repo.id,
        title=title,
        description=description.strip(),
        issue_number=body.issue_number,
    )
    session.add(task)
    await session.commit()
    await container.engine.emit(task.id, "status", "queued", data={"status": "queued"})
    container.runner.schedule(task.id)
    return _out(task, container)


@router.get("", response_model=list[TaskSummary])
async def list_tasks(
    session: SessionDep, repository_id: uuid.UUID | None = None, limit: int = 50
) -> list[Task]:
    query = select(Task).order_by(Task.created_at.desc()).limit(min(limit, 200))
    if repository_id is not None:
        query = query.where(Task.repository_id == repository_id)
    return list((await session.execute(query)).scalars())


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(task_id: uuid.UUID, session: SessionDep, container: ContainerDep) -> TaskOut:
    return _out(await _get_task(session, task_id), container)


@router.get("/{task_id}/events", response_model=list[TaskEventOut])
async def list_events(task_id: uuid.UUID, session: SessionDep, after: int = 0) -> list[TaskEvent]:
    await _get_task(session, task_id)
    result = await session.execute(
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id, TaskEvent.id > after)
        .order_by(TaskEvent.id)
    )
    return list(result.scalars())


@router.get("/{task_id}/stream")
async def stream_events(
    task_id: uuid.UUID,
    request: Request,
    container: ContainerDep,
    last_event_id: str | None = Header(default=None),
) -> EventSourceResponse:
    """Server-sent events: replays persisted events after Last-Event-ID, then streams live."""
    async with container.db.sessionmaker() as session:
        await _get_task(session, task_id)
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0

    async def generator() -> AsyncIterator[dict[str, Any]]:
        nonlocal cursor
        live = await container.bus.subscribe(f"task:{task_id}")
        try:
            async with container.db.sessionmaker() as session:
                backlog = await session.execute(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == task_id, TaskEvent.id > cursor)
                    .order_by(TaskEvent.id)
                )
                for event in backlog.scalars():
                    cursor = event.id
                    yield {
                        "id": str(event.id),
                        "event": "task_event",
                        "data": json.dumps(event_payload(event)),
                    }
                status_now = await session.scalar(select(Task.status).where(Task.id == task_id))
            if status_now in TERMINAL_STATUSES:
                return
            async for payload in live:
                if payload["id"] <= cursor:
                    continue
                cursor = payload["id"]
                yield {"id": str(payload["id"]), "event": "task_event", "data": json.dumps(payload)}
                if (
                    payload["type"] == "status"
                    and TaskStatus(payload["data"]["status"]) in TERMINAL_STATUSES
                ):
                    return
                if await request.is_disconnected():
                    return
        finally:
            await live.aclose()

    return EventSourceResponse(generator(), ping=15)


@router.post("/{task_id}/approval", response_model=TaskOut)
async def decide(
    task_id: uuid.UUID, body: ApprovalRequest, session: SessionDep, container: ContainerDep
) -> TaskOut:
    await container.engine.decide(task_id, approve=body.approve, comment=body.comment)
    if body.approve:
        container.runner.schedule(task_id)
    session.expire_all()
    return _out(await _get_task(session, task_id), container)


@router.post("/{task_id}/cancel", response_model=TaskOut)
async def cancel(task_id: uuid.UUID, session: SessionDep, container: ContainerDep) -> TaskOut:
    await container.runner.cancel(task_id)
    session.expire_all()
    return _out(await _get_task(session, task_id), container)
