# RepoPilot web UI

Next.js 16 app for RepoPilot. See the [project README](../README.md) for setup and
[docs/development.md](../docs/development.md) for the frontend workflow.

```bash
pnpm install
pnpm dev          # http://localhost:3000, proxies /api/rp/* to REPOPILOT_API_URL
pnpm test         # unit tests (vitest)
pnpm build && pnpm test:e2e   # browser tests against the production build
```
