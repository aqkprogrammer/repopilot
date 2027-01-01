"""Assemble the repository context an agent sees, within a fixed character budget."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from repopilot.db.models import SourceFile
from repopilot.errors import ValidationFailedError
from repopilot.search.hybrid import SearchHit
from repopilot.workspace.workspace import TaskWorkspace

MAX_TREE_ENTRIES = 600
FILE_BUDGET_CHARS = 240_000


async def repository_tree(session: AsyncSession, repository_id: uuid.UUID) -> str:
    result = await session.execute(
        select(SourceFile.path)
        .where(SourceFile.repository_id == repository_id)
        .order_by(SourceFile.path)
        .limit(MAX_TREE_ENTRIES + 1)
    )
    paths = list(result.scalars())
    lines = paths[:MAX_TREE_ENTRIES]
    if len(paths) > MAX_TREE_ENTRIES:
        lines.append(f"... (more files omitted; showing first {MAX_TREE_ENTRIES})")
    return "\n".join(lines)


def format_hits(hits: Iterable[SearchHit]) -> str:
    blocks = [
        f'<file path="{h.path}" lines="{h.start_line}-{h.end_line}"'
        f' symbol="{h.symbol or ""}">\n{h.content}\n</file>'
        for h in hits
    ]
    return "\n\n".join(blocks) or "(no matching code found)"


def format_files(
    workspace: TaskWorkspace, paths: Iterable[str], budget: int = FILE_BUDGET_CHARS
) -> str:
    """Exact current file content (no line numbers) so `replace` edits can quote it verbatim."""
    blocks: list[str] = []
    used = 0
    for path in dict.fromkeys(paths):
        try:
            content = workspace.read(path)
        except ValidationFailedError:
            blocks.append(f'<file path="{path}" status="invalid-path"/>')
            continue
        if content is None:
            blocks.append(f'<file path="{path}" status="does-not-exist-yet"/>')
        elif used + len(content) <= budget:
            used += len(content)
            blocks.append(f'<file path="{path}">\n{content}\n</file>')
        else:
            blocks.append(f'<file path="{path}" status="omitted-context-budget-exceeded"/>')
    return "\n\n".join(blocks) or "(none)"
