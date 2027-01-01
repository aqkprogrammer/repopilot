import shutil
import subprocess
from pathlib import Path

import pytest

from repopilot.sandbox.runner import DockerSandbox, LocalSandbox


async def test_local_sandbox_reports_pass_and_fail(tmp_path: Path) -> None:
    sandbox = LocalSandbox(timeout_seconds=10)
    ok = await sandbox.run("echo hello", tmp_path)
    assert ok.passed and ok.stdout.strip() == "hello"
    failed = await sandbox.run("echo boom >&2; exit 3", tmp_path)
    assert not failed.passed and failed.exit_code == 3 and "boom" in failed.stderr


async def test_local_sandbox_scrubs_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPOPILOT_GITHUB_TOKEN", "secret-value")
    result = await LocalSandbox(timeout_seconds=10).run("env", tmp_path)
    assert "secret-value" not in result.stdout
    assert f"HOME={tmp_path}" in result.stdout


async def test_local_sandbox_times_out(tmp_path: Path) -> None:
    result = await LocalSandbox(timeout_seconds=1).run("sleep 5", tmp_path)
    assert result.timed_out and not result.passed
    assert result.duration_ms < 4000


def test_docker_sandbox_isolation_flags(tmp_path: Path) -> None:
    argv = DockerSandbox(
        image="python:3.13-slim", timeout_seconds=60, memory="1g", cpus="1"
    ).build_argv("pytest", tmp_path)
    joined = " ".join(argv)
    for flag in (
        "--network none",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--pids-limit 512",
        "--memory 1g",
        "--rm",
    ):
        assert flag in joined
    assert f"{tmp_path.resolve()}:/workspace" in argv


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _docker_available(), reason="Docker daemon not available")
async def test_docker_sandbox_blocks_network(tmp_path: Path) -> None:
    sandbox = DockerSandbox(image="python:3.13-slim", timeout_seconds=120, memory="512m", cpus="1")
    result = await sandbox.run(
        "python -c \"import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)\"",
        tmp_path,
    )
    assert not result.passed
