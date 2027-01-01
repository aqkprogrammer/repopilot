# Contributing to RepoPilot

Thanks for your interest. Bug reports, fixes, documentation and focused features are all
welcome.

## Before you start

- For anything larger than a small fix, open an issue first, so we can agree on the approach.
- Read [docs/architecture.md](docs/architecture.md) to see where a change belongs.
- Follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Setup

Follow [docs/development.md](docs/development.md). In short:

```bash
createdb repopilot_test
cd backend && uv sync && uv run pytest
cd ../frontend && pnpm install && pnpm test
```

## Making a change

1. Create a branch from `main`.
2. Keep the change focused. Add or update tests for every behaviour change.
3. Run the checks before pushing:

   ```bash
   cd backend
   uv run ruff check src tests && uv run ruff format --check src tests
   uv run mypy src && uv run pytest
   cd ../frontend
   pnpm typecheck && pnpm lint && pnpm test && pnpm build && pnpm test:e2e
   ```

4. Update the README or docs when behaviour, configuration or commands change, and add an
   entry under "Unreleased" in [CHANGELOG.md](CHANGELOG.md).
5. Open a pull request that says what changed, why, and how you tested it.

## Guidelines

- Treat repository content, issue text and model output as untrusted. Changes to prompts,
  the workspace or the sandbox need a test showing the guard still holds.
- Keep the human approval gates. A change that lets a task skip an approval will not be merged.
- No secrets in code, tests or fixtures. Tests must not call paid APIs; use `ScriptedLLM`
  and `HashingEmbeddings`.
- Write commit messages in the imperative mood ("Add issue analysis endpoint").

## Reporting bugs

Include the RepoPilot version or commit, how you run it (local or Docker), the LLM
provider, the steps to reproduce, and the relevant log lines with their `request_id`.
Remove tokens and private code first. Report security issues as described in
[SECURITY.md](SECURITY.md), not in public issues.
