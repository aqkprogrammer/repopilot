"""The MCP server, exercised through the official MCP client over an in-memory transport."""

import json

import httpx
from mcp.client.client import Client

from repopilot.mcp_server import RepoPilotAPI, build_server

HIT = {
    "path": "calculator.py",
    "symbol": "divide",
    "start_line": 8,
    "end_line": 10,
    "score": 0.03,
    "content": "def divide(...)",
    "kind": "function",
    "chunk_id": 1,
    "language": "python",
    "matched_by": ["keyword"],
}


def _api(requests: list[httpx.Request]) -> RepoPilotAPI:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.endswith("/search"):
            return httpx.Response(200, json={"query": "q", "modes": ["keyword"], "hits": [HIT]})
        if path == "/api/v1/tasks" and request.method == "POST":
            return httpx.Response(201, json={"id": "t-1", "status": "queued"})
        if path.endswith("/file"):
            return httpx.Response(
                404, json={"error": {"code": "not_found", "message": "File is not in the index"}}
            )
        return httpx.Response(200, json=[])

    return RepoPilotAPI(
        "http://repopilot.test",
        None,
        http_client=httpx.AsyncClient(
            base_url="http://repopilot.test/api/v1", transport=httpx.MockTransport(handler)
        ),
    )


async def test_tools_are_listed_without_an_approval_tool() -> None:
    async with Client(build_server(_api([]))) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert names == {"list_repositories", "search_code", "read_file", "create_task", "get_task"}
    assert not any("approv" in name for name in names)


async def test_search_and_create_task_call_the_rest_api() -> None:
    requests: list[httpx.Request] = []
    async with Client(build_server(_api(requests))) as client:
        search = await client.call_tool(
            "search_code", {"repository_id": "r-1", "query": "divide", "limit": 100}
        )
        task = await client.call_tool(
            "create_task", {"repository_id": "r-1", "title": "T", "description": "D"}
        )
    assert not search.is_error
    assert "calculator.py" in search.content[0].text  # type: ignore[union-attr]
    assert json.loads(requests[0].content)["limit"] == 25  # clamped
    assert json.loads(task.content[0].text)["id"] == "t-1"  # type: ignore[union-attr]


async def test_api_errors_surface_as_tool_errors() -> None:
    async with Client(build_server(_api([]))) as client:
        result = await client.call_tool("read_file", {"repository_id": "r", "path": "x.py"})
    assert result.is_error
    assert "not_found" in result.content[0].text  # type: ignore[union-attr]
