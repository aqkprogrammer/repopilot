# Security Policy

## Supported versions

RepoPilot is pre-1.0. Security fixes go into the latest release on `main`.

## Reporting a vulnerability

Please **do not** open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/aqkprogrammer/repopilot/security/advisories/new)
for this repository. Include:

- what you found and its impact,
- steps or a proof of concept to reproduce it,
- the affected version or commit and your configuration (sandbox mode, provider).

You can expect an acknowledgement within 5 working days. Once the issue is confirmed,
we'll agree on a fix and disclosure timeline with you, and credit you unless you prefer
otherwise.

## Security model

RepoPilot runs code written by a language model against repositories you point it at.
Know its boundaries:

- **API access.** Without `REPOPILOT_API_KEY` the API accepts any request. Set a key
  whenever the API is reachable by anyone but you, and expose only the web UI.
- **Sandbox.** `docker` mode runs tests with no network, all capabilities dropped, a
  non-root user and resource limits. `local` mode is **not** isolation: tests run as your
  user with a scrubbed environment. Use it only for code you trust.
- **Prompt injection.** Repository files and issue text can contain instructions aimed at
  the agents. Prompts fence this content, edits are confined to the task worktree, the
  model's own test command runs only in Docker, and every plan and PR needs human approval.
  Still, review diffs before approving them.
- **Tokens.** The GitHub token is passed to git per command and redacted from logs and
  error messages. Use a fine-grained token limited to the repositories RepoPilot works on.
  Pull requests are opened as drafts.

Out of scope: problems that need an attacker who already has the API key or shell access
to the host, and behaviour that is documented above (such as `local` mode's lack of
isolation).
