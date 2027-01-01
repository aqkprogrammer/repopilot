"""Integration: clone a real git repository, index it into PostgreSQL, search it."""

from pathlib import Path

import pytest

from repopilot.db.models import IndexStatus, Repository
from repopilot.db.session import Database
from repopilot.ingestion.indexer import RepositoryIndexer
from repopilot.search.hybrid import SearchHit, hybrid_search, reciprocal_rank_fusion, to_tsquery
from tests.conftest import HashingEmbeddings

pytestmark = pytest.mark.usefixtures("clean_db")


async def _index(settings, sample_repo: Path, embeddings=None):  # type: ignore[no-untyped-def]
    db = Database(settings.database_url)
    async with db.sessionmaker() as session:
        repo = Repository(name="sample", source_url=str(sample_repo))
        session.add(repo)
        await session.commit()
    stats = await RepositoryIndexer(db, settings, embeddings).index(repo.id)
    return db, repo.id, stats


async def test_index_local_repository(settings, sample_repo: Path) -> None:  # type: ignore[no-untyped-def]
    db, repo_id, stats = await _index(settings, sample_repo)
    try:
        # calculator.py, tests/test_calculator.py, web/format.ts, pyproject.toml, README.md;
        # image.bin is skipped as binary / unknown type.
        assert stats.files == 5
        assert stats.languages["python"] == 2
        assert not stats.embedded
        async with db.sessionmaker() as session:
            repo = await session.get(Repository, repo_id)
            assert repo is not None
            assert repo.status == IndexStatus.READY
            assert repo.default_branch == "main" and repo.head_commit
            assert repo.chunk_count == stats.chunks > stats.files
        assert (settings.repos_dir / str(repo_id) / ".git").is_dir()
    finally:
        await db.dispose()


async def test_keyword_search_matches_split_identifiers(settings, sample_repo: Path) -> None:  # type: ignore[no-untyped-def]
    db, repo_id, _ = await _index(settings, sample_repo)
    try:
        async with db.sessionmaker() as session:
            hits = await hybrid_search(session, repository_id=repo_id, query="running total push")
            assert hits[0].symbol == "RunningTotal"
            assert hits[0].matched_by == ["keyword"]
            # "currency format" only matches the camelCase identifier formatCurrency
            hits = await hybrid_search(session, repository_id=repo_id, query="currency format")
            assert hits[0].path == "web/format.ts"
            assert await hybrid_search(session, repository_id=repo_id, query="!!!") == []
    finally:
        await db.dispose()


async def test_semantic_search_uses_pgvector(settings, sample_repo: Path) -> None:  # type: ignore[no-untyped-def]
    embeddings = HashingEmbeddings()
    db, repo_id, stats = await _index(settings, sample_repo, embeddings)
    try:
        assert stats.embedded
        async with db.sessionmaker() as session:
            hits = await hybrid_search(
                session,
                repository_id=repo_id,
                query="divide numerator denominator",
                embeddings=embeddings,
                embedding_model=embeddings.model,
            )
            assert hits[0].symbol == "divide"
            assert sorted(hits[0].matched_by) == ["keyword", "semantic"]
            # A different embedding model must not be compared against stored vectors.
            hits = await hybrid_search(
                session,
                repository_id=repo_id,
                query="divide",
                embeddings=embeddings,
                embedding_model="other-model",
            )
            assert all(h.matched_by == ["keyword"] for h in hits)
    finally:
        await db.dispose()


async def test_reindex_replaces_previous_index(settings, sample_repo: Path) -> None:  # type: ignore[no-untyped-def]
    db, repo_id, first = await _index(settings, sample_repo)
    try:
        (sample_repo / "extra.py").write_text("def extra_helper():\n    return 1\n")
        from tests.conftest import git

        git(sample_repo, "add", ".")
        git(sample_repo, "commit", "-q", "-m", "extra")
        second = await RepositoryIndexer(db, settings, None).index(repo_id)
        assert second.files == first.files + 1
    finally:
        await db.dispose()


async def test_failed_clone_marks_repository_failed(settings, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    db = Database(settings.database_url)
    try:
        async with db.sessionmaker() as session:
            repo = Repository(name="missing", source_url=str(tmp_path / "nope"))
            session.add(repo)
            await session.commit()
        with pytest.raises(Exception, match="git clone failed"):
            await RepositoryIndexer(db, settings, None).index(repo.id)
        async with db.sessionmaker() as session:
            failed = await session.get(Repository, repo.id)
            assert failed is not None and failed.status == IndexStatus.FAILED
    finally:
        await db.dispose()


def test_rrf_rewards_agreement() -> None:
    def hit(i: int) -> SearchHit:
        return SearchHit(i, f"f{i}", None, "function", "python", 1, 2, "x")

    fused = reciprocal_rank_fusion(
        {"keyword": [hit(1), hit(2)], "semantic": [hit(2), hit(3)]}, limit=3
    )
    assert [h.chunk_id for h in fused] == [2, 1, 3]
    assert fused[0].matched_by == ["keyword", "semantic"]


def test_tsquery_sanitizes_input() -> None:
    assert to_tsquery("getUser; DROP TABLE") == "'drop' | 'get' | 'getuser' | 'table' | 'user'"
    assert to_tsquery("' OR 1=1 --") == "'or'"
    assert to_tsquery("!!!") is None
