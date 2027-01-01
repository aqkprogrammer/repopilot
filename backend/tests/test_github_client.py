import json

import httpx
import pytest

from repopilot.errors import UpstreamError, ValidationFailedError
from repopilot.github.client import GitHubClient


def _client(handler, token: str | None = "ghp_test") -> GitHubClient:  # type: ignore[no-untyped-def]
    return GitHubClient(
        api_url="https://api.github.test",
        token=token,
        http_client=httpx.AsyncClient(
            base_url="https://api.github.test", transport=httpx.MockTransport(handler)
        ),
    )


async def test_get_issue_with_comments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer ghp_test"
        if request.url.path.endswith("/comments"):
            return httpx.Response(200, json=[{"body": "Repro: divide(1, 0)"}])
        return httpx.Response(
            200,
            json={
                "number": 7,
                "title": "Crash on zero",
                "body": "It crashes",
                "state": "open",
                "html_url": "https://github.com/o/r/issues/7",
                "labels": [{"name": "bug"}],
                "comments": 1,
            },
        )

    issue = await _client(handler).get_issue("o", "r", 7)
    assert issue.title == "Crash on zero" and issue.labels == ["bug"]
    assert issue.comments == ["Repro: divide(1, 0)"]


async def test_pull_requests_are_not_issues() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"number": 8, "pull_request": {}, "title": "x"})

    with pytest.raises(ValidationFailedError):
        await _client(handler).get_issue("o", "r", 8)


async def test_create_pull_request_payload_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body == {
            "title": "T",
            "body": "B",
            "head": "repopilot/x",
            "base": "main",
            "draft": True,
        }
        return httpx.Response(
            201, json={"number": 12, "html_url": "https://github.com/o/r/pull/12"}
        )

    pr = await _client(handler).create_pull_request(
        "o", "r", title="T", body="B", head="repopilot/x", base="main"
    )
    assert pr.number == 12

    with pytest.raises(ValidationFailedError):
        await _client(handler, token=None).create_pull_request(
            "o", "r", title="T", body="B", head="h", base="main"
        )

    failing = _client(lambda _: httpx.Response(404, json={"message": "Not Found"}))
    with pytest.raises(UpstreamError, match="404"):
        await failing.get_issue("o", "r", 1)
