import json
from typing import Any

import anthropic
import httpx
import httpx2
import pytest

from repopilot.agents.schemas import Review
from repopilot.errors import LLMError
from repopilot.llm.anthropic_provider import AnthropicProvider
from repopilot.llm.openai_compatible import OpenAICompatibleEmbeddings, OpenAICompatibleProvider

REVIEW = {"verdict": "approve", "summary": "Looks right", "comments": []}


def _anthropic_message(text: str, stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 321, "output_tokens": 45},
    }


def _anthropic(handler: Any, model: str = "claude-opus-5-6") -> AnthropicProvider:
    client = anthropic.AsyncAnthropic(
        api_key="test-key",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    return AnthropicProvider(model=model, max_tokens=4000, timeout_seconds=30, client=client)


async def test_anthropic_structured_output_and_fallback_request() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta", "")
        return httpx2.Response(200, json=_anthropic_message(json.dumps(REVIEW)))

    result = await _anthropic(handler).generate_structured(
        system="be strict", prompt="review this", schema=Review
    )
    assert result.value.verdict == "approve"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (321, 45)
    body = seen["body"]
    assert body["model"] == "claude-opus-5-6"
    assert body["system"] == "be strict"
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen["beta"]
    assert body["output_config"]["format"]["type"] == "json_schema"


async def test_anthropic_models_without_fallback_support_use_plain_endpoint() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=_anthropic_message(json.dumps(REVIEW)))

    await _anthropic(handler, model="claude-haiku-4-5").generate_structured(
        system="s", prompt="p", schema=Review
    )
    assert "fallbacks" not in seen["body"]


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
async def test_anthropic_incomplete_responses_raise(stop_reason: str) -> None:
    provider = _anthropic(
        lambda _: httpx2.Response(200, json=_anthropic_message(json.dumps(REVIEW), stop_reason))
    )
    with pytest.raises(LLMError, match=stop_reason):
        await provider.generate_structured(system="s", prompt="p", schema=Review)


async def test_anthropic_api_errors_are_wrapped() -> None:
    provider = _anthropic(
        lambda _: httpx2.Response(
            401, json={"type": "error", "error": {"type": "authentication_error", "message": "bad"}}
        )
    )
    with pytest.raises(LLMError, match="authentication"):
        await provider.generate_structured(system="s", prompt="p", schema=Review)


def _openai(handler: Any) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        base_url="http://llm.test/v1",
        model="qwen3-coder",
        max_tokens=2000,
        timeout_seconds=10,
        http_client=httpx.AsyncClient(
            base_url="http://llm.test/v1", transport=httpx.MockTransport(handler)
        ),
    )


async def test_openai_compatible_parses_json_schema_response() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "qwen3-coder",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(REVIEW)},
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4},
            },
        )

    result = await _openai(handler).generate_structured(system="s", prompt="p", schema=Review)
    assert result.value.summary == "Looks right"
    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["response_format"]["json_schema"]["name"] == "Review"
    assert result.usage.input_tokens == 10


@pytest.mark.parametrize(
    ("finish_reason", "content", "match"),
    [("length", json.dumps(REVIEW), "length"), ("stop", '{"verdict": "maybe"}', "did not match")],
)
async def test_openai_compatible_rejects_unusable_output(
    finish_reason: str, content: str, match: str
) -> None:
    provider = _openai(
        lambda _: httpx.Response(
            200,
            json={"choices": [{"finish_reason": finish_reason, "message": {"content": content}}]},
        )
    )
    with pytest.raises(LLMError, match=match):
        await provider.generate_structured(system="s", prompt="p", schema=Review)


async def test_embeddings_batch_and_preserve_order() -> None:
    batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        inputs = json.loads(request.content)["input"]
        batches.append(inputs)
        data = [{"index": i, "embedding": [float(len(t))]} for i, t in enumerate(inputs)]
        return httpx.Response(200, json={"data": list(reversed(data))})

    embeddings = OpenAICompatibleEmbeddings(
        base_url="http://llm.test/v1",
        model="nomic-embed-text",
        batch_size=2,
        http_client=httpx.AsyncClient(
            base_url="http://llm.test/v1", transport=httpx.MockTransport(handler)
        ),
    )
    vectors = await embeddings.embed(["a", "bb", "ccc"])
    assert vectors == [[1.0], [2.0], [3.0]]
    assert [len(b) for b in batches] == [2, 1]
