"""Thin async wrapper over the git CLI. Tokens are passed as per-command HTTP headers,
never written into remote URLs or git config on disk."""

from __future__ import annotations

import asyncio
import base64
import os
import re
from dataclasses import dataclass
from pathlib import Path

from repopilot.errors import UpstreamError, ValidationFailedError

_GITHUB_URL = re.compile(
    r"^(?:https://github\.com/|git@github\.com:)(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)
_SAFE_REF = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")


@dataclass(frozen=True, slots=True)
class GitHubRef:
    owner: str
    repo: str

    @property
    def https_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"


def parse_github_url(url: str) -> GitHubRef | None:
    match = _GITHUB_URL.match(url.strip())
    return GitHubRef(match["owner"], match["repo"]) if match else None


def validate_ref(ref: str) -> str:
    if not _SAFE_REF.match(ref) or ".." in ref or ref.startswith(("-", "/")):
        raise ValidationFailedError(f"Unsafe git ref: {ref!r}")
    return ref


def _auth_args(token: str | None) -> list[str]:
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.extraHeader=Authorization: Basic {basic}"]


async def run_git(
    *args: str, cwd: Path | None = None, token: str | None = None, timeout: float = 600
) -> str:
    process = await asyncio.create_subprocess_exec(
        "git",
        *_auth_args(token),
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError as exc:
        process.kill()
        await process.wait()
        raise UpstreamError(f"git {args[0]} timed out after {timeout}s") from exc
    if process.returncode != 0:
        message = stderr.decode(errors="replace").strip()
        if token:
            message = message.replace(token, "***")
        raise UpstreamError(f"git {args[0]} failed: {message[:1000]}")
    return stdout.decode(errors="replace")


async def clone_or_fetch(url: str, dest: Path, token: str | None = None) -> str:
    """Clone ``url`` into ``dest`` (or fetch if present). Returns the default branch name."""
    if (dest / ".git").exists():
        await run_git("fetch", "--prune", "origin", cwd=dest, token=token)
        branch = await default_branch(dest)
        await run_git("checkout", "--force", branch, cwd=dest)
        await run_git("reset", "--hard", f"origin/{branch}", cwd=dest)
        return branch
    dest.parent.mkdir(parents=True, exist_ok=True)
    await run_git("clone", "--no-tags", "--", url, str(dest), token=token)
    return await default_branch(dest)


async def default_branch(repo: Path) -> str:
    try:
        ref = await run_git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=repo)
        return ref.strip().removeprefix("origin/")
    except UpstreamError:
        return (await run_git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo)).strip()


async def head_commit(repo: Path) -> str:
    return (await run_git("rev-parse", "HEAD", cwd=repo)).strip()


async def tracked_files(repo: Path) -> list[str]:
    """Files tracked by git, which already honours the repository's .gitignore."""
    output = await run_git("ls-files", "-z", cwd=repo)
    return [path for path in output.split("\0") if path]
