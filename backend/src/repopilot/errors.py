"""Domain errors and their mapping to HTTP responses."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_failed"


class LLMNotConfiguredError(AppError):
    status_code = 503
    code = "llm_not_configured"


class LLMError(AppError):
    status_code = 502
    code = "llm_error"


class UpstreamError(AppError):
    status_code = 502
    code = "upstream_error"


class SandboxError(AppError):
    status_code = 500
    code = "sandbox_error"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
