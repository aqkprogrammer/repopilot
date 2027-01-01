"""Claude via the official Anthropic SDK, using structured outputs (``messages.parse``)."""

from __future__ import annotations

import time

import anthropic
from pydantic import BaseModel, ValidationError

from repopilot.errors import LLMError
from repopilot.llm.base import LLMResult, LLMUsage

# Models that accept the server-side refusal fallback parameter.
_FALLBACK_MODEL_PREFIXES = ("claude-opus-5", "claude-sonnet-5", "claude-fable-5")
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        model: str,
        max_tokens: int,
        timeout_seconds: float,
        api_key: str | None = None,
        client: anthropic.AsyncAnthropic | None = None,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        # With no api_key the SDK resolves ANTHROPIC_API_KEY / `ant auth login` credentials.
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=3
        )
        self._use_fallbacks = model.startswith(_FALLBACK_MODEL_PREFIXES)

    async def generate_structured[T: BaseModel](
        self, *, system: str, prompt: str, schema: type[T]
    ) -> LLMResult[T]:
        started = time.perf_counter()
        try:
            if self._use_fallbacks:
                response = await self._client.beta.messages.parse(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                    output_format=schema,
                    betas=[_FALLBACK_BETA],
                    fallbacks="default",
                )
            else:
                response = await self._client.messages.parse(  # type: ignore[assignment]
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                    output_format=schema,
                )
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic authentication failed; check credentials") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Anthropic rate limit exceeded after retries") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Could not reach the Anthropic API") from exc
        except (ValidationError, ValueError) as exc:
            raise LLMError(f"Model output did not match {schema.__name__}") from exc

        if response.stop_reason != "end_turn":
            raise LLMError(
                f"Model stopped with '{response.stop_reason}' before producing a usable answer",
                details={"stop_reason": response.stop_reason},
            )
        parsed = response.parsed_output
        if parsed is None:
            raise LLMError(f"Model returned no {schema.__name__}")
        usage = LLMUsage(
            provider=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        return LLMResult(value=parsed, usage=usage)

    async def aclose(self) -> None:
        await self._client.close()
