"""Application settings, loaded from environment variables (prefix ``REPOPILOT_``)."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProviderName(StrEnum):
    NONE = "none"
    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai_compatible"


class SandboxMode(StrEnum):
    DOCKER = "docker"
    LOCAL = "local"
    DISABLED = "disabled"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="REPOPILOT_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    environment: str = "development"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+asyncpg://localhost:5432/repopilot"
    redis_url: str | None = None

    # Optional bearer token protecting the REST API. Leave unset only on a trusted machine.
    api_key: SecretStr | None = None
    cors_origins: list[str] = ["http://localhost:3000"]

    data_dir: Path = Path("./data")

    # --- LLM ---
    llm_provider: LLMProviderName = LLMProviderName.NONE
    llm_model: str = "claude-opus-5-6"
    llm_max_tokens: int = 16000
    llm_timeout_seconds: float = 600.0
    # OpenAI-compatible endpoint (OpenAI, Ollama at http://localhost:11434/v1, vLLM, ...)
    openai_base_url: str = "http://localhost:11434/v1"
    openai_api_key: SecretStr | None = None

    # --- Embeddings (OpenAI-compatible /embeddings). Unset model = full-text search only. ---
    embedding_model: str | None = None
    embedding_base_url: str = "http://localhost:11434/v1"
    embedding_api_key: SecretStr | None = None
    embedding_batch_size: int = 32

    # --- Indexing ---
    max_file_bytes: int = 512_000
    max_files_per_repo: int = 20_000

    # --- Agents ---
    max_review_iterations: int = 3
    require_plan_approval: bool = True
    context_chunks: int = 12

    # --- Sandbox ---
    sandbox_mode: SandboxMode = SandboxMode.DOCKER
    sandbox_image: str = "python:3.13-slim"
    sandbox_timeout_seconds: int = 600
    sandbox_memory: str = "2g"
    sandbox_cpus: str = "2"
    # Docker network for test runs. "none" blocks all egress; use "bridge" only if tests
    # must install dependencies and you accept the risk.
    sandbox_network: str = "none"

    # --- GitHub ---
    github_token: SecretStr | None = None
    github_api_url: str = "https://api.github.com"

    # --- Rate limiting (requests per minute per client for expensive endpoints) ---
    rate_limit_per_minute: int = Field(default=30, ge=1)

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"

    @property
    def worktrees_dir(self) -> Path:
        return self.data_dir / "worktrees"


@lru_cache
def get_settings() -> Settings:
    return Settings()
