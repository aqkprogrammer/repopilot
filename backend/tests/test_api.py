"""End-to-end API tests: real FastAPI app, real PostgreSQL, real git worktrees and a real
sandboxed test run. Only the LLM is a scripted test double."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr

from repopilot.agents.schemas import ChangeSet, FileEdit, Plan, PlanStep, Review, TestPlan
from repopilot.config import Settings
from repopilot.container import build_container
from repopilot.main import create_app
from repopilot.sandbox.runner import LocalSandbox
from tests.conftest import HashingEmbeddings, ScriptedLLM, git

pytestmark = pytest.mark.usefixtures("clean_db")

PLAN = Plan(
    summary="Make divide raise ValueError when the denominator is zero.",
    steps=[
        PlanStep(
            title="Guard zero denominator", description="Raise ValueError", files=["calculator.py"]
        )
    ],
    files_to_read=["tests/test_calculator.py"],
    files_to_change=["calculator.py"],
    test_strategy="Add a pytest case asserting ValueError for divide(1, 0).",
    risks=["Callers relying on ZeroDivisionError"],
)
FIX = ChangeSet(
    summary="Guard against zero denominators.",
    edits=[
        FileEdit(
            operation="replace",
            path="calculator.py",
            search="    return numerator / denominator",
            replace='    if denominator == 0:\n        raise ValueError("denominator must not be zero")\n'
            "    return numerator / denominator",
        )
    ],
)
TESTS = TestPlan(
    rationale="Cover the zero case.",
    command=None,
    edits=[
        FileEdit(
            operation="write",
            path="tests/test_divide_zero.py",
            content="import pytest\n\nfrom calculator import divide\n\n\n"
            "def test_divide_by_zero_raises() -> None:\n"
            "    with pytest.raises(ValueError):\n        divide(1, 0)\n",
        )
    ],
)
APPROVE = Review(verdict="approve", summary="Correct and tested.", comments=[])


@pytest.fixture
async def make_client(settings: Settings) -> AsyncIterator[Any]:
    managers: list[LifespanManager] = []
    clients: list[httpx.AsyncClient] = []

    async def factory(llm: ScriptedLLM | None, **overrides: Any) -> httpx.AsyncClient:
        configured = settings.model_copy(update=overrides)
        container = build_container(
            configured,
            llm=llm,
            embeddings=HashingEmbeddings(),
            sandbox=LocalSandbox(120),
            use_defaults=False,
        )
        app = create_app(configured, container)
        manager = LifespanManager(app)
        await manager.__aenter__()
        managers.append(manager)
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=manager.app), base_url="http://test"
        )
        clients.append(client)
        return client

    yield factory
    for client in clients:
        await client.aclose()
    for manager in managers:
        await manager.__aexit__(None, None, None)


async def wait_for(
    client: httpx.AsyncClient, url: str, predicate: Any, timeout: float = 60
) -> dict[str, Any]:
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        body = (await client.get(url)).json()
        if predicate(body):
            return body  # type: ignore[no-any-return]
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"Timed out waiting on {url}: {body}")
        await asyncio.sleep(0.1)


async def register(client: httpx.AsyncClient, repo: Path) -> dict[str, Any]:
    response = await client.post("/api/v1/repositories", json={"source_url": str(repo)})
    assert response.status_code == 202, response.text
    return await wait_for(
        client,
        f"/api/v1/repositories/{response.json()['id']}",
        lambda b: b["status"] in ("ready", "failed"),
    )


async def test_health_capabilities_and_errors(make_client: Any) -> None:
    client = await make_client(None)
    assert (await client.get("/health")).json()["status"] == "ok"
    assert (await client.get("/health/ready")).json() == {"status": "ready", "database": "ok"}
    caps = (await client.get("/api/v1/capabilities")).json()
    assert caps["llm_provider"] == "none" and caps["sandbox"] == "local"
    missing = await client.get("/api/v1/repositories/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    invalid = await client.post("/api/v1/repositories", json={"source_url": "relative/path"})
    assert invalid.status_code == 422
    assert invalid.headers["x-request-id"]


async def test_api_key_required_when_configured(make_client: Any) -> None:
    client = await make_client(None, api_key=SecretStr("s3cret"))
    assert (await client.get("/api/v1/repositories")).status_code == 401
    ok = await client.get("/api/v1/repositories", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200
    assert (await client.get("/health")).status_code == 200  # probes stay open


async def test_rate_limit_on_expensive_endpoints(make_client: Any, sample_repo: Path) -> None:
    client = await make_client(None, rate_limit_per_minute=2)
    statuses = [
        (await client.post("/api/v1/repositories", json={"source_url": "x"})).status_code
        for _ in range(3)
    ]
    assert statuses[-1] == 429


async def test_repository_browse_search_and_memory(make_client: Any, sample_repo: Path) -> None:
    client = await make_client(None)
    repo = await register(client, sample_repo)
    assert repo["status"] == "ready" and repo["embedding_model"] == "hashing-test-64"
    rid = repo["id"]
    dup = await client.post("/api/v1/repositories", json={"source_url": str(sample_repo)})
    assert dup.status_code == 409

    tree = (await client.get(f"/api/v1/repositories/{rid}/tree")).json()
    assert "calculator.py" in tree and "image.bin" not in tree
    file = (
        await client.get(f"/api/v1/repositories/{rid}/file", params={"path": "calculator.py"})
    ).json()
    assert "def divide" in file["content"] and file["language"] == "python"
    escape = await client.get(f"/api/v1/repositories/{rid}/file", params={"path": "../x"})
    assert escape.status_code == 404

    result = (
        await client.post(
            f"/api/v1/repositories/{rid}/search", json={"query": "divide by denominator"}
        )
    ).json()
    assert result["modes"] == ["keyword", "semantic"]
    assert result["hits"][0]["symbol"] == "divide"

    put = await client.put(
        f"/api/v1/repositories/{rid}/memories/style", json={"content": "Use type hints everywhere"}
    )
    assert put.status_code == 200 and put.json()["source"] == "user"
    memories = (await client.get(f"/api/v1/repositories/{rid}/memories")).json()
    assert [m["key"] for m in memories] == ["style"]
    assert (await client.delete(f"/api/v1/repositories/{rid}/memories/style")).status_code == 204
    assert (await client.delete(f"/api/v1/repositories/{rid}/memories/style")).status_code == 404


async def test_full_task_lifecycle(
    make_client: Any, sample_repo: Path, scripted_llm: ScriptedLLM, settings: Settings
) -> None:
    scripted_llm.queue(Plan, PLAN)
    scripted_llm.queue(ChangeSet, FIX)
    scripted_llm.queue(TestPlan, TESTS)
    scripted_llm.queue(Review, APPROVE)
    client = await make_client(scripted_llm)
    repo = await register(client, sample_repo)

    created = await client.post(
        "/api/v1/tasks",
        json={
            "repository_id": repo["id"],
            "title": "Reject division by zero",
            "description": "divide(1, 0) should raise ValueError instead of ZeroDivisionError.",
        },
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    url = f"/api/v1/tasks/{task_id}"

    task = await wait_for(client, url, lambda b: b["status"] == "awaiting_plan_approval")
    assert task["plan"]["files_to_change"] == ["calculator.py"]
    assert task["branch_name"].startswith("repopilot/reject-division-by-zero-")
    # The planner saw the task and code retrieved by hybrid search, fenced as data.
    planner_prompt = scripted_llm.prompts_for(Plan)[0]
    assert "Reject division by zero" in planner_prompt and "def divide" in planner_prompt

    approve = await client.post(f"{url}/approval", json={"approve": True})
    assert approve.status_code == 200
    task = await wait_for(client, url, lambda b: b["status"] == "awaiting_pr_approval")

    assert 'raise ValueError("denominator must not be zero")' in task["diff"]
    assert "tests/test_divide_zero.py" in task["diff"]
    assert ".pytest_cache" not in task["diff"]
    tests = task["test_result"]
    assert (
        tests["passed"] and tests["command"] == "python -m pytest -q" and tests["runner"] == "local"
    )
    assert "3 passed" in tests["stdout"]
    assert task["review"]["verdict"] == "approve"
    assert task["input_tokens"] == 400 and task["output_tokens"] == 200
    # The developer saw exact file content to quote in `replace` edits.
    assert "return numerator / denominator" in scripted_llm.prompts_for(ChangeSet)[0]

    memories = (await client.get(f"/api/v1/repositories/{repo['id']}/memories")).json()
    assert {m["key"]: m["content"] for m in memories} == {"test_command": "python -m pytest -q"}

    # A second approval call at the wrong gate is a conflict, not a silent no-op.
    await client.post(f"{url}/approval", json={"approve": True})
    task = await wait_for(client, url, lambda b: b["status"] == "completed")
    assert task["status_detail"].startswith("Committed locally on branch repopilot/")
    assert (await client.post(f"{url}/approval", json={"approve": True})).status_code == 409

    worktree = settings.data_dir / "worktrees" / task_id
    log = git(worktree, "log", "--format=%an|%s", "-1")
    assert log.strip() == "RepoPilot|Reject division by zero"

    events = (await client.get(f"{url}/events")).json()
    types = [e["type"] for e in events]
    for expected in (
        "workspace",
        "plan",
        "approval",
        "edits",
        "command",
        "tests",
        "review",
        "commit",
    ):
        assert expected in types
    statuses = [e["data"]["status"] for e in events if e["type"] == "status"]
    assert statuses[:3] == ["queued", "planning", "awaiting_plan_approval"]
    assert statuses[-1] == "completed"
    assert {e["agent"] for e in events if e["type"] == "llm_call"} == {
        "planner",
        "developer",
        "tester",
        "reviewer",
    }

    # SSE replays the persisted history and closes once the task is terminal.
    async with client.stream("GET", f"{url}/stream") as stream:
        body = (await stream.aread()).decode()
    replayed = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
    assert [e["id"] for e in replayed] == [e["id"] for e in events]
    async with client.stream(
        "GET", f"{url}/stream", headers={"Last-Event-ID": str(events[-3]["id"])}
    ) as stream:
        body = (await stream.aread()).decode()
    assert len([line for line in body.splitlines() if line.startswith("data:")]) == 2


async def test_review_loop_feeds_back_and_stops_after_max_iterations(
    make_client: Any, sample_repo: Path, scripted_llm: ScriptedLLM
) -> None:
    changes = Review(
        verdict="request_changes",
        summary="Message is unclear.",
        comments=[
            {
                "path": "calculator.py",
                "line": 10,
                "severity": "major",
                "comment": "Say which argument was zero",
            }
        ],
    )
    scripted_llm.queue(Plan, PLAN)
    scripted_llm.queue(
        ChangeSet,
        FIX,
        ChangeSet(
            summary="noop", edits=[FileEdit(operation="write", path="NOTES.md", content="retry\n")]
        ),
    )
    scripted_llm.queue(TestPlan, TestPlan(rationale="none", edits=[], command=None))
    scripted_llm.queue(Review, changes)
    client = await make_client(scripted_llm, require_plan_approval=False)
    repo = await register(client, sample_repo)
    task_id = (
        await client.post(
            "/api/v1/tasks",
            json={"repository_id": repo["id"], "title": "Zero", "description": "Handle zero"},
        )
    ).json()["id"]

    task = await wait_for(
        client, f"/api/v1/tasks/{task_id}", lambda b: b["status"] == "needs_attention"
    )
    assert task["iteration"] == 1
    assert "after 2 iterations" in task["status_detail"]
    second_attempt = scripted_llm.prompts_for(ChangeSet)[1]
    assert "Say which argument was zero" in second_attempt


async def test_reject_plan_and_cancel(
    make_client: Any, sample_repo: Path, scripted_llm: ScriptedLLM
) -> None:
    scripted_llm.queue(Plan, PLAN)
    client = await make_client(scripted_llm)
    repo = await register(client, sample_repo)

    async def new_task() -> str:
        response = await client.post(
            "/api/v1/tasks", json={"repository_id": repo["id"], "title": "T", "description": "D"}
        )
        task_id = response.json()["id"]
        await wait_for(
            client, f"/api/v1/tasks/{task_id}", lambda b: b["status"] == "awaiting_plan_approval"
        )
        return task_id

    rejected = await new_task()
    body = (
        await client.post(
            f"/api/v1/tasks/{rejected}/approval",
            json={"approve": False, "comment": "Wrong approach"},
        )
    ).json()
    assert body["status"] == "rejected" and body["status_detail"] == "Wrong approach"

    cancelled = await new_task()
    assert (await client.post(f"/api/v1/tasks/{cancelled}/cancel")).json()["status"] == "cancelled"
    assert (await client.post(f"/api/v1/tasks/{cancelled}/cancel")).status_code == 409

    listed = (await client.get("/api/v1/tasks", params={"repository_id": repo["id"]})).json()
    assert {t["status"] for t in listed} == {"rejected", "cancelled"}


async def test_task_fails_clearly_without_llm(make_client: Any, sample_repo: Path) -> None:
    client = await make_client(None)
    repo = await register(client, sample_repo)
    task_id = (
        await client.post(
            "/api/v1/tasks", json={"repository_id": repo["id"], "title": "T", "description": "D"}
        )
    ).json()["id"]
    task = await wait_for(client, f"/api/v1/tasks/{task_id}", lambda b: b["status"] == "failed")
    assert "No LLM provider configured" in task["status_detail"]


async def test_task_requires_ready_repository_and_valid_input(make_client: Any) -> None:
    client = await make_client(None)
    bad = await client.post(
        "/api/v1/tasks", json={"repository_id": "00000000-0000-0000-0000-000000000000"}
    )
    assert bad.status_code == 422
    errors = bad.json()["error"]["details"]["errors"]
    assert "title and description, or an issue_number" in errors[0]["msg"]
