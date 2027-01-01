"""Initial schema: repositories, files, chunks (FTS + pgvector), tasks, events, memories.

Revision ID: 0001
Revises:
Create Date: 2026-12-31
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

INDEX_STATUS = ("pending", "indexing", "ready", "failed")
TASK_STATUS = (
    "queued", "planning", "awaiting_plan_approval", "implementing", "testing", "reviewing",
    "awaiting_pr_approval", "creating_pr", "completed", "needs_attention", "rejected",
    "failed", "cancelled",
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    index_status = pg.ENUM(*INDEX_STATUS, name="index_status")
    task_status = pg.ENUM(*TASK_STATUS, name="task_status")

    op.create_table(
        "repositories",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("source_url", sa.Text, nullable=False, unique=True),
        sa.Column("github_owner", sa.String(255)),
        sa.Column("github_repo", sa.String(255)),
        sa.Column("default_branch", sa.String(255)),
        sa.Column("head_commit", sa.String(64)),
        sa.Column("status", index_status, nullable=False),
        sa.Column("status_detail", sa.Text),
        sa.Column("file_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("embedding_model", sa.String(255)),
        sa.Column("languages", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("indexed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "source_files",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("repository_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.Text, nullable=False),
        sa.Column("language", sa.String(64)),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("line_count", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.UniqueConstraint("repository_id", "path"),
    )
    op.create_index("ix_source_files_repository_id", "source_files", ["repository_id"])
    op.create_table(
        "code_chunks",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("repository_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", sa.BigInteger,
                  sa.ForeignKey("source_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.Text, nullable=False),
        sa.Column("language", sa.String(64)),
        sa.Column("symbol", sa.Text),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("start_line", sa.Integer, nullable=False),
        sa.Column("end_line", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("search_vector", pg.TSVECTOR, nullable=False),
        sa.Column("embedding", Vector()),
    )
    op.create_index("ix_code_chunks_repository_id", "code_chunks", ["repository_id"])
    op.create_index("ix_code_chunks_search", "code_chunks", ["search_vector"],
                    postgresql_using="gin")
    op.create_table(
        "tasks",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("repository_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("issue_number", sa.Integer),
        sa.Column("status", task_status, nullable=False),
        sa.Column("status_detail", sa.Text),
        sa.Column("branch_name", sa.String(255)),
        sa.Column("base_commit", sa.String(64)),
        sa.Column("iteration", sa.Integer, nullable=False, server_default="0"),
        sa.Column("plan", pg.JSONB),
        sa.Column("review", pg.JSONB),
        sa.Column("test_result", pg.JSONB),
        sa.Column("diff", sa.Text),
        sa.Column("pr_url", sa.Text),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tasks_repository_id", "tasks", ["repository_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])
    op.create_table(
        "task_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("task_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("agent", sa.String(32)),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("data", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_task_events_task_id", "task_events", ["task_id"])
    op.create_table(
        "memories",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("repository_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(255), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "key"),
    )
    op.create_index("ix_memories_repository_id", "memories", ["repository_id"])


def downgrade() -> None:
    for table in ("memories", "task_events", "tasks", "code_chunks", "source_files",
                  "repositories"):
        op.drop_table(table)
    op.execute("DROP TYPE IF EXISTS task_status")
    op.execute("DROP TYPE IF EXISTS index_status")
