"""MCP server exposing RepoPilot to MCP clients (Claude Desktop, Claude Code, IDEs).

It talks to a running RepoPilot API over HTTP, so it holds no database credentials. It
deliberately has no approval tool: approving a plan or a pull request stays a human action
in the RepoPilot UI or API, so an agent cannot approve its own work.

Configuration: REPOPILOT_API_URL (default http://localhost:8000) and REPOPILOT_API_KEY.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


class RepoPilotAPI:
    def __init__(
        self, base_url: str, api_key: str | None, http_client: httpx.AsyncClient | None = None
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = http_client or httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/api/v1", headers=headers, timeout=60.0
        )

    async def call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError(f"Could not reach the RepoPilot API: {exc}") from exc
        if response.status_code >= 400:
            try:
                error = response.json()["error"]
                message = f"{error['code']}: {error['message']}"
            except (ValueError, KeyError, TypeError):
                message = response.text[:500]
            # ToolError messages are returned to the MCP client; other exceptions are masked.
            raise ToolError(f"RepoPilot API {response.status_code} - {message}")
        return response.json() if response.content else None


def build_server(api: RepoPilotAPI) -> MCPServer:
    server = MCPServer(
        name="repopilot",
        instructions="Search indexed repositories and run RepoPilot engineering tasks. "
        "Tasks pause for human approval of the plan and of the pull request.",
    )

    @server.tool(description="List repositories registered with RepoPilot and their index status.")
    async def list_repositories() -> list[dict[str, Any]]:
        repos = await api.call("GET", "/repositories")
        return [
            {
                k: r[k]
                for k in ("id", "name", "status", "file_count", "chunk_count", "default_branch")
            }
            for r in repos
        ]

    @server.tool(description="Hybrid (keyword + semantic) code search within one repository.")
    async def search_code(repository_id: str, query: str, limit: int = 8) -> list[dict[str, Any]]:
        result = await api.call(
            "POST",
            f"/repositories/{repository_id}/search",
            json={"query": query, "limit": min(limit, 25)},
        )
        return [
            {k: h[k] for k in ("path", "symbol", "start_line", "end_line", "score", "content")}
            for h in result["hits"]
        ]

    @server.tool(description="Read a file from an indexed repository at its indexed commit.")
    async def read_file(repository_id: str, path: str) -> str:
        result = await api.call("GET", f"/repositories/{repository_id}/file", params={"path": path})
        return str(result["content"])

    @server.tool(
        description="Start a RepoPilot task. It plans, implements, tests and reviews "
        "the change, then waits for human approval before opening a PR."
    )
    async def create_task(repository_id: str, title: str, description: str) -> dict[str, Any]:
        task = await api.call(
            "POST",
            "/tasks",
            json={"repository_id": repository_id, "title": title, "description": description},
        )
        return {"id": task["id"], "status": task["status"]}

    @server.tool(description="Get a task's status, plan, review, test result and diff.")
    async def get_task(task_id: str) -> dict[str, Any]:
        task = await api.call("GET", f"/tasks/{task_id}")
        return {
            k: task.get(k)
            for k in (
                "id",
                "title",
                "status",
                "status_detail",
                "plan",
                "review",
                "test_result",
                "diff",
                "pr_url",
            )
        }

    @server.resource(
        "repopilot://repositories",
        mime_type="application/json",
        description="All registered repositories",
    )
    async def repositories_resource() -> list[dict[str, Any]]:
        return await api.call("GET", "/repositories")  # type: ignore[no-any-return]

    @server.prompt(description="Ask RepoPilot to fix a GitHub issue end to end.")
    def fix_issue(repository_id: str, issue_number: int) -> str:
        return (
            f"Use RepoPilot to fix issue #{issue_number} in repository {repository_id}: call "
            "search_code to locate the relevant code, then create_task with a precise "
            "description, then poll get_task and report the plan when it awaits approval."
        )

    return server


def main() -> None:
    api = RepoPilotAPI(
        os.environ.get("REPOPILOT_API_URL", "http://localhost:8000"),
        os.environ.get("REPOPILOT_API_KEY"),
    )
    build_server(api).run("stdio")


if __name__ == "__main__":
    main()
