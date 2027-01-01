"""Any OpenAI-compatible chat/embeddings endpoint: OpenAI, Ollama, vLLM, LM Studio, LiteLLM."""

from __future__ import annotations

import time

import httpx
from pydantic import BaseModel, ValidationError

from repopilot.errors import LLMError
from repopilot.llm.base import LLMResult, LLMUsage


def _client(base_url: str, api_key: str | None, timeout: float) -> httpx.AsyncClient:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    return httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        headers=headers,
        timeout=httpx.Timeout(timeout, connect=10.0),
        transport=httpx.AsyncHTTPTransport(retries=3),
    )


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        max_tokens: int,
        timeout_seconds: float,
        api_key: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self._http = http_client or _client(base_url, api_key, timeout_seconds)

    async def generate_structured[T: BaseModel](
        self, *, system: str, prompt: str, schema: type[T]
    ) -> LLMResult[T]:
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
        }
        started = time.perf_counter()
        try:
            response = await self._http.post("/chat/completions", json=body)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LLMError(
                f"LLM endpoint returned {exc.response.status_code}",
                details={"body": exc.response.text[:500]},
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach LLM endpoint: {exc}") from exc

        payload = response.json()
        try:
            choice = payload["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("Malformed chat completion response") from exc
        if choice.get("finish_reason") not in (None, "stop"):
            raise LLMError(f"Model stopped with '{choice.get('finish_reason')}'")
        try:
            value = schema.model_validate_json(content)
        except ValidationError as exc:
            raise LLMError(f"Model output did not match {schema.__name__}") from exc
        usage = payload.get("usage") or {}
        return LLMResult(
            value=value,
            usage=LLMUsage(
                provider=self.name,
                model=payload.get("model", self.model),
                input_tokens=int(usage.get("prompt_tokens", 0)),
                output_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=int((time.perf_counter() - started) * 1000),
            ),
        )

    async def aclose(self) -> None:
        await self._http.aclose()


class OpenAICompatibleEmbeddings:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        batch_size: int = 32,
        api_key: str | None = None,
        timeout_seconds: float = 120.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.batch_size = batch_size
        self._http = http_client or _client(base_url, api_key, timeout_seconds)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            try:
                response = await self._http.post(
                    "/embeddings", json={"model": self.model, "input": batch}
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise LLMError(f"Embedding request failed: {exc}") from exc
            data = sorted(response.json()["data"], key=lambda item: item["index"])
            vectors.extend(item["embedding"] for item in data)
        return vectors

    async def aclose(self) -> None:
        await self._http.aclose()
