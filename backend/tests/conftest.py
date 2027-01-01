"""Shared fixtures. Integration tests use a real PostgreSQL database with pgvector
(``REPOPILOT_TEST_DATABASE_URL``, default ``postgresql+asyncpg://localhost:5432/repopilot_test``).
LLM calls use a scripted test double; no test calls a paid API."""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import re
import subprocess
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from repopilot.config import SandboxMode, Settings
from repopilot.errors import LLMError
from repopilot.llm.base import LLMResult, LLMUsage

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get(
    "REPOPILOT_TEST_DATABASE_URL", "postgresql+asyncpg://localhost:5432/repopilot_test"
)


def _reset_database() -> None:
    async def drop() -> None:
        engine = create_async_engine(TEST_DB_URL)
        async with engine.begin() as connection:
            await connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(drop())
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["database_url"] = TEST_DB_URL
    command.upgrade(config, "head")


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    _reset_database()


@pytest.fixture
async def clean_db() -> AsyncIterator[None]:
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE repositories, source_files, code_chunks, tasks, task_events, "
                "memories RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()
    yield


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=TEST_DB_URL,
        data_dir=tmp_path / "data",
        log_json=False,
        log_level="WARNING",
        sandbox_mode=SandboxMode.LOCAL,
        sandbox_timeout_seconds=120,
        require_plan_approval=True,
        max_review_iterations=2,
        rate_limit_per_minute=1000,
    )


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


CALCULATOR = '''"""Tiny calculator used as a RepoPilot test fixture."""


def add(a: float, b: float) -> float:
    return a + b


def divide(numerator: float, denominator: float) -> float:
    """Divide two numbers."""
    return numerator / denominator


class RunningTotal:
    def __init__(self) -> None:
        self.total = 0.0

    def push(self, value: float) -> float:
        self.total = add(self.total, value)
        return self.total
'''

CALCULATOR_TESTS = """from calculator import add, divide


def test_add() -> None:
    assert add(2, 3) == 5


def test_divide() -> None:
    assert divide(9, 3) == 3
"""

FORMATTER_TS = """export interface CurrencyOptions {
  locale: string;
}

export function formatCurrency(amount: number, options: CurrencyOptions): string {
  return new Intl.NumberFormat(options.locale, { style: "currency", currency: "USD" })
    .format(amount);
}
"""


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample-repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "web").mkdir()
    (repo / "calculator.py").write_text(CALCULATOR)
    (repo / "tests" / "test_calculator.py").write_text(CALCULATOR_TESTS)
    (repo / "web" / "format.ts").write_text(FORMATTER_TS)
    (repo / "pyproject.toml").write_text('[project]\nname = "sample"\nversion = "0.0.1"\n')
    (repo / "README.md").write_text("# Sample\n\nA calculator.\n")
    (repo / "image.bin").write_bytes(b"\x00\x01\x02binary")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "initial")
    return repo


class ScriptedLLM:
    """Test double for ``LLMProvider``: returns queued responses per output schema and
    records every prompt, so tests can assert on what each agent was shown."""

    name = "scripted"
    model = "scripted-model"

    def __init__(self) -> None:
        self.queues: dict[str, list[BaseModel | Callable[[str], BaseModel] | Exception]] = {}
        self.calls: list[tuple[str, str, str]] = []

    def queue(self, schema: type[BaseModel], *responses: Any) -> None:
        self.queues.setdefault(schema.__name__, []).extend(responses)

    async def generate_structured(self, *, system: str, prompt: str, schema: type[Any]) -> Any:
        self.calls.append((schema.__name__, system, prompt))
        queue = self.queues.get(schema.__name__)
        if not queue:
            raise LLMError(f"ScriptedLLM has no response queued for {schema.__name__}")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        value = item(prompt) if callable(item) and not isinstance(item, BaseModel) else item
        return LLMResult(
            value=schema.model_validate(value.model_dump()),
            usage=LLMUsage(self.name, self.model, 100, 50, 1),
        )

    def prompts_for(self, schema: type[BaseModel]) -> list[str]:
        return [prompt for name, _, prompt in self.calls if name == schema.__name__]

    async def aclose(self) -> None:
        return None


class HashingEmbeddings:
    """Deterministic bag-of-words embeddings (feature hashing), so semantic search can be
    exercised end to end against pgvector without a model server."""

    model = "hashing-test-64"
    dims = 64

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for value in texts:
            vector = [0.0] * self.dims
            for token in re.findall(r"[a-z]+", value.lower()):
                bucket = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dims  # noqa: S324
                vector[bucket] += 1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors

    async def aclose(self) -> None:
        return None


@pytest.fixture
def scripted_llm() -> ScriptedLLM:
    return ScriptedLLM()
