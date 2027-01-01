"""The four task agents plus the issue analyst. Each is a single structured LLM call over
explicitly assembled context; the orchestrator owns control flow, retries and approvals."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from repopilot.agents import prompts
from repopilot.agents.schemas import ChangeSet, IssueAnalysis, Plan, Review, TestPlan
from repopilot.github.client import Issue
from repopilot.llm.base import LLMProvider, LLMResult


@dataclass
class TaskContext:
    title: str
    description: str
    tree: str
    retrieved: str
    memories: str
    files: str = ""
    plan: Plan | None = None
    feedback: list[str] = field(default_factory=list)


def _task_block(ctx: TaskContext) -> str:
    return f"<task>\n# {ctx.title}\n\n{ctx.description}\n</task>"


def _plan_block(plan: Plan) -> str:
    return f"<plan>\n{plan.model_dump_json(indent=2)}\n</plan>"


async def plan_task(llm: LLMProvider, ctx: TaskContext) -> LLMResult[Plan]:
    prompt = f"""{_task_block(ctx)}

<memory>
{ctx.memories}
</memory>

<repository>
## Layout
{ctx.tree}

## Most relevant code (hybrid search)
{ctx.retrieved}
</repository>

Produce the implementation plan."""
    return await llm.generate_structured(system=prompts.PLANNER, prompt=prompt, schema=Plan)


async def implement(llm: LLMProvider, ctx: TaskContext) -> LLMResult[ChangeSet]:
    assert ctx.plan is not None
    feedback = "\n\n".join(ctx.feedback) if ctx.feedback else "(first attempt)"
    prompt = f"""{_task_block(ctx)}

{_plan_block(ctx.plan)}

<memory>
{ctx.memories}
</memory>

<repository>
## Current content of files to read and change
{ctx.files}

## Other relevant code
{ctx.retrieved}
</repository>

<feedback>
{feedback}
</feedback>

Return the edits that implement the plan."""
    return await llm.generate_structured(system=prompts.DEVELOPER, prompt=prompt, schema=ChangeSet)


async def write_tests(
    llm: LLMProvider, ctx: TaskContext, diff: str, detected_command: str | None
) -> LLMResult[TestPlan]:
    assert ctx.plan is not None
    prompt = f"""{_task_block(ctx)}

{_plan_block(ctx.plan)}

<diff>
{diff}
</diff>

<repository>
## Layout
{ctx.tree}

## Existing tests and related code
{ctx.files}
</repository>

Detected test command: {detected_command or "unknown"}

Write the tests."""
    return await llm.generate_structured(system=prompts.TESTER, prompt=prompt, schema=TestPlan)


async def review(
    llm: LLMProvider, ctx: TaskContext, diff: str, test_result: dict[str, object]
) -> LLMResult[Review]:
    assert ctx.plan is not None
    prompt = f"""{_task_block(ctx)}

{_plan_block(ctx.plan)}

<diff>
{diff}
</diff>

<test_output>
{json.dumps(test_result, indent=2, default=str)[:30_000]}
</test_output>

Review the change."""
    return await llm.generate_structured(system=prompts.REVIEWER, prompt=prompt, schema=Review)


async def analyze_issue(
    llm: LLMProvider, issue: Issue, tree: str, retrieved: str
) -> LLMResult[IssueAnalysis]:
    comments = "\n\n---\n\n".join(issue.comments) or "(no comments)"
    labels = ", ".join(issue.labels)
    prompt = f"""<issue number="{issue.number}" state="{issue.state}" labels="{labels}">
# {issue.title}

{issue.body}

## Comments
{comments}
</issue>

<repository>
## Layout
{tree}

## Most relevant code
{retrieved}
</repository>

Analyse the issue."""
    return await llm.generate_structured(
        system=prompts.ISSUE_ANALYST, prompt=prompt, schema=IssueAnalysis
    )
