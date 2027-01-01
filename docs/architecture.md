# Architecture

RepoPilot is one FastAPI service, a Next.js UI and PostgreSQL. This document explains how
a repository becomes searchable and how a task moves from a description to a reviewed
branch.

## Components

| Component | Module | Responsibility |
|---|---|---|
| API | `api/`, `main.py` | REST and SSE endpoints, auth, rate limiting, error envelope, request IDs |
| Container | `container.py` | Builds and owns shared services: database, LLM, embeddings, sandbox, GitHub client, event bus, task runner |
| Ingestion | `ingestion/` | Clone or fetch, pin a commit, list tracked files, detect languages, chunk, embed, store |
| Search | `search/hybrid.py` | Full-text and vector retrieval fused with reciprocal rank fusion |
| Agents | `agents/` | Prompt construction, context assembly and structured calls for each role |
| Orchestrator | `orchestrator/` | Persisted task state machine (`engine.py`) and background scheduling (`runner.py`) |
| Workspace | `workspace/` | Per-task git worktree, confined file edits, diff and commit |
| Sandbox | `sandbox/` | Runs test commands in Docker or a scrubbed local shell |
| Events | `events/` | Publishes task events to SSE subscribers (in memory, or Redis across processes) |
| MCP server | `mcp_server.py` | Exposes read, search and task creation to MCP clients through the REST API |

## Indexing

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant I as Indexer
    participant G as git
    participant E as Embeddings
    participant P as PostgreSQL
    C->>A: POST /repositories (source_url)
    A->>P: insert repository (pending)
    A-->>C: 201 Created
    A->>I: background job
    I->>G: clone / fetch, resolve default branch and HEAD
    I->>G: git ls-files (tracked files only)
    I->>I: skip binary, oversized and vendored files, then chunk
    I->>E: embed chunks in batches (if configured)
    I->>P: replace files and chunks (tsvector + vector)
    I->>P: status ready, or failed with a reason
```

- **Chunking.** Python is parsed with `ast`: top-level functions and classes become chunks
  (decorators included), and large classes are split into methods. Other languages use
  declaration patterns, falling back to 80-line windows with 10 lines of overlap.
- **Search text.** Each chunk stores its path, symbol, split identifiers
  (`parseHttpHeader` → `parse http header`) and content in a `tsvector` with the `simple`
  configuration, so code tokens are not stemmed away.
- **Vectors.** The `embedding` column has no fixed dimension, so any embedding model works.
  The repository records which model produced its vectors. Vector search runs only when it
  matches the configured model, and re-indexing after a model change rebuilds them.

## Hybrid search

1. The query becomes an OR `tsquery` over its words and their identifier parts, ranked with
   `ts_rank_cd`.
2. If vectors are available, the query embedding is compared by cosine distance (`<=>`).
3. Both ranked lists are merged with reciprocal rank fusion (`k = 60`). Each hit records
   which modes matched it (`matched_by`).

## Task state machine

The engine persists the status after every step, so a restart resumes work
(`TaskRunner.resume_unfinished`) and a human approval is just a status change, not an
in-memory interrupt.

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> planning: worktree created
    planning --> awaiting_plan_approval: plan ready
    planning --> implementing: plan approval disabled
    awaiting_plan_approval --> implementing: approve
    awaiting_plan_approval --> rejected: reject
    implementing --> testing
    testing --> reviewing
    reviewing --> awaiting_pr_approval: approved AND tests passed/skipped AND diff
    reviewing --> implementing: changes requested (iterations left)
    reviewing --> needs_attention: iterations exhausted
    awaiting_pr_approval --> creating_pr: approve
    awaiting_pr_approval --> rejected: reject
    creating_pr --> completed: committed (and draft PR opened with a token)
    completed --> [*]
    needs_attention --> [*]
    rejected --> [*]
    failed --> [*]
    cancelled --> [*]
```

Any step that raises moves the task to `failed` with the error recorded as an event. Any
non-terminal task can be cancelled; the engine checks for cancellation after each step.

### Steps

| Status | What happens |
|---|---|
| `queued` | Creates the worktree on `repopilot/<slug>-<id>` from the indexed commit. |
| `planning` | Retrieves relevant chunks, repository memory and the file tree; the planner returns a structured `Plan`. |
| `implementing` | The developer returns a `ChangeSet` of write / replace-exactly-once / delete edits. Edits are applied inside the worktree; a failed edit is reported back once for a retry. |
| `testing` | The tester may add tests. The command comes from repository memory or the project manifest. In Docker mode the tester's suggested command may be used when neither exists. |
| `reviewing` | The reviewer sees the diff and test output. The **engine**, not the model, decides whether the change reaches a human. |
| `creating_pr` | Commits as RepoPilot. With a GitHub token, pushes the branch and opens a draft PR; otherwise the commit stays on the local task branch. |

### LLM calls

Every role uses one structured call (`LLMProvider.generate_structured`) that returns a validated
Pydantic model. The Anthropic provider uses `messages.parse` with an output schema and
checks `stop_reason`. The OpenAI-compatible provider uses `response_format` JSON Schema
and checks `finish_reason`. Token usage and latency are recorded as task events and
totalled on the task.

### Untrusted input

Repository files, issue bodies and comments, and test output are wrapped in clearly
delimited blocks, and the system prompts tell agents to treat them as data. Independent of
prompting, the workspace refuses paths outside the worktree, and on the host only known
test commands run.

## Events and streaming

`TaskEngine.emit` writes a `TaskEvent` row and then publishes it on `task:{id}`. The SSE
endpoint subscribes **before** replaying stored events, then drops duplicates by ID, so no
event is lost between replay and live delivery. It honours `Last-Event-ID` and closes after
a terminal status. With `REPOPILOT_REDIS_URL` set, events travel over Redis pub/sub so any
API process can serve the stream.

## Data model

```mermaid
erDiagram
    repositories ||--o{ source_files : contains
    repositories ||--o{ code_chunks : contains
    repositories ||--o{ tasks : has
    repositories ||--o{ memories : has
    tasks ||--o{ task_events : emits
```

Migrations live in `backend/migrations` (Alembic); `0001_initial` creates the `vector`
extension, the enums, tables and the GIN index on `code_chunks.search_vector`.

## Design decisions

- **Explicit state machine instead of an agent framework.** The steps are few and fixed;
  persisting a status per step makes resume, approval and auditing straightforward.
- **Worktrees instead of copies.** Cheap, share object storage, and produce real branches.
- **The engine gates PRs.** Models are unreliable judges of their own output, so passing
  tests and a non-empty diff are hard requirements.
- **MCP through the REST API.** The MCP server holds no database credentials and has no
  approval tool.
