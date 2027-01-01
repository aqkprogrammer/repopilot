"""HTTP request and response models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from repopilot.db.models import IndexStatus, TaskStatus


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RepositoryCreate(BaseModel):
    source_url: str = Field(
        description="GitHub URL (https://github.com/owner/repo) or an absolute local path",
        min_length=1,
        max_length=2000,
    )


class RepositoryOut(ORM):
    id: uuid.UUID
    name: str
    source_url: str
    github_owner: str | None
    github_repo: str | None
    default_branch: str | None
    head_commit: str | None
    status: IndexStatus
    status_detail: str | None
    file_count: int
    chunk_count: int
    embedding_model: str | None
    languages: dict[str, int]
    created_at: datetime
    indexed_at: datetime | None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=10, ge=1, le=50)


class SearchHitOut(BaseModel):
    chunk_id: int
    path: str
    symbol: str | None
    kind: str
    language: str | None
    start_line: int
    end_line: int
    content: str
    score: float
    matched_by: list[str]


class SearchResponse(BaseModel):
    query: str
    modes: list[str]
    hits: list[SearchHitOut]


class FileOut(BaseModel):
    path: str
    language: str | None
    content: str


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MemoryOut(ORM):
    key: str
    content: str
    source: str
    updated_at: datetime


class TaskCreate(BaseModel):
    repository_id: uuid.UUID
    title: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=50_000)
    issue_number: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _title_or_issue(self) -> TaskCreate:
        if self.issue_number is None and not (self.title and self.description):
            raise ValueError("Provide title and description, or an issue_number")
        return self


class TaskSummary(ORM):
    id: uuid.UUID
    repository_id: uuid.UUID
    title: str
    status: TaskStatus
    status_detail: str | None
    issue_number: int | None
    iteration: int
    pr_url: str | None
    input_tokens: int
    output_tokens: int
    created_at: datetime
    updated_at: datetime


class TaskOut(TaskSummary):
    description: str
    branch_name: str | None
    base_commit: str | None
    plan: dict[str, Any] | None
    review: dict[str, Any] | None
    test_result: dict[str, Any] | None
    diff: str | None
    running: bool = False


class TaskEventOut(ORM):
    id: int
    type: str
    agent: str | None
    message: str
    data: dict[str, Any]
    created_at: datetime


class ApprovalRequest(BaseModel):
    approve: bool
    comment: str | None = Field(default=None, max_length=4000)


class CapabilitiesOut(BaseModel):
    llm_provider: str
    llm_model: str | None
    embedding_model: str | None
    sandbox: str
    github_token: bool
    plan_approval_required: bool
    max_review_iterations: int
