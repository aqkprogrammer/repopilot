"""Per-task git worktrees: isolated working copies where agent edits are applied and diffed."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol

from repopilot.errors import ValidationFailedError
from repopilot.ingestion import git


class Edit(Protocol):
    operation: Literal["write", "replace", "delete"]
    path: str
    content: str | None
    search: str | None
    replace: str | None


# Artifacts that test runs create; excluded so they never show up in task diffs.
ARTIFACT_EXCLUDES = (
    ".pytest_cache/",
    "__pycache__/",
    "*.pyc",
    ".mypy_cache/",
    ".ruff_cache/",
    ".coverage",
    "coverage/",
    "htmlcov/",
    "node_modules/",
    ".venv/",
    ".next/",
    "target/",
    ".cache/",
)


@dataclass(frozen=True, slots=True)
class EditOutcome:
    path: str
    operation: str
    ok: bool
    error: str | None = None


class TaskWorkspace:
    def __init__(self, root: Path, base_commit: str) -> None:
        self.root = root
        self.base_commit = base_commit

    @classmethod
    async def create(
        cls, checkout: Path, worktrees_dir: Path, name: str, branch: str, base_commit: str
    ) -> TaskWorkspace:
        root = worktrees_dir / name
        if root.exists():
            return cls(root, base_commit)
        worktrees_dir.mkdir(parents=True, exist_ok=True)
        git.validate_ref(branch)
        exclude = checkout / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text() if exclude.exists() else ""
        missing = [p for p in ARTIFACT_EXCLUDES if p not in existing.splitlines()]
        if missing:
            exclude.write_text(existing.rstrip("\n") + "\n" + "\n".join(missing) + "\n")
        await git.run_git("worktree", "add", "-B", branch, str(root), base_commit, cwd=checkout)
        return cls(root, base_commit)

    @classmethod
    def open(cls, worktrees_dir: Path, name: str, base_commit: str) -> TaskWorkspace:
        return cls(worktrees_dir / name, base_commit)

    @property
    def exists(self) -> bool:
        return self.root.is_dir()

    def resolve(self, path: str) -> Path:
        """Map a repository-relative path to a location inside the worktree, refusing escapes."""
        pure = PurePosixPath(path.strip())
        if not path.strip() or pure.is_absolute() or ".." in pure.parts:
            raise ValidationFailedError(
                f"Path must be relative and inside the repository: {path!r}"
            )
        if pure.parts and pure.parts[0] == ".git":
            raise ValidationFailedError("Edits to .git are not allowed")
        target = (self.root / pure).resolve()
        if not target.is_relative_to(self.root.resolve()):
            raise ValidationFailedError(f"Path escapes the repository: {path!r}")
        return target

    def read(self, path: str, max_bytes: int = 400_000) -> str | None:
        target = self.resolve(path)
        if not target.is_file():
            return None
        return target.read_bytes()[:max_bytes].decode("utf-8", errors="replace")

    def apply(self, edits: list[Edit]) -> list[EditOutcome]:
        outcomes: list[EditOutcome] = []
        for edit in edits:
            try:
                self._apply_one(edit)
                outcomes.append(EditOutcome(edit.path, edit.operation, ok=True))
            except (ValidationFailedError, OSError) as exc:
                message = exc.message if isinstance(exc, ValidationFailedError) else str(exc)
                outcomes.append(EditOutcome(edit.path, edit.operation, ok=False, error=message))
        return outcomes

    def _apply_one(self, edit: Edit) -> None:
        target = self.resolve(edit.path)
        if edit.operation == "write":
            if edit.content is None:
                raise ValidationFailedError("write requires content")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(edit.content, encoding="utf-8")
        elif edit.operation == "replace":
            if edit.search is None or edit.replace is None:
                raise ValidationFailedError("replace requires search and replace")
            if not target.is_file():
                raise ValidationFailedError(f"{edit.path} does not exist")
            original = target.read_text(encoding="utf-8")
            occurrences = original.count(edit.search)
            if occurrences != 1:
                raise ValidationFailedError(
                    f"search text must occur exactly once in {edit.path}; found {occurrences}"
                )
            target.write_text(original.replace(edit.search, edit.replace, 1), encoding="utf-8")
        elif edit.operation == "delete":
            if not target.is_file():
                raise ValidationFailedError(f"{edit.path} does not exist")
            target.unlink()
        else:  # pragma: no cover - guarded by the schema
            raise ValidationFailedError(f"Unknown operation {edit.operation}")

    async def diff(self) -> str:
        await git.run_git("add", "--all", cwd=self.root)
        return await git.run_git("diff", "--cached", "--no-color", self.base_commit, cwd=self.root)

    async def changed_files(self) -> list[str]:
        await git.run_git("add", "--all", cwd=self.root)
        output = await git.run_git(
            "diff", "--cached", "--name-only", self.base_commit, cwd=self.root
        )
        return [line for line in output.splitlines() if line]

    async def commit(self, message: str) -> str:
        await git.run_git("add", "--all", cwd=self.root)
        await git.run_git(
            "-c",
            "user.name=RepoPilot",
            "-c",
            "user.email=repopilot@users.noreply.github.com",
            "commit",
            "--no-verify",
            "-m",
            message,
            cwd=self.root,
        )
        return await git.head_commit(self.root)

    async def remove(self, checkout: Path) -> None:
        if self.root.exists():
            try:
                await git.run_git("worktree", "remove", "--force", str(self.root), cwd=checkout)
            except Exception:
                shutil.rmtree(self.root, ignore_errors=True)


def detect_test_command(root: Path) -> str | None:
    """Best-effort guess of the project's test command from conventional manifests."""
    package_json = root / "package.json"
    if package_json.is_file():
        try:
            scripts = json.loads(package_json.read_text()).get("scripts", {})
        except (json.JSONDecodeError, OSError):
            scripts = {}
        test_script = scripts.get("test", "")
        if test_script and "no test specified" not in test_script:
            if (root / "pnpm-lock.yaml").exists():
                return "pnpm test"
            if (root / "yarn.lock").exists():
                return "yarn test"
            return "npm test"
    if (
        (root / "pyproject.toml").is_file()
        or (root / "pytest.ini").is_file()
        or (root / "setup.cfg").is_file()
    ):
        return "python -m pytest -q"
    if (root / "go.mod").is_file():
        return "go test ./..."
    if (root / "Cargo.toml").is_file():
        return "cargo test"
    if any(root.glob("test_*.py")) or (root / "tests").is_dir():
        return "python -m pytest -q"
    return None
