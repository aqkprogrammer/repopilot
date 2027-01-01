# RepoPilot

**A self-hosted AI software engineer that plans, edits, tests and reviews code changes in an isolated git worktree, and waits for your approval before anything leaves it.**

[![CI](https://github.com/aqkprogrammer/repopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/aqkprogrammer/repopilot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

## Overview

RepoPilot indexes a repository (GitHub or a local git checkout) into PostgreSQL with
hybrid keyword + vector search. You give it a task, written by hand or taken from a
GitHub issue. A small team of agents then works through it:

1. **Planner** reads the relevant code and proposes a plan. *You approve or reject it.*
2. **Developer** turns the plan into concrete file edits inside a dedicated git worktree.
3. **Tester** adds or updates tests; the project's test command runs in a sandbox.
4. **Reviewer** reviews the diff and the test output. A rejected or failing change goes
   back to the developer, up to a configurable number of iterations.
5. **You** review the final diff. On approval RepoPilot commits on a branch and, with a
   GitHub token, pushes it and opens a **draft** pull request.

Every step is persisted as a task event and streamed to the web UI over server-sent events.

## Why RepoPilot

Most coding agents either run in your editor with your credentials, or hand you a patch
with no record of how it was made. RepoPilot is built around a few constraints instead:

- **Humans hold the gates.** Plans and pull requests need explicit approval. The MCP server
  deliberately has no approval tool, so an agent cannot approve its own work.
- **Changes are isolated.** Each task gets its own git worktree and branch; your checkout is
  never touched. Edits outside the worktree (absolute paths, `..`, `.git`) are refused.
- **Tests run sandboxed.** In Docker mode: no network, all capabilities dropped,
  memory/CPU/PID limits, non-root user.
- **The engine decides, not the model.** A change only reaches you when the reviewer
  approves *and* the tests passed (or were explicitly skipped) *and* there is a diff. A model
  saying "looks good" over failing tests is not enough.
- **It is auditable.** The full timeline (every status change, agent call, token count and
  test run) is stored in PostgreSQL.
- **Provider-neutral.** Anthropic, any OpenAI-compatible endpoint, or a free local model
  through Ollama.

## Features

| Area | What it does |
|---|---|
| Indexing | Clones GitHub repos or registers local git repos; indexes tracked text files at a pinned commit. Python is chunked by AST (functions, classes, methods), other languages by declarations, with a line-window fallback. |
| Search | PostgreSQL full-text search over code and split identifiers (`camelCase`, `snake_case`) plus pgvector cosine similarity, fused by reciprocal rank fusion. Works keyword-only when no embedding model is set. |
| Tasks | From a description or a GitHub issue (issue body and comments are fenced as untrusted input). |
| Agent loop | Persisted state machine: plan → approval → implement → test → review → approval → ship. Resumes unfinished tasks after a restart. Cancel at any time. |
| Sandbox | `docker` (isolated, recommended), `local` (scrubbed environment, trusted code only) or `disabled`. |
| GitHub | Reads issues; pushes the branch and opens a draft PR on approval. Without a token, changes are committed locally on the task branch. |
| Memory | Per-repository notes (conventions, gotchas) that are fed to the agents; editable in the UI. |
| Web UI | Dashboard, repository search and memory, live task timeline, plan/test/review cards, diff viewer, approval bar. Dark and light themes, keyboard accessible. |
| MCP server | `list_repositories`, `search_code`, `read_file`, `create_task`, `get_task`, a `repopilot://repositories` resource and a `fix_issue` prompt, over stdio. |
| Operations | Structured JSON logs with request IDs, health and readiness endpoints, optional bearer-token auth, rate limiting on expensive endpoints, graceful shutdown, Alembic migrations, Docker images. |

## Screenshots

These come from a real run on a small demo repository, using a local **llama3.2** model
through Ollama. That small model produced broken edits on all three attempts. RepoPilot's
test and review gates caught them, and the task stopped at *Needs attention* with the diff kept.

| Dashboard (dark) | Task plan and timeline | Diff review |
|---|---|---|
| ![Dashboard](docs/screenshots/dashboard-dark.jpg) | ![Task](docs/screenshots/task-plan.jpg) | ![Diff](docs/screenshots/task-diff.jpg) |

## Architecture

```mermaid
flowchart LR
    UI[Next.js web UI] -->|/api/rp proxy adds API key| API
    MCP[MCP server - stdio] -->|HTTP| API
    subgraph Backend [FastAPI service]
        API[REST + SSE API] --> Runner[Task runner]
        Runner --> Engine[State machine]
        Engine --> Agents[Planner / Developer / Tester / Reviewer]
        Engine --> WS[Git worktree]
        Engine --> SB[Sandbox]
        API --> Indexer[Indexer + chunker]
        Agents --> Search[Hybrid search]
    end
    Agents --> LLM[(LLM provider)]
    Indexer --> Emb[(Embeddings)]
    Search --> PG[(PostgreSQL + pgvector)]
    Engine --> PG
    Engine -->|events| Bus[In-memory or Redis bus] --> API
    Engine -->|push + draft PR| GH[(GitHub)]
```

More detail, including the task state machine, is in [docs/architecture.md](docs/architecture.md).

## Tech stack

- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2 (async) + asyncpg, Alembic, pgvector,
  structlog, pydantic-settings, sse-starlette, httpx, Anthropic Python SDK, MCP Python SDK.
- **Frontend:** Next.js 16 (App Router, Cache Components), React 19, Tailwind CSS 4, TypeScript.
- **Data:** PostgreSQL 17 with pgvector; optional Redis for events across API processes.
- **Tooling:** uv, ruff, mypy (strict), pytest; pnpm, ESLint, vitest, Playwright; Docker, GitHub Actions.

## Requirements

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js 24+ and pnpm 11
- PostgreSQL 16+ with the [pgvector](https://github.com/pgvector/pgvector) extension
- git
- Docker, for the recommended test sandbox or for `docker compose`
- An LLM: an Anthropic API key, any OpenAI-compatible endpoint, or [Ollama](https://ollama.com) (free, local)

## Installation

```bash
git clone https://github.com/aqkprogrammer/repopilot.git
cd repopilot
cp .env.example backend/.env     # then choose an LLM provider (see below)

# Database
createdb repopilot

# Backend
cd backend
uv sync
uv run alembic upgrade head
uv run repopilot-api              # http://localhost:8000, docs at /docs

# Frontend (second terminal)
cd frontend
pnpm install
pnpm dev                          # http://localhost:3000
```

The backend reads `backend/.env` (or real environment variables). The web UI reads
`REPOPILOT_API_URL` and `REPOPILOT_API_KEY` from its own environment.

### Free local setup with Ollama

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
```

```dotenv
REPOPILOT_LLM_PROVIDER=openai_compatible
REPOPILOT_LLM_MODEL=llama3.2
REPOPILOT_EMBEDDING_MODEL=nomic-embed-text
```

Small local models are fine for trying the workflow, but expect them to fail real tasks
(see the screenshots). A stronger model gives far better results.

### Anthropic

```dotenv
REPOPILOT_LLM_PROVIDER=anthropic
REPOPILOT_LLM_MODEL=claude-opus-5-6
```

Credentials: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
Claude Opus 5.6 requires 30-day data retention on your Anthropic organization; under zero
data retention use `claude-opus-5-5`. For Claude 5-family models RepoPilot opts into the
API's server-side refusal fallback.

## Environment variables

All backend settings use the `REPOPILOT_` prefix. [`.env.example`](.env.example) lists every one.

| Variable | Default | Purpose |
|---|---|---|
| `REPOPILOT_DATABASE_URL` | `postgresql+asyncpg://localhost:5432/repopilot` | PostgreSQL connection |
| `REPOPILOT_DATA_DIR` | `./data` | Cloned repositories and task worktrees |
| `REPOPILOT_API_KEY` | unset | Bearer token required on `/api/v1/*` when set |
| `REPOPILOT_LLM_PROVIDER` | `none` | `none`, `anthropic` or `openai_compatible` |
| `REPOPILOT_LLM_MODEL` | `claude-opus-5-6` | Model name for the chosen provider |
| `REPOPILOT_OPENAI_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint |
| `REPOPILOT_EMBEDDING_MODEL` | unset | Enables vector search (e.g. `nomic-embed-text`) |
| `REPOPILOT_SANDBOX_MODE` | `docker` | `docker`, `local` or `disabled` |
| `REPOPILOT_SANDBOX_IMAGE` | `python:3.13-slim` | Image for test runs; must contain the project's test toolchain |
| `REPOPILOT_MAX_REVIEW_ITERATIONS` | `3` | Developer/reviewer rounds before *Needs attention* |
| `REPOPILOT_REQUIRE_PLAN_APPROVAL` | `true` | Pause for a human after planning |
| `REPOPILOT_GITHUB_TOKEN` | unset | Issues, branch push and draft PRs |
| `REPOPILOT_REDIS_URL` | unset | Share task events across several API processes |
| `REPOPILOT_RATE_LIMIT_PER_MINUTE` | `30` | Per-client limit on expensive endpoints |
| `REPOPILOT_API_URL` (web) | `http://localhost:8000` | Where the UI's server-side proxy sends requests |

## Local development

See [docs/development.md](docs/development.md) for the full workflow: test database,
quality checks, migrations, and how to exercise the agent loop without a paid model.

## Docker

```bash
cp .env.example .env              # optional: choose an LLM provider
docker compose up --build
```

This starts PostgreSQL + pgvector, the API (migrations run on start) and the web UI at
http://localhost:3000. The API reaches an Ollama server on your host through
`host.docker.internal`.

In Compose the test sandbox is **disabled**: the API container has no Docker daemon, so
test runs are recorded as skipped and the reviewer sees that. To run tests in isolated
containers, run the API directly on a machine with Docker and `REPOPILOT_SANDBOX_MODE=docker`.

## API

Interactive OpenAPI docs are served at `http://localhost:8000/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/health`, `/health/ready` | Liveness; readiness including the database |
| GET | `/api/v1/capabilities` | Configured LLM, embeddings, sandbox, GitHub |
| POST / GET | `/api/v1/repositories` | Register (GitHub URL or absolute local path) / list |
| GET / DELETE | `/api/v1/repositories/{id}` | Get / remove |
| POST | `/api/v1/repositories/{id}/reindex` | Fetch and re-index |
| GET | `/api/v1/repositories/{id}/tree`, `/file?path=` | Indexed file tree and contents |
| POST | `/api/v1/repositories/{id}/search` | Hybrid code search |
| POST | `/api/v1/repositories/{id}/issues/{n}/analysis` | LLM analysis of a GitHub issue |
| GET / PUT / DELETE | `/api/v1/repositories/{id}/memories[/{key}]` | Repository memory |
| POST / GET | `/api/v1/tasks` | Create a task (title + description, or `issue_number`) / list |
| GET | `/api/v1/tasks/{id}`, `/events` | Task with plan, diff, tests, review; event history |
| GET | `/api/v1/tasks/{id}/stream` | Server-sent events, with `Last-Event-ID` resume |
| POST | `/api/v1/tasks/{id}/approval` | `{"approve": true, "comment": "..."}` at a gate |
| POST | `/api/v1/tasks/{id}/cancel` | Cancel a running task |

Errors share one shape: `{"error": {"code": "...", "message": "...", "details": {...}}}`; every response carries an `x-request-id` header that also appears in the logs.

## Usage

```bash
API=http://localhost:8000/api/v1
# add -H "Authorization: Bearer $REPOPILOT_API_KEY" when an API key is set

curl -s -X POST $API/repositories -H 'content-type: application/json' \
  -d '{"source_url": "https://github.com/owner/repo"}'

curl -s -X POST $API/repositories/$REPO_ID/search -H 'content-type: application/json' \
  -d '{"query": "where are invoices totalled", "limit": 5}'

curl -s -X POST $API/tasks -H 'content-type: application/json' \
  -d '{"repository_id": "'$REPO_ID'", "title": "Reject division by zero", "description": "divide(1, 0) should raise ValueError"}'

curl -N $API/tasks/$TASK_ID/stream          # watch it work
curl -s -X POST $API/tasks/$TASK_ID/approval -H 'content-type: application/json' -d '{"approve": true}'
```

### MCP clients

```json
{
  "mcpServers": {
    "repopilot": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/repopilot/backend", "repopilot-mcp"],
      "env": { "REPOPILOT_API_URL": "http://localhost:8000" }
    }
  }
}
```

## Project structure

```
repopilot/
├── backend/
│   ├── src/repopilot/
│   │   ├── agents/         planner, developer, tester, reviewer, issue analyst; prompts; schemas
│   │   ├── api/            REST + SSE routes, auth, rate limiting
│   │   ├── db/             SQLAlchemy models and session
│   │   ├── events/         in-memory and Redis event bus
│   │   ├── github/         issues and draft pull requests
│   │   ├── ingestion/      git, language detection, chunking, indexing
│   │   ├── llm/            Anthropic and OpenAI-compatible providers
│   │   ├── memory/         repository memory
│   │   ├── orchestrator/   task state machine and runner
│   │   ├── sandbox/        docker and local test runners
│   │   ├── search/         hybrid search (FTS + pgvector + RRF)
│   │   ├── workspace/      per-task git worktrees
│   │   ├── main.py         app factory, middleware, error handlers
│   │   └── mcp_server.py   MCP server
│   ├── migrations/         Alembic
│   └── tests/
├── frontend/               Next.js web UI (src/app, src/components, e2e/)
├── docs/                   architecture, development, screenshots
└── docker-compose.yml
```

## Testing

```bash
# Backend: needs PostgreSQL with pgvector
createdb repopilot_test
cd backend
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy src
uv run pytest

# Frontend
cd frontend
pnpm typecheck && pnpm lint && pnpm test
pnpm build && pnpm test:e2e
```

The backend suite runs the whole task lifecycle (indexing, search, plan, approval, edits,
sandboxed tests, review loop, rejection, cancellation, commit) against a real PostgreSQL
database, using a scripted LLM test double and a deterministic hashing embedder. Nothing
calls a paid API. The Docker network-isolation test is skipped when no Docker daemon is
available. The browser tests mock the API at the network layer and run against the
production build.

## Deployment

- Build the two images (`backend/Dockerfile`, `frontend/Dockerfile`) and run them next to
  PostgreSQL with pgvector. The API applies migrations on start.
- Set `REPOPILOT_API_KEY` on both the API and the web UI, and expose only the web UI publicly.
- Mount a persistent volume at `/data` for clones and worktrees.
- Run more than one API process only with `REPOPILOT_REDIS_URL` set, so task events reach
  every subscriber. Each task runs in the process that scheduled it.
- For sandboxed tests in production, run the API on a host (or VM) with a Docker daemon and
  build a sandbox image that contains your projects' test dependencies.

## Security

- The REST API is open unless `REPOPILOT_API_KEY` is set; keys are compared in constant time.
  The web UI adds the key server-side, so it never reaches the browser.
- Repository content, issue text and model output are treated as untrusted: prompts fence
  them, edits are confined to the worktree, and the model's chosen test command runs only in
  Docker. Outside Docker, RepoPilot only runs the command from repository memory or one it
  detects from the project manifest.
- `local` sandbox mode runs tests as your user with a scrubbed environment. It is **not**
  isolation; use it only for code you trust.
- GitHub tokens are passed to git through a per-command header and redacted from logs and
  errors. Pull requests are opened as drafts.

See [SECURITY.md](SECURITY.md) to report a vulnerability.

## Performance

No benchmarks have been run yet, so none are claimed. Speed and cost depend mostly on
the model. The screenshots' llama3.2 run used about 15K tokens over three iterations.

## Roadmap

- Sandbox images built per repository, so tests can use the project's own dependencies
- Tree-sitter chunking for more languages
- Inline review comments on the diff, fed back to the developer agent
- Task queue across multiple API workers
- Evaluation suite of real issues to track success rate per model

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md) first.

## License

[MIT](LICENSE)

## Author

**Abdul Qadir Khan**, AI Engineer · Full-Stack Engineer · Founding Engineer
- GitHub: [@aqkprogrammer](https://github.com/aqkprogrammer)
- LinkedIn: _add your LinkedIn URL_
- Portfolio: [techhub.cafe/me](https://techhub.cafe/me)
