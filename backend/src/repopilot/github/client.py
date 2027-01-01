"""Minimal GitHub REST client: read issues, open pull requests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from repopilot.errors import UpstreamError, ValidationFailedError


@dataclass(frozen=True, slots=True)
class Issue:
    number: int
    title: str
    body: str
    state: str
    url: str
    labels: list[str]
    comments: list[str]


@dataclass(frozen=True, slots=True)
class PullRequest:
    number: int
    url: str


class GitHubClient:
    def __init__(
        self, *, api_url: str, token: str | None, http_client: httpx.AsyncClient | None = None
    ) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "repopilot",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.has_token = token is not None
        self._http = http_client or httpx.AsyncClient(
            base_url=api_url,
            headers=headers,
            timeout=httpx.Timeout(30.0, connect=10.0),
            transport=httpx.AsyncHTTPTransport(retries=2),
        )
        if http_client is not None:
            self._http.headers.update(headers)

    async def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"GitHub request failed: {exc}") from exc
        if response.status_code >= 400:
            message = response.json().get("message", response.text) if response.content else ""
            raise UpstreamError(
                f"GitHub returned {response.status_code}: {message}",
                details={"status": response.status_code},
            )
        return response.json()

    async def get_issue(self, owner: str, repo: str, number: int, max_comments: int = 20) -> Issue:
        data = await self._request("GET", f"/repos/{owner}/{repo}/issues/{number}")
        if "pull_request" in data:
            raise ValidationFailedError(f"#{number} is a pull request, not an issue")
        comments: list[str] = []
        if data.get("comments"):
            raw = await self._request(
                "GET",
                f"/repos/{owner}/{repo}/issues/{number}/comments",
                params={"per_page": max_comments},
            )
            comments = [c.get("body") or "" for c in raw]
        return Issue(
            number=data["number"],
            title=data["title"],
            body=data.get("body") or "",
            state=data["state"],
            url=data["html_url"],
            labels=[label["name"] for label in data.get("labels", [])],
            comments=comments,
        )

    async def create_pull_request(
        self,
        owner: str,
        repo: str,
        *,
        title: str,
        body: str,
        head: str,
        base: str,
        draft: bool = True,
    ) -> PullRequest:
        if not self.has_token:
            raise ValidationFailedError("REPOPILOT_GITHUB_TOKEN is required to open pull requests")
        data = await self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            json={"title": title, "body": body, "head": head, "base": base, "draft": draft},
        )
        return PullRequest(number=data["number"], url=data["html_url"])

    async def aclose(self) -> None:
        await self._http.aclose()
