"""Fallback policy for primary and secondary models."""

from __future__ import annotations

from musegent.llm.exceptions import ErrorType, LLMError


class FallbackPolicy:
    """Decide when MuseGent should switch to a fallback model."""

    FALLBACK_ERROR_TYPES = {
        ErrorType.TIMEOUT,
        ErrorType.AUTH_FAILURE,
        ErrorType.SERVER_ERROR,
        ErrorType.STRUCTURED_OUTPUT,
        ErrorType.NETWORK,
        ErrorType.RATE_LIMIT,
    }

    def should_fallback(self, error: LLMError) -> bool:
        """Return whether a fallback model should be attempted."""
        return error.error_type in self.FALLBACK_ERROR_TYPES
