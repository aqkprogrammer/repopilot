from dataclasses import dataclass
from pathlib import Path

import pytest

from repopilot.errors import ValidationFailedError
from repopilot.ingestion import git as gitops
from repopilot.workspace.workspace import TaskWorkspace, detect_test_command
from tests.conftest import git


@dataclass
class E:
    operation: str
    path: str
    content: str | None = None
    search: str | None = None
    replace: str | None = None


@pytest.fixture
async def workspace(sample_repo: Path, tmp_path: Path) -> TaskWorkspace:
    head = git(sample_repo, "rev-parse", "HEAD").strip()
    return await TaskWorkspace.create(sample_repo, tmp_path / "wt", "t1", "repopilot/t1", head)


@pytest.mark.parametrize("path", ["../escape.py", "/etc/passwd", ".git/config", "a/../../b", ""])
def test_resolve_rejects_paths_outside_repo(tmp_path: Path, path: str) -> None:
    with pytest.raises(ValidationFailedError):
        TaskWorkspace(tmp_path, "HEAD").resolve(path)


async def test_apply_edits_and_diff(workspace: TaskWorkspace) -> None:
    outcomes = workspace.apply(
        [
            E(
                "replace",
                "calculator.py",
                search="    return numerator / denominator",
                replace="    if denominator == 0:\n        raise ValueError('zero')\n"
                "    return numerator / denominator",
            ),
            E("write", "docs/notes.md", content="# Notes\n"),
            E("delete", "README.md"),
        ]
    )
    assert all(o.ok for o in outcomes), outcomes
    diff = await workspace.diff()
    assert "+        raise ValueError('zero')" in diff
    assert "docs/notes.md" in diff
    assert sorted(await workspace.changed_files()) == [
        "README.md",
        "calculator.py",
        "docs/notes.md",
    ]


async def test_replace_requires_exactly_one_match(workspace: TaskWorkspace) -> None:
    [missing, ambiguous] = workspace.apply(
        [
            E("replace", "calculator.py", search="not present", replace="x"),
            E("replace", "calculator.py", search="float", replace="int"),
        ]
    )
    assert not missing.ok and "found 0" in (missing.error or "")
    assert not ambiguous.ok and "exactly once" in (ambiguous.error or "")


async def test_commit_on_task_branch_and_artifacts_excluded(workspace: TaskWorkspace) -> None:
    (workspace.root / ".pytest_cache").mkdir()
    (workspace.root / ".pytest_cache" / "x").write_text("cache")
    workspace.apply([E("write", "new.py", content="X = 1\n")])
    assert await workspace.changed_files() == ["new.py"]
    commit = await workspace.commit("Add new module")
    assert len(commit) == 40
    branch = await gitops.run_git("rev-parse", "--abbrev-ref", "HEAD", cwd=workspace.root)
    assert branch.strip() == "repopilot/t1"


def test_detect_test_command(tmp_path: Path) -> None:
    assert detect_test_command(tmp_path) is None
    (tmp_path / "go.mod").write_text("module x")
    assert detect_test_command(tmp_path) == "go test ./..."
    (tmp_path / "package.json").write_text('{"scripts": {"test": "vitest run"}}')
    (tmp_path / "pnpm-lock.yaml").write_text("")
    assert detect_test_command(tmp_path) == "pnpm test"


def test_unsafe_git_refs_rejected() -> None:
    for ref in ("-upload-pack=x", "a..b", "/abs", "has space"):
        with pytest.raises(ValidationFailedError):
            gitops.validate_ref(ref)
    assert gitops.validate_ref("repopilot/fix-1") == "repopilot/fix-1"


def test_parse_github_url() -> None:
    ref = gitops.parse_github_url("https://github.com/octo/hello-world.git")
    assert ref is not None and (ref.owner, ref.repo) == ("octo", "hello-world")
    assert gitops.parse_github_url("git@github.com:octo/hello.git") is not None
    assert gitops.parse_github_url("https://gitlab.com/octo/hello") is None
