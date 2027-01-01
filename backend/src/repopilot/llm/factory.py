"""Build providers from settings. Returns ``None`` when nothing is configured."""

from __future__ import annotations

from repopilot.config import LLMProviderName, Settings
from repopilot.llm.anthropic_provider import AnthropicProvider
from repopilot.llm.base import EmbeddingProvider, LLMProvider
from repopilot.llm.openai_compatible import OpenAICompatibleEmbeddings, OpenAICompatibleProvider


def _secret(value: object) -> str | None:
    return value.get_secret_value() if value is not None else None  # type: ignore[attr-defined]


def build_llm(settings: Settings) -> LLMProvider | None:
    match settings.llm_provider:
        case LLMProviderName.ANTHROPIC:
            return AnthropicProvider(
                model=settings.llm_model,
                max_tokens=settings.llm_max_tokens,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        case LLMProviderName.OPENAI_COMPATIBLE:
            return OpenAICompatibleProvider(
                base_url=settings.openai_base_url,
                model=settings.llm_model,
                max_tokens=settings.llm_max_tokens,
                timeout_seconds=settings.llm_timeout_seconds,
                api_key=_secret(settings.openai_api_key),
            )
        case _:
            return None


def build_embeddings(settings: Settings) -> EmbeddingProvider | None:
    if not settings.embedding_model:
        return None
    return OpenAICompatibleEmbeddings(
        base_url=settings.embedding_base_url,
        model=settings.embedding_model,
        batch_size=settings.embedding_batch_size,
        api_key=_secret(settings.embedding_api_key),
    )
