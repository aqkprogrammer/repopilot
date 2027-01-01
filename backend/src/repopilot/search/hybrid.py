"""Hybrid code search: PostgreSQL full-text + pgvector cosine, fused with reciprocal rank fusion."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from repopilot.ingestion.chunker import split_identifier
from repopilot.ingestion.indexer import vector_literal
from repopilot.llm.base import EmbeddingProvider

RRF_K = 60
_TOKEN = re.compile(r"[A-Za-z0-9_]+")

_KEYWORD_SQL = text(
    """
    SELECT id, path, symbol, kind, language, start_line, end_line, content,
           ts_rank_cd(search_vector, query) AS score
    FROM code_chunks, to_tsquery('simple', :tsquery) AS query
    WHERE repository_id = :repository_id AND search_vector @@ query
    ORDER BY score DESC, id
    LIMIT :limit
    """
)
_SEMANTIC_SQL = text(
    """
    SELECT id, path, symbol, kind, language, start_line, end_line, content,
           1 - (embedding <=> CAST(:vector AS vector)) AS score
    FROM code_chunks
    WHERE repository_id = :repository_id AND embedding IS NOT NULL
    ORDER BY embedding <=> CAST(:vector AS vector), id
    LIMIT :limit
    """
)


@dataclass
class SearchHit:
    chunk_id: int
    path: str
    symbol: str | None
    kind: str
    language: str | None
    start_line: int
    end_line: int
    content: str
    score: float = 0.0
    matched_by: list[str] = field(default_factory=list)


def _hit(row: Any) -> SearchHit:
    return SearchHit(
        chunk_id=row.id,
        path=row.path,
        symbol=row.symbol,
        kind=row.kind,
        language=row.language,
        start_line=row.start_line,
        end_line=row.end_line,
        content=row.content,
        score=float(row.score),
    )


def to_tsquery(query: str) -> str | None:
    """Turn free text into an OR query over raw tokens and their split identifiers."""
    terms: set[str] = set()
    for token in _TOKEN.findall(query):
        terms.add(token.lower())
        terms.update(split_identifier(token))
    terms = {t for t in terms if len(t) > 1}
    if not terms:
        return None
    return " | ".join(f"'{t}'" for t in sorted(terms))


async def hybrid_search(
    session: AsyncSession,
    *,
    repository_id: uuid.UUID,
    query: str,
    limit: int = 10,
    embeddings: EmbeddingProvider | None = None,
    embedding_model: str | None = None,
) -> list[SearchHit]:
    candidate_limit = max(limit * 4, 20)
    ranked: dict[str, list[SearchHit]] = {}

    tsquery = to_tsquery(query)
    if tsquery:
        rows = await session.execute(
            _KEYWORD_SQL,
            {"tsquery": tsquery, "repository_id": repository_id, "limit": candidate_limit},
        )
        ranked["keyword"] = [_hit(row) for row in rows]

    # Only compare vectors produced by the same model that indexed the repository.
    if embeddings is not None and embedding_model == embeddings.model:
        [vector] = await embeddings.embed([query])
        rows = await session.execute(
            _SEMANTIC_SQL,
            {
                "vector": vector_literal(vector),
                "repository_id": repository_id,
                "limit": candidate_limit,
            },
        )
        ranked["semantic"] = [_hit(row) for row in rows]

    return reciprocal_rank_fusion(ranked, limit)


def reciprocal_rank_fusion(ranked: dict[str, list[SearchHit]], limit: int) -> list[SearchHit]:
    fused: dict[int, SearchHit] = {}
    for source, hits in ranked.items():
        for rank, hit in enumerate(hits, start=1):
            entry = fused.setdefault(
                hit.chunk_id,
                SearchHit(
                    hit.chunk_id,
                    hit.path,
                    hit.symbol,
                    hit.kind,
                    hit.language,
                    hit.start_line,
                    hit.end_line,
                    hit.content,
                ),
            )
            entry.score += 1.0 / (RRF_K + rank)
            entry.matched_by.append(source)
    return sorted(fused.values(), key=lambda h: (-h.score, h.chunk_id))[:limit]
