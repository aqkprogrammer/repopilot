"""Repositories: ingestion, file access, code search, issues and memory."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, select

from repopilot.agents import agents
from repopilot.agents.context import format_hits, repository_tree
from repopilot.agents.schemas import IssueAnalysis
from repopilot.api.deps import ContainerDep, SessionDep, rate_limited
from repopilot.api.schemas import (
    FileOut,
    MemoryIn,
    MemoryOut,
    RepositoryCreate,
    RepositoryOut,
    SearchHitOut,
    SearchRequest,
    SearchResponse,
)
from repopilot.db.models import IndexStatus, Memory, Repository, SourceFile
from repopilot.errors import (
    ConflictError,
    LLMNotConfiguredError,
    NotFoundError,
    ValidationFailedError,
)
from repopilot.ingestion.git import parse_github_url
from repopilot.memory.store import remember
from repopilot.search.hybrid import hybrid_search
from repopilot.workspace.workspace import TaskWorkspace

router = APIRouter(prefix="/repositories", tags=["repositories"])


async def _get_repo(session: SessionDep, repository_id: uuid.UUID) -> Repository:
    repo = await session.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository not found")
    return repo


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RepositoryOut,
    dependencies=[Depends(rate_limited)],
)
async def create_repository(
    body: RepositoryCreate, session: SessionDep, container: ContainerDep
) -> Repository:
    source = body.source_url.strip()
    github = parse_github_url(source)
    if github is None:
        path = Path(source)
        if not path.is_absolute() or not (path / ".git").exists():
            raise ValidationFailedError(
                "source_url must be a GitHub repository URL or an absolute path to a git repo"
            )
        name = path.name
        source = str(path.resolve())
    else:
        name = f"{github.owner}/{github.repo}"
        source = github.https_url
    if await session.scalar(select(Repository).where(Repository.source_url == source)):
        raise ConflictError("Repository already registered")
    repo = Repository(
        name=name,
        source_url=source,
        github_owner=github.owner if github else None,
        github_repo=github.repo if github else None,
    )
    session.add(repo)
    await session.commit()
    container.spawn(container.indexer.index(repo.id), name=f"index-{repo.id}")
    return repo


@router.get("", response_model=list[RepositoryOut])
async def list_repositories(session: SessionDep) -> list[Repository]:
    result = await session.execute(select(Repository).order_by(Repository.created_at.desc()))
    return list(result.scalars())


@router.get("/{repository_id}", response_model=RepositoryOut)
async def get_repository(repository_id: uuid.UUID, session: SessionDep) -> Repository:
    return await _get_repo(session, repository_id)


@router.post(
    "/{repository_id}/reindex",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RepositoryOut,
    dependencies=[Depends(rate_limited)],
)
async def reindex_repository(
    repository_id: uuid.UUID, session: SessionDep, container: ContainerDep
) -> Repository:
    repo = await _get_repo(session, repository_id)
    if repo.status == IndexStatus.INDEXING:
        raise ConflictError("Repository is already being indexed")
    repo.status = IndexStatus.PENDING
    await session.commit()
    container.spawn(container.indexer.index(repo.id), name=f"index-{repo.id}")
    return repo


@router.delete("/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_repository(repository_id: uuid.UUID, session: SessionDep) -> None:
    repo = await _get_repo(session, repository_id)
    await session.delete(repo)
    await session.commit()


@router.get("/{repository_id}/tree", response_model=list[str])
async def get_tree(repository_id: uuid.UUID, session: SessionDep) -> list[str]:
    await _get_repo(session, repository_id)
    result = await session.execute(
        select(SourceFile.path)
        .where(SourceFile.repository_id == repository_id)
        .order_by(SourceFile.path)
    )
    return list(result.scalars())


@router.get("/{repository_id}/file", response_model=FileOut)
async def get_file(
    repository_id: uuid.UUID, path: str, session: SessionDep, container: ContainerDep
) -> FileOut:
    repo = await _get_repo(session, repository_id)
    indexed = await session.scalar(
        select(SourceFile).where(SourceFile.repository_id == repo.id, SourceFile.path == path)
    )
    if indexed is None:
        raise NotFoundError("File is not in the index")
    checkout = TaskWorkspace(container.indexer.checkout_path(repo.id), repo.head_commit or "")
    content = checkout.read(path)
    if content is None:
        raise NotFoundError("File not found in checkout")
    return FileOut(path=path, language=indexed.language, content=content)


@router.post("/{repository_id}/search", response_model=SearchResponse)
async def search(
    repository_id: uuid.UUID, body: SearchRequest, session: SessionDep, container: ContainerDep
) -> SearchResponse:
    repo = await _get_repo(session, repository_id)
    if repo.status != IndexStatus.READY:
        raise ConflictError(f"Repository index is {repo.status.value}")
    hits = await hybrid_search(
        session,
        repository_id=repo.id,
        query=body.query,
        limit=body.limit,
        embeddings=container.embeddings,
        embedding_model=repo.embedding_model,
    )
    semantic = (
        container.embeddings is not None and repo.embedding_model == container.embeddings.model
    )
    return SearchResponse(
        query=body.query,
        modes=["keyword", "semantic"] if semantic else ["keyword"],
        hits=[SearchHitOut(**hit.__dict__) for hit in hits],
    )


@router.post(
    "/{repository_id}/issues/{number}/analysis",
    response_model=IssueAnalysis,
    dependencies=[Depends(rate_limited)],
)
async def analyze_issue(
    repository_id: uuid.UUID, number: int, session: SessionDep, container: ContainerDep
) -> IssueAnalysis:
    repo = await _get_repo(session, repository_id)
    if not (repo.github_owner and repo.github_repo):
        raise ValidationFailedError("Issue analysis requires a GitHub repository")
    if container.llm is None:
        raise LLMNotConfiguredError("No LLM provider configured")
    issue = await container.github.get_issue(repo.github_owner, repo.github_repo, number)
    hits = await hybrid_search(
        session,
        repository_id=repo.id,
        query=f"{issue.title}\n{issue.body}",
        limit=container.settings.context_chunks,
        embeddings=container.embeddings,
        embedding_model=repo.embedding_model,
    )
    tree = await repository_tree(session, repo.id)
    result = await agents.analyze_issue(container.llm, issue, tree, format_hits(hits))
    return result.value


@router.get("/{repository_id}/memories", response_model=list[MemoryOut])
async def list_memories(repository_id: uuid.UUID, session: SessionDep) -> list[Memory]:
    await _get_repo(session, repository_id)
    result = await session.execute(
        select(Memory).where(Memory.repository_id == repository_id).order_by(Memory.key)
    )
    return list(result.scalars())


@router.put("/{repository_id}/memories/{key}", response_model=MemoryOut)
async def put_memory(
    repository_id: uuid.UUID, key: str, body: MemoryIn, session: SessionDep
) -> Memory:
    await _get_repo(session, repository_id)
    await remember(session, repository_id, key, body.content, "user")
    await session.commit()
    memory = await session.scalar(
        select(Memory).where(Memory.repository_id == repository_id, Memory.key == key)
    )
    assert memory is not None
    return memory


@router.delete("/{repository_id}/memories/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(repository_id: uuid.UUID, key: str, session: SessionDep) -> None:
    result = await session.execute(
        delete(Memory).where(Memory.repository_id == repository_id, Memory.key == key)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise NotFoundError("Memory not found")
    await session.commit()
