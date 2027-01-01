"""Task state machine.

Each status maps to one step. A step loads the task, does its work, persists the result and
the next status, and emits events. ``run`` loops through steps until the task reaches an
approval gate or a terminal status, so a task can be resumed from any persisted state after a
restart. Human approval is a status, not an in-memory interrupt.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from repopilot.agents import agents
from repopilot.agents.context import format_files, format_hits, repository_tree
from repopilot.agents.schemas import Plan
from repopilot.config import Settings
from repopilot.db.models import (
    APPROVAL_STATUSES,
    TERMINAL_STATUSES,
    Repository,
    Task,
    TaskEvent,
    TaskStatus,
)
from repopilot.db.session import Database
from repopilot.errors import AppError, ConflictError, LLMNotConfiguredError, NotFoundError
from repopilot.events.bus import EventBus
from repopilot.github.client import GitHubClient
from repopilot.ingestion import git
from repopilot.llm.base import EmbeddingProvider, LLMProvider, LLMResult
from repopilot.logs import get_logger
from repopilot.memory.store import format_memories, recall, remember
from repopilot.sandbox.runner import Sandbox
from repopilot.search.hybrid import hybrid_search
from repopilot.workspace.workspace import TaskWorkspace, detect_test_command

log = get_logger(__name__)

TEST_COMMAND_MEMORY_KEY = "test_command"

# A step returns the next status, optionally with a human-readable detail.
StepResult = TaskStatus | tuple[TaskStatus, str]


def branch_name(task: Task) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", task.title.lower()).strip("-")[:40] or "task"
    return f"repopilot/{slug}-{str(task.id)[:8]}"


def event_payload(event: TaskEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "task_id": str(event.task_id),
        "type": event.type,
        "agent": event.agent,
        "message": event.message,
        "data": event.data,
        "created_at": event.created_at.isoformat(),
    }


@dataclass
class Dependencies:
    db: Database
    settings: Settings
    bus: EventBus
    llm: LLMProvider | None
    embeddings: EmbeddingProvider | None
    sandbox: Sandbox | None
    github: GitHubClient


class TaskEngine:
    def __init__(self, deps: Dependencies) -> None:
        self.deps = deps
        self.settings = deps.settings
        self._steps: dict[TaskStatus, Callable[[uuid.UUID], Awaitable[StepResult]]] = {
            TaskStatus.QUEUED: self._prepare,
            TaskStatus.PLANNING: self._plan,
            TaskStatus.IMPLEMENTING: self._implement,
            TaskStatus.TESTING: self._test,
            TaskStatus.REVIEWING: self._review,
            TaskStatus.CREATING_PR: self._create_pr,
        }

    # ------------------------------------------------------------------ public API

    async def run(self, task_id: uuid.UUID) -> TaskStatus:
        status = await self._status(task_id)
        while status in self._steps:
            try:
                outcome = await self._steps[status](task_id)
            except Exception as exc:
                error = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
                log.exception("task_step_failed", task_id=str(task_id), status=status.value)
                await self._transition(task_id, TaskStatus.FAILED, detail=error)
                await self.emit(task_id, "error", f"{status.value} failed: {error}")
                return TaskStatus.FAILED
            # A human may have cancelled while the step was running.
            if await self._status(task_id) == TaskStatus.CANCELLED:
                return TaskStatus.CANCELLED
            detail: str | None = None
            if isinstance(outcome, tuple):
                next_status, detail = outcome
            else:
                next_status = outcome
            await self._transition(task_id, next_status, detail=detail)
            status = next_status
        return status

    async def decide(self, task_id: uuid.UUID, *, approve: bool, comment: str | None) -> TaskStatus:
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id, with_for_update=True)
            if task is None:
                raise NotFoundError("Task not found")
            if task.status not in APPROVAL_STATUSES:
                raise ConflictError(f"Task is {task.status.value}; nothing awaits approval")
            gate = task.status
            if approve:
                task.status = (
                    TaskStatus.IMPLEMENTING
                    if gate == TaskStatus.AWAITING_PLAN_APPROVAL
                    else TaskStatus.CREATING_PR
                )
            else:
                task.status = TaskStatus.REJECTED
            task.status_detail = comment
            await session.commit()
            new_status = task.status
        verb = "approved" if approve else "rejected"
        await self.emit(
            task_id,
            "approval",
            f"Human {verb} at {gate.value}",
            data={"gate": gate.value, "approved": approve, "comment": comment},
        )
        await self.emit(task_id, "status", new_status.value, data={"status": new_status.value})
        return new_status

    async def cancel(self, task_id: uuid.UUID) -> None:
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id, with_for_update=True)
            if task is None:
                raise NotFoundError("Task not found")
            if task.status in TERMINAL_STATUSES:
                raise ConflictError(f"Task already {task.status.value}")
            task.status = TaskStatus.CANCELLED
            await session.commit()
        await self.emit(task_id, "status", "cancelled", data={"status": "cancelled"})

    async def emit(
        self,
        task_id: uuid.UUID,
        type_: str,
        message: str,
        *,
        agent: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        async with self.deps.db.sessionmaker() as session:
            event = TaskEvent(
                task_id=task_id, type=type_, agent=agent, message=message, data=data or {}
            )
            session.add(event)
            await session.commit()
            payload = event_payload(event)
        await self.deps.bus.publish(f"task:{task_id}", payload)

    # ------------------------------------------------------------------ helpers

    def _require_llm(self) -> LLMProvider:
        if self.deps.llm is None:
            raise LLMNotConfiguredError(
                "No LLM provider configured. Set REPOPILOT_LLM_PROVIDER to 'anthropic' or "
                "'openai_compatible'."
            )
        return self.deps.llm

    async def _status(self, task_id: uuid.UUID) -> TaskStatus:
        async with self.deps.db.sessionmaker() as session:
            status = await session.scalar(select(Task.status).where(Task.id == task_id))
        if status is None:
            raise NotFoundError("Task not found")
        return status

    async def _transition(
        self, task_id: uuid.UUID, status: TaskStatus, detail: str | None = None
    ) -> None:
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id)
            assert task is not None
            if task.status == status and detail is None:
                return
            task.status = status
            task.status_detail = detail
            await session.commit()
        await self.emit(
            task_id, "status", status.value, data={"status": status.value, "detail": detail}
        )

    async def _load(self, task_id: uuid.UUID) -> tuple[Task, Repository]:
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id)
            if task is None:
                raise NotFoundError("Task not found")
            repo = await session.get(Repository, task.repository_id)
            assert repo is not None
            return task, repo

    async def _update(self, task_id: uuid.UUID, **values: Any) -> None:
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id)
            assert task is not None
            for key, value in values.items():
                setattr(task, key, value)
            await session.commit()

    async def _record_llm(self, task_id: uuid.UUID, agent: str, result: LLMResult[Any]) -> None:
        usage = result.usage
        async with self.deps.db.sessionmaker() as session:
            task = await session.get(Task, task_id)
            assert task is not None
            task.input_tokens += usage.input_tokens
            task.output_tokens += usage.output_tokens
            await session.commit()
        await self.emit(
            task_id,
            "llm_call",
            f"{agent} called {usage.model}",
            agent=agent,
            data={
                "provider": usage.provider,
                "model": usage.model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "latency_ms": usage.latency_ms,
            },
        )

    def _workspace(self, task: Task) -> TaskWorkspace:
        assert task.base_commit is not None
        return TaskWorkspace.open(self.settings.worktrees_dir, str(task.id), task.base_commit)

    async def _context(
        self, task: Task, repo: Repository, query: str, files: list[str] | None = None
    ) -> agents.TaskContext:
        async with self.deps.db.sessionmaker() as session:
            tree = await repository_tree(session, repo.id)
            hits = await hybrid_search(
                session,
                repository_id=repo.id,
                query=query,
                limit=self.settings.context_chunks,
                embeddings=self.deps.embeddings,
                embedding_model=repo.embedding_model,
            )
            memories = format_memories(await recall(session, repo.id))
        plan = Plan.model_validate(task.plan) if task.plan else None
        ctx = agents.TaskContext(
            title=task.title,
            description=task.description,
            tree=tree,
            retrieved=format_hits(hits),
            memories=memories,
            plan=plan,
        )
        if files:
            ctx.files = format_files(self._workspace(task), files)
        return ctx

    # ------------------------------------------------------------------ steps

    async def _prepare(self, task_id: uuid.UUID) -> TaskStatus:
        task, repo = await self._load(task_id)
        if repo.head_commit is None:
            raise ConflictError("Repository has not been indexed yet")
        checkout = self.settings.repos_dir / str(repo.id)
        branch = task.branch_name or branch_name(task)
        await TaskWorkspace.create(
            checkout, self.settings.worktrees_dir, str(task.id), branch, repo.head_commit
        )
        await self._update(task_id, branch_name=branch, base_commit=repo.head_commit)
        await self.emit(
            task_id,
            "workspace",
            f"Created worktree on branch {branch}",
            data={"branch": branch, "base_commit": repo.head_commit},
        )
        return TaskStatus.PLANNING

    async def _plan(self, task_id: uuid.UUID) -> TaskStatus:
        llm = self._require_llm()
        task, repo = await self._load(task_id)
        ctx = await self._context(task, repo, f"{task.title}\n{task.description}")
        await self.emit(task_id, "agent_started", "Planning the change", agent="planner")
        result = await agents.plan_task(llm, ctx)
        await self._record_llm(task_id, "planner", result)
        plan = result.value
        await self._update(task_id, plan=plan.model_dump())
        await self.emit(task_id, "plan", plan.summary, agent="planner", data=plan.model_dump())
        if self.settings.require_plan_approval:
            return TaskStatus.AWAITING_PLAN_APPROVAL
        return TaskStatus.IMPLEMENTING

    async def _implement(self, task_id: uuid.UUID) -> TaskStatus:
        llm = self._require_llm()
        task, repo = await self._load(task_id)
        assert task.plan is not None
        plan = Plan.model_validate(task.plan)
        workspace = self._workspace(task)
        feedback = self._feedback(task)

        for attempt in range(2):  # one immediate retry when edits fail to apply
            ctx = await self._context(
                task,
                repo,
                f"{task.title}\n{plan.summary}",
                files=[*plan.files_to_change, *plan.files_to_read],
            )
            ctx.feedback = feedback
            await self.emit(
                task_id,
                "agent_started",
                f"Implementing (iteration {task.iteration + 1})",
                agent="developer",
            )
            result = await agents.implement(llm, ctx)
            await self._record_llm(task_id, "developer", result)
            outcomes = workspace.apply(list(result.value.edits))
            failed = [o for o in outcomes if not o.ok]
            await self.emit(
                task_id,
                "edits",
                result.value.summary,
                agent="developer",
                data={
                    "applied": [o.path for o in outcomes if o.ok],
                    "failed": [{"path": o.path, "error": o.error} for o in failed],
                },
            )
            if not failed:
                break
            feedback = [
                *feedback,
                "Some edits failed to apply:\n"
                + "\n".join(f"- {o.path} ({o.operation}): {o.error}" for o in failed),
            ]
            if attempt == 1 and len(failed) == len(outcomes):
                raise ConflictError("The developer agent produced no applicable edits")

        diff = await workspace.diff()
        await self._update(task_id, diff=diff)
        await self.emit(
            task_id,
            "diff",
            f"{len(await workspace.changed_files())} files changed",
            agent="developer",
        )
        return TaskStatus.TESTING

    async def _test(self, task_id: uuid.UUID) -> TaskStatus:
        task, repo = await self._load(task_id)
        sandbox = self.deps.sandbox
        if sandbox is None:
            result: dict[str, Any] = {"skipped": True, "reason": "sandbox disabled"}
            await self._update(task_id, test_result=result)
            await self.emit(
                task_id,
                "tests",
                "Test execution skipped: sandbox disabled",
                agent="tester",
                data=result,
            )
            return TaskStatus.REVIEWING

        llm = self._require_llm()
        workspace = self._workspace(task)
        async with self.deps.db.sessionmaker() as session:
            memories = {m.key: m.content for m in await recall(session, repo.id)}
        known_command = memories.get(TEST_COMMAND_MEMORY_KEY) or detect_test_command(workspace.root)

        changed = await workspace.changed_files()
        ctx = await self._context(task, repo, f"tests for {task.title}", files=changed)
        await self.emit(task_id, "agent_started", "Writing tests", agent="tester")
        generated = await agents.write_tests(llm, ctx, task.diff or "", known_command)
        await self._record_llm(task_id, "tester", generated)
        outcomes = workspace.apply(list(generated.value.edits))
        await self.emit(
            task_id,
            "edits",
            generated.value.rationale,
            agent="tester",
            data={
                "applied": [o.path for o in outcomes if o.ok],
                "failed": [{"path": o.path, "error": o.error} for o in outcomes if not o.ok],
            },
        )

        # The model may only choose the command inside an isolated container; on the host
        # we run only a command from repository memory or project manifests.
        command = known_command or (generated.value.command if sandbox.name == "docker" else None)
        if not command:
            result = {"skipped": True, "reason": "no test command could be determined"}
        else:
            await self.emit(
                task_id,
                "command",
                f"Running `{command}` in {sandbox.name} sandbox",
                agent="tester",
                data={"command": command, "runner": sandbox.name},
            )
            run = await sandbox.run(command, workspace.root)
            result = run.to_dict()
            if run.passed and memories.get(TEST_COMMAND_MEMORY_KEY) != command:
                async with self.deps.db.sessionmaker() as session:
                    await remember(session, repo.id, TEST_COMMAND_MEMORY_KEY, command, "agent")
                    await session.commit()

        diff = await workspace.diff()
        await self._update(task_id, test_result=result, diff=diff)
        summary = (
            ("skipped: " + result["reason"])
            if result.get("skipped")
            else ("passed" if result["passed"] else f"failed (exit {result['exit_code']})")
        )
        await self.emit(task_id, "tests", f"Tests {summary}", agent="tester", data=result)
        return TaskStatus.REVIEWING

    async def _review(self, task_id: uuid.UUID) -> StepResult:
        llm = self._require_llm()
        task, repo = await self._load(task_id)
        ctx = await self._context(task, repo, task.title)
        await self.emit(task_id, "agent_started", "Reviewing the change", agent="reviewer")
        result = await agents.review(llm, ctx, task.diff or "", task.test_result or {})
        await self._record_llm(task_id, "reviewer", result)
        verdict = result.value
        await self._update(task_id, review=verdict.model_dump())
        await self.emit(
            task_id, "review", verdict.summary, agent="reviewer", data=verdict.model_dump()
        )

        tests = task.test_result or {}
        tests_ok = bool(tests.get("skipped")) or bool(tests.get("passed"))
        if verdict.verdict == "approve" and tests_ok and task.diff:
            return TaskStatus.AWAITING_PR_APPROVAL
        if task.iteration + 1 >= self.settings.max_review_iterations:
            return TaskStatus.NEEDS_ATTENTION, (
                f"No approved, passing change after {self.settings.max_review_iterations} "
                "iterations; the diff is kept in the worktree for a human to finish"
            )
        await self._update(task_id, iteration=task.iteration + 1)
        return TaskStatus.IMPLEMENTING

    async def _create_pr(self, task_id: uuid.UUID) -> StepResult:
        task, repo = await self._load(task_id)
        workspace = self._workspace(task)
        assert task.branch_name is not None
        commit = await workspace.commit(f"{task.title}\n\nGenerated by RepoPilot task {task.id}.")
        await self.emit(
            task_id,
            "commit",
            f"Committed {commit[:12]} on {task.branch_name}",
            data={"commit": commit},
        )
        if not (repo.github_owner and repo.github_repo):
            return TaskStatus.COMPLETED, f"Committed locally on branch {task.branch_name}"

        token = self.settings.github_token
        if token is None:
            raise ConflictError("REPOPILOT_GITHUB_TOKEN is required to push and open a PR")
        await git.run_git(
            "push",
            "origin",
            f"HEAD:refs/heads/{task.branch_name}",
            cwd=workspace.root,
            token=token.get_secret_value(),
        )
        pr = await self.deps.github.create_pull_request(
            repo.github_owner,
            repo.github_repo,
            title=task.title,
            body=self._pr_body(task),
            head=task.branch_name,
            base=repo.default_branch or "main",
        )
        await self._update(task_id, pr_url=pr.url)
        await self.emit(
            task_id,
            "pull_request",
            f"Opened draft PR #{pr.number}",
            data={"url": pr.url, "number": pr.number},
        )
        return TaskStatus.COMPLETED

    # ------------------------------------------------------------------ text builders

    @staticmethod
    def _feedback(task: Task) -> list[str]:
        feedback: list[str] = []
        if task.review and task.review.get("verdict") == "request_changes":
            comments = "\n".join(
                f"- [{c['severity']}] {c['path']}:{c.get('line') or '?'} {c['comment']}"
                for c in task.review.get("comments", [])
            )
            feedback.append(f"Reviewer requested changes: {task.review['summary']}\n{comments}")
        tests = task.test_result or {}
        if tests and not tests.get("skipped") and not tests.get("passed"):
            feedback.append(
                f"Tests failed (exit {tests.get('exit_code')}).\n<test_output>\n"
                f"{str(tests.get('stdout', ''))[-6000:]}\n{str(tests.get('stderr', ''))[-4000:]}"
                "\n</test_output>"
            )
        return feedback

    @staticmethod
    def _pr_body(task: Task) -> str:
        plan = task.plan or {}
        review = task.review or {}
        tests = task.test_result or {}
        steps = "\n".join(f"- {s['title']}" for s in plan.get("steps", []))
        if tests.get("skipped"):
            test_line = f"Skipped ({tests.get('reason')})"
        else:
            status = "passed" if tests.get("passed") else "failed"
            test_line = f"`{tests.get('command')}` {status} in the {tests.get('runner')} sandbox"
        issue = f"\n\nCloses #{task.issue_number}" if task.issue_number else ""
        return (
            f"## Summary\n{plan.get('summary', '')}\n\n## Changes\n{steps}\n\n"
            f"## Tests\n{test_line}\n\n## Automated review\n{review.get('summary', '')}\n\n"
            f"---\nOpened by RepoPilot after human approval. Task `{task.id}`.{issue}"
        )
