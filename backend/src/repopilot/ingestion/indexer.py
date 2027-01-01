"""Repository ingestion: clone, walk tracked files, chunk, embed, and store."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, text

from repopilot.config import Settings
from repopilot.db.models import IndexStatus, Repository, SourceFile, utcnow
from repopilot.db.session import Database
from repopilot.ingestion import git
from repopilot.ingestion.chunker import Chunk, build_search_text, chunk_file
from repopilot.ingestion.languages import detect_language, looks_binary, should_index
from repopilot.llm.base import EmbeddingProvider
from repopilot.logs import get_logger

log = get_logger(__name__)

_INSERT_CHUNK = text(
    """
    INSERT INTO code_chunks
        (repository_id, file_id, path, language, symbol, kind, start_line, end_line,
         content, search_vector, embedding)
    VALUES
        (:repository_id, :file_id, :path, :language, :symbol, :kind, :start_line, :end_line,
         :content, to_tsvector('simple', :search_text), CAST(:embedding AS vector))
    """
)


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"


@dataclass(frozen=True, slots=True)
class LoadedFile:
    language: str | None
    size_bytes: int
    line_count: int
    sha256: str
    chunks: list[Chunk]


def _load_file(checkout: Path, rel_path: str, max_bytes: int) -> LoadedFile | None:
    """Read and chunk one file (blocking; runs in a worker thread)."""
    file_path = checkout / rel_path
    if file_path.is_symlink() or not file_path.is_file():
        return None
    data = file_path.read_bytes()
    if len(data) > max_bytes or looks_binary(data):
        return None
    content = data.decode("utf-8", errors="replace")
    language = detect_language(rel_path)
    return LoadedFile(
        language=language,
        size_bytes=len(data),
        line_count=content.count("\n") + 1,
        sha256=hashlib.sha256(data).hexdigest(),
        chunks=chunk_file(content, language),
    )


@dataclass(frozen=True, slots=True)
class IndexStats:
    files: int
    chunks: int
    languages: dict[str, int]
    embedded: bool


class RepositoryIndexer:
    def __init__(
        self, db: Database, settings: Settings, embeddings: EmbeddingProvider | None
    ) -> None:
        self.db = db
        self.settings = settings
        self.embeddings = embeddings

    def checkout_path(self, repository_id: uuid.UUID) -> Path:
        return self.settings.repos_dir / str(repository_id)

    async def index(self, repository_id: uuid.UUID) -> IndexStats:
        async with self.db.sessionmaker() as session:
            repo = await session.get(Repository, repository_id)
            if repo is None:
                raise LookupError(repository_id)
            repo.status, repo.status_detail = IndexStatus.INDEXING, "Cloning repository"
            source_url = repo.source_url
            await session.commit()

        try:
            stats = await self._index(repository_id, source_url)
        except Exception as exc:
            log.exception("indexing_failed", repository_id=str(repository_id))
            async with self.db.sessionmaker() as session:
                repo = await session.get(Repository, repository_id)
                if repo is not None:
                    repo.status, repo.status_detail = IndexStatus.FAILED, str(exc)[:2000]
                    await session.commit()
            raise
        return stats

    async def _index(self, repository_id: uuid.UUID, source_url: str) -> IndexStats:
        checkout = self.checkout_path(repository_id)
        token = (
            self.settings.github_token.get_secret_value() if self.settings.github_token else None
        )
        if Path(source_url).is_dir():
            # Local repository: clone it so agents never touch the original working copy.
            branch = await git.clone_or_fetch(str(Path(source_url).resolve()), checkout)
        else:
            branch = await git.clone_or_fetch(source_url, checkout, token=token)
        head = await git.head_commit(checkout)
        paths = [p for p in await git.tracked_files(checkout) if should_index(p)]
        paths = paths[: self.settings.max_files_per_repo]

        languages: Counter[str] = Counter()
        file_count = chunk_count = 0
        embedded = self.embeddings is not None

        async with self.db.sessionmaker() as session:
            await session.execute(
                delete(SourceFile).where(SourceFile.repository_id == repository_id)
            )
            await session.flush()
            for rel_path in paths:
                loaded = await asyncio.to_thread(
                    _load_file, checkout, rel_path, self.settings.max_file_bytes
                )
                if loaded is None:
                    continue
                language, chunks = loaded.language, loaded.chunks
                source_file = SourceFile(
                    repository_id=repository_id,
                    path=rel_path,
                    language=language,
                    size_bytes=loaded.size_bytes,
                    line_count=loaded.line_count,
                    sha256=loaded.sha256,
                )
                session.add(source_file)
                await session.flush()
                if not chunks:
                    continue
                vectors: list[list[float] | None] = [None] * len(chunks)
                if self.embeddings is not None:
                    inputs = [f"{rel_path}\n{c.symbol or ''}\n{c.content}"[:8000] for c in chunks]
                    vectors = list(await self.embeddings.embed(inputs))
                await session.execute(
                    _INSERT_CHUNK,
                    [
                        {
                            "repository_id": repository_id,
                            "file_id": source_file.id,
                            "path": rel_path,
                            "language": language,
                            "symbol": c.symbol,
                            "kind": c.kind,
                            "start_line": c.start_line,
                            "end_line": c.end_line,
                            "content": c.content,
                            "search_text": build_search_text(rel_path, c.symbol, c.content),
                            "embedding": vector_literal(v) if v is not None else None,
                        }
                        for c, v in zip(chunks, vectors, strict=True)
                    ],
                )
                file_count += 1
                chunk_count += len(chunks)
                if language:
                    languages[language] += 1

            repo = await session.get(Repository, repository_id)
            assert repo is not None
            repo.default_branch = branch
            repo.head_commit = head
            repo.file_count = file_count
            repo.chunk_count = chunk_count
            repo.languages = dict(languages.most_common())
            repo.embedding_model = self.embeddings.model if self.embeddings else None
            repo.status, repo.status_detail = IndexStatus.READY, None
            repo.indexed_at = utcnow()
            await session.commit()

        log.info(
            "indexing_complete",
            repository_id=str(repository_id),
            files=file_count,
            chunks=chunk_count,
            embedded=embedded,
        )
        return IndexStats(file_count, chunk_count, dict(languages), embedded)
