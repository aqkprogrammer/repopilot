"""Structured outputs exchanged with the LLM. Each agent returns exactly one of these."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    title: str
    description: str
    files: list[str] = Field(description="Repository-relative paths this step touches")


class Plan(BaseModel):
    summary: str = Field(description="One paragraph describing the intended change")
    steps: list[PlanStep]
    files_to_read: list[str] = Field(description="Existing files needed as context")
    files_to_change: list[str] = Field(description="Files that will be created, edited or deleted")
    test_strategy: str
    risks: list[str]


class FileEdit(BaseModel):
    operation: Literal["write", "replace", "delete"] = Field(
        description="write: create or overwrite the whole file with `content`. "
        "replace: swap `search` (must match exactly once) for `replace`. delete: remove the file."
    )
    path: str = Field(description="Repository-relative path using forward slashes")
    content: str | None = None
    search: str | None = None
    replace: str | None = None


class ChangeSet(BaseModel):
    summary: str = Field(description="What changed and why, for the reviewer")
    edits: list[FileEdit]


class TestPlan(BaseModel):
    __test__: ClassVar[bool] = False  # tell pytest this is not a test class

    rationale: str
    edits: list[FileEdit] = Field(description="New or updated test files only")
    command: str | None = Field(
        default=None, description="Shell command that runs the relevant tests, if known"
    )


class ReviewComment(BaseModel):
    path: str
    line: int | None = None
    severity: Literal["blocker", "major", "minor", "nit"]
    comment: str


class Review(BaseModel):
    verdict: Literal["approve", "request_changes"]
    summary: str
    comments: list[ReviewComment]


class IssueAnalysis(BaseModel):
    summary: str
    category: Literal["bug", "feature", "refactor", "docs", "question", "other"]
    likely_files: list[str]
    root_cause_hypotheses: list[str]
    suggested_approach: str
    complexity: Literal["small", "medium", "large"]
    open_questions: list[str]
