"""Provider-neutral LLM interface. Agents depend on this protocol, never on a vendor SDK."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True, slots=True)
class LLMUsage:
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True, slots=True)
class LLMResult[T: BaseModel]:
    value: T
    usage: LLMUsage


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate_structured[T: BaseModel](
        self, *, system: str, prompt: str, schema: type[T]
    ) -> LLMResult[T]:
        """Return a response validated against ``schema`` or raise ``LLMError``."""
        ...

    async def aclose(self) -> None: ...


class EmbeddingProvider(Protocol):
    model: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def aclose(self) -> None: ...
