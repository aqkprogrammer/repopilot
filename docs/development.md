# Development

## Prerequisites

- Python 3.12+ with [uv](https://docs.astral.sh/uv/)
- Node.js 24+ with pnpm 11
- PostgreSQL 16+ with pgvector (`brew install postgresql@17 pgvector`, or the
  `pgvector/pgvector:pg17` Docker image)
- git; Docker for the sandbox and images; optionally Ollama for a free local model

## Databases

```bash
createdb repopilot        # development
createdb repopilot_test   # tests (the suite recreates its schema on every run)
```

Override the URLs with `REPOPILOT_DATABASE_URL` and `REPOPILOT_TEST_DATABASE_URL`, e.g.
`postgresql+asyncpg://user:pass@localhost:5432/repopilot_test`. The migration creates the
`vector` extension, so the database user needs permission to create it (or create it once
as a superuser).

## Backend

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run repopilot-api            # auto-reloads when REPOPILOT_ENVIRONMENT=development
```

Quality checks (the same ones CI runs):

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src                 # strict
uv run pytest
```

### Migrations

```bash
uv run alembic revision -m "describe the change"   # write upgrade/downgrade by hand
uv run alembic upgrade head
uv run alembic downgrade -1
```

### Trying the agent loop without a paid model

Use Ollama with the OpenAI-compatible provider:

```bash
ollama pull llama3.2 && ollama pull nomic-embed-text
REPOPILOT_LLM_PROVIDER=openai_compatible \
REPOPILOT_LLM_MODEL=llama3.2 \
REPOPILOT_EMBEDDING_MODEL=nomic-embed-text \
REPOPILOT_SANDBOX_MODE=local \
uv run repopilot-api
```

Register a small local git repository by absolute path from the UI. Small local models
often produce invalid edits; the run still exercises every step, gate and event.

`local` sandbox mode runs tests with the API's `PATH`, so `python -m pytest` uses whatever
Python is first on it. For real isolation use `docker` mode with an image that contains
the project's test dependencies:

```dockerfile
FROM python:3.13-slim
RUN pip install --no-cache-dir pytest
```

```bash
docker build -t repopilot-sandbox-python -f sandbox.Dockerfile .
REPOPILOT_SANDBOX_MODE=docker REPOPILOT_SANDBOX_IMAGE=repopilot-sandbox-python uv run repopilot-api
```

### Tests

- `tests/conftest.py` recreates the schema in the test database, runs the migrations and
  truncates tables between tests.
- `ScriptedLLM` returns queued structured responses, so agent behaviour is deterministic;
  `HashingEmbeddings` gives stable vectors without a model.
- `sample_repo` builds a small git repository (Python, TypeScript, a binary file) in a
  temporary directory.
- The Docker isolation test runs only when a Docker daemon is reachable.

## Frontend

```bash
cd frontend
pnpm install
pnpm dev                        # http://localhost:3000
```

The browser calls `/api/rp/*`. The route handler in `src/app/api/rp/[...path]/route.ts`
forwards to `REPOPILOT_API_URL` and adds `REPOPILOT_API_KEY`, so the key never reaches
the browser. SSE streams are piped through unchanged.

```bash
pnpm typecheck                  # next typegen + tsc
pnpm lint
pnpm test                       # vitest unit tests
pnpm build
pnpm test:e2e                   # Playwright against the production build, API mocked
```

The first Playwright run may need `pnpm exec playwright install chromium`.

## MCP server

```bash
cd backend
REPOPILOT_API_URL=http://localhost:8000 uv run repopilot-mcp   # stdio
```

## Docker

```bash
docker compose up --build       # from the repository root
docker compose down             # add -v to delete the database and data volumes
```

## Conventions

- Keep modules small and typed; mypy runs in strict mode.
- Raise `AppError` subclasses (`errors.py`) for expected failures. They map to status
  codes and the shared error envelope.
- Log with `structlog.get_logger()` and key/value fields. Never log secrets.
- Every behaviour change needs a test; do not commit skipped or disabled tests.
