"""LLM-specific exceptions and error classification."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ErrorType(str, Enum):
    """High-level error categories for provider calls."""

    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    AUTH_FAILURE = "auth_failure"
    INVALID_REQUEST = "invalid_request"
    SERVER_ERROR = "server_error"
    STRUCTURED_OUTPUT = "structured_output"
    NETWORK = "network"
    UNKNOWN = "unknown"


@dataclass
class LLMError(Exception):
    """Normalized provider error used across retry and fallback logic."""

    error_type: ErrorType
    message: str
    retryable: bool = False

    def __str__(self) -> str:
        return f"{self.error_type.value}: {self.message}"


def classify_exception(exc: Exception) -> LLMError:
    """Convert arbitrary exceptions to an LLMError."""
    if isinstance(exc, LLMError):
        return exc

    message = str(exc).lower()
    if "timed out" in message or "timeout" in message:
        return LLMError(ErrorType.TIMEOUT, str(exc), retryable=True)
    if "401" in message or "403" in message or "unauthorized" in message:
        return LLMError(ErrorType.AUTH_FAILURE, str(exc), retryable=False)
    if "429" in message or "rate limit" in message:
        return LLMError(ErrorType.RATE_LIMIT, str(exc), retryable=True)
    if "400" in message or "bad request" in message:
        return LLMError(ErrorType.INVALID_REQUEST, str(exc), retryable=False)
    if "500" in message or "502" in message or "503" in message or "504" in message:
        return LLMError(ErrorType.SERVER_ERROR, str(exc), retryable=True)
    if "json" in message or "structured" in message:
        return LLMError(ErrorType.STRUCTURED_OUTPUT, str(exc), retryable=True)
    if "connection" in message or "network" in message or "dns" in message:
        return LLMError(ErrorType.NETWORK, str(exc), retryable=True)
    return LLMError(ErrorType.UNKNOWN, str(exc), retryable=False)


def http_error_type(status_code: int) -> ErrorType:
    """Map an HTTP status code to an ErrorType."""
    if status_code in {401, 403}:
        return ErrorType.AUTH_FAILURE
    if status_code == 429:
        return ErrorType.RATE_LIMIT
    if status_code == 400:
        return ErrorType.INVALID_REQUEST
    if status_code >= 500:
        return ErrorType.SERVER_ERROR
    return ErrorType.UNKNOWN
