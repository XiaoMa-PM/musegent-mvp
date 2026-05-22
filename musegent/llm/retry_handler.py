"""Retry helpers for provider calls."""

from __future__ import annotations

import time
from typing import Callable, TypeVar

from musegent.llm.exceptions import LLMError, classify_exception

T = TypeVar("T")


class RetryHandler:
    """Simple exponential backoff retry executor."""

    def __init__(
        self,
        *,
        max_retries: int = 2,
        base_delay: float = 0.5,
        max_delay: float = 3.0,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay

    def execute(self, func: Callable[[], T]) -> T:
        """Execute a callable with retry when the error is retryable."""
        last_error: LLMError | None = None

        for attempt in range(self.max_retries + 1):
            try:
                return func()
            except Exception as exc:  # noqa: BLE001
                error = classify_exception(exc)
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise error
                delay = min(self.base_delay * (2**attempt), self.max_delay)
                time.sleep(delay)

        assert last_error is not None
        raise last_error
