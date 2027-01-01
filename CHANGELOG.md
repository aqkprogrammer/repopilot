# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2027-01-01

### Added

- Repository registration from GitHub URLs or local git paths, with indexing of tracked
  files at a pinned commit.
- AST-based Python chunking and declaration/window chunking for other languages.
- Hybrid code search: PostgreSQL full-text search and pgvector similarity fused by
  reciprocal rank fusion.
- Task engine with planner, developer, tester and reviewer agents, persisted states,
  plan and pull-request approval gates, review iterations, cancellation and resume.
- Per-task git worktrees and Docker or local test sandboxes.
- GitHub issue intake, issue analysis, branch push and draft pull requests.
- Repository memory fed to the agents.
- Anthropic and OpenAI-compatible (including Ollama) LLM and embedding providers.
- REST API with server-sent event streams, optional API key, rate limiting, health checks
  and structured logs.
- MCP server with search, file, repository and task tools.
- Next.js web UI with live task timeline, diff viewer and approvals, in dark and light themes.
- Docker images, Docker Compose stack and GitHub Actions CI.
