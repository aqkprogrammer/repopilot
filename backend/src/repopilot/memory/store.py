"""Repository memory: durable facts (test command, conventions, lessons) reused across tasks."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repopilot.db.models import Memory, utcnow

MAX_PROMPT_MEMORIES = 30


async def remember(
    session: AsyncSession, repository_id: uuid.UUID, key: str, content: str, source: str
) -> None:
    now = utcnow()
    statement = insert(Memory).values(
        repository_id=repository_id,
        key=key[:255],
        content=content,
        source=source,
        created_at=now,
        updated_at=now,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[Memory.repository_id, Memory.key],
        set_={"content": content, "source": source, "updated_at": now},
    )
    await session.execute(statement)


async def recall(session: AsyncSession, repository_id: uuid.UUID) -> list[Memory]:
    result = await session.execute(
        select(Memory)
        .where(Memory.repository_id == repository_id)
        .order_by(Memory.updated_at.desc())
        .limit(MAX_PROMPT_MEMORIES)
    )
    return list(result.scalars())


def format_memories(memories: list[Memory]) -> str:
    if not memories:
        return "(none recorded yet)"
    return "\n".join(f"- {m.key}: {m.content}" for m in memories)
