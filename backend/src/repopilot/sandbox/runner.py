"""Sandboxed command execution for agent-generated tests.

``DockerSandbox`` is the default: no network, dropped capabilities, memory/CPU/PID limits,
only the task worktree mounted. ``LocalSandbox`` runs on the host with a scrubbed
environment and a timeout; it is for local development and must be enabled explicitly.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from repopilot.config import SandboxMode, Settings
from repopilot.errors import SandboxError

MAX_OUTPUT_CHARS = 20_000


@dataclass(frozen=True, slots=True)
class CommandResult:
    command: str
    runner: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "passed": self.passed}


class Sandbox(Protocol):
    name: str

    async def run(self, command: str, workdir: Path) -> CommandResult: ...


def _tail(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return "...[truncated]...\n" + text[-MAX_OUTPUT_CHARS:]


async def _execute(
    argv: list[str], *, cwd: Path | None, env: dict[str, str] | None, timeout: int
) -> tuple[int, bytes, bytes, bool, int]:
    started = time.perf_counter()
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        timed_out = True
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = await process.communicate()
    duration = int((time.perf_counter() - started) * 1000)
    return (
        process.returncode if process.returncode is not None else -1,
        stdout,
        stderr,
        timed_out,
        duration,
    )


class LocalSandbox:
    name = "local"

    def __init__(self, timeout_seconds: int) -> None:
        self.timeout = timeout_seconds

    async def run(self, command: str, workdir: Path) -> CommandResult:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(workdir),
            "LANG": "C.UTF-8",
            "CI": "true",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        code, out, err, timed_out, duration = await _execute(
            ["/bin/sh", "-c", command], cwd=workdir, env=env, timeout=self.timeout
        )
        return CommandResult(command, self.name, code, _tail(out), _tail(err), duration, timed_out)


class DockerSandbox:
    name = "docker"

    def __init__(
        self, *, image: str, timeout_seconds: int, memory: str, cpus: str, network: str = "none"
    ) -> None:
        self.image = image
        self.timeout = timeout_seconds
        self.memory = memory
        self.cpus = cpus
        self.network = network

    def build_argv(self, command: str, workdir: Path) -> list[str]:
        return [
            "docker",
            "run",
            "--rm",
            "--network",
            self.network,
            "--memory",
            self.memory,
            "--cpus",
            self.cpus,
            "--pids-limit",
            "512",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-e",
            "HOME=/tmp",
            "-e",
            "CI=true",
            "-v",
            f"{workdir.resolve()}:/workspace",
            "-w",
            "/workspace",
            self.image,
            "/bin/sh",
            "-c",
            command,
        ]

    async def run(self, command: str, workdir: Path) -> CommandResult:
        try:
            code, out, err, timed_out, duration = await _execute(
                self.build_argv(command, workdir), cwd=None, env=None, timeout=self.timeout
            )
        except FileNotFoundError as exc:
            raise SandboxError("docker is not installed") from exc
        if code == 125:  # docker itself failed (daemon down, bad image, ...)
            raise SandboxError(f"docker could not start the sandbox: {_tail(err)[:500]}")
        return CommandResult(command, self.name, code, _tail(out), _tail(err), duration, timed_out)


def build_sandbox(settings: Settings) -> Sandbox | None:
    match settings.sandbox_mode:
        case SandboxMode.DOCKER:
            return DockerSandbox(
                image=settings.sandbox_image,
                timeout_seconds=settings.sandbox_timeout_seconds,
                memory=settings.sandbox_memory,
                cpus=settings.sandbox_cpus,
                network=settings.sandbox_network,
            )
        case SandboxMode.LOCAL:
            return LocalSandbox(settings.sandbox_timeout_seconds)
        case _:
            return None
